"""Background ingestion: one job at a time, one per user.

    start ─► queued ─► running(reading ─► finalizing) ─► idle
                          └─ error ─► failed, old index kept
"""
import logging
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock
from typing import Optional

from mailarchive.storage import index_reader, source
from mailarchive.storage.index_writer import AddResult, BadMailError, IndexWriter
from mailarchive.types import (
    IngestPhase,
    IngestProgressDict,
    IngestStatus,
    UserContext,
    UserStateDict,
)

_logger = logging.getLogger(__name__)

_ACTIVE = (IngestStatus.QUEUED, IngestStatus.RUNNING)

# Before this, the rate is too noisy for an estimate.
_ETA_MIN_SECONDS = 2.0

_NO_FILES = "No .zip or .mbox files found"
_NO_MAIL = "No emails found"
_UNEXPECTED = "Ingestion failed, see server log"

# Warnings, prefixed with the file name.
_UNSUPPORTED = "unsupported format, ignored"
_NO_MBOX = "no .mbox inside, ignored"
_EMPTY_MBOX = "no emails found"
_CONFLICTS = "{count} dropped as duplicates, but their content differs"


class _Cancelled(Exception):
    """Server is stopping."""


class _Job:
    """Progress of one ingestion. Written by the worker, read by requests."""

    def __init__(self, status: IngestStatus) -> None:
        self.status = status
        self.phase: Optional[IngestPhase] = None
        self.done_bytes = 0
        self.total_bytes = 0
        self.messages = 0
        self.duplicates = 0
        self.conflicts = 0  # In the current mbox; also counted as duplicates.
        self.skipped = 0
        self.ignored = 0
        self.started = 0.0
        self.error: Optional[str] = None
        self.warnings: list[str] = []

    def to_dict(self) -> IngestProgressDict:
        return {
            "status": self.status,
            "phase": self.phase,
            "done_bytes": self.done_bytes,
            "total_bytes": self.total_bytes,
            "messages": self.messages,
            "duplicates": self.duplicates,
            "skipped": self.skipped,
            "ignored": self.ignored,
            "eta_seconds": self._eta(),
            "error": self.error,
            "warnings": list(self.warnings),
        }

    def _eta(self) -> Optional[int]:
        """Time left for reading, at the average rate so far."""
        if self.phase != IngestPhase.READING or not self.done_bytes:
            return None

        elapsed = time.monotonic() - self.started
        if elapsed < _ETA_MIN_SECONDS:
            return None

        return round(elapsed * (self.total_bytes - self.done_bytes) / self.done_bytes)


class IngestionManager:
    """Starts jobs and reports on them."""

    def __init__(
        self, ignored_labels: Sequence[str] = (), stripped_labels: Sequence[str] = ()
    ) -> None:
        self._ignored_labels = ignored_labels
        self._stripped_labels = stripped_labels
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ingest")
        self._jobs: dict[Path, _Job] = {}  # By data folder.
        self._lock = Lock()
        self._stopping = Event()

    def user_state(self, user: UserContext) -> UserStateDict:
        """Index state. Starts the first ingestion when there is no index."""
        indexed = index_reader.load_stamps(user.data_dir)
        if indexed is None:
            self._start_first(user)

        # Source removed: nothing to ingest, so not a change.
        current = source.list_stamps(user.source_dir)
        changed = indexed is not None and bool(current) and set(current) != set(indexed)

        return {"user": user.user, "has_index": indexed is not None, "source_changed": changed}

    def start(self, user: UserContext) -> None:
        """Queue a job; no-op if one is active."""
        with self._lock:
            job = self._jobs.get(user.data_dir)
            if job and job.status in _ACTIVE:
                return

            job = _Job(IngestStatus.QUEUED)
            self._jobs[user.data_dir] = job
            self._executor.submit(self._run, user, job)

    def status(self, user: UserContext) -> IngestProgressDict:
        """Progress of the user's latest job."""
        with self._lock:
            job = self._jobs.get(user.data_dir) or _Job(IngestStatus.IDLE)
        return job.to_dict()

    def stop(self) -> None:
        """Abort jobs, or the server could not exit before they end."""
        self._stopping.set()
        self._executor.shutdown(cancel_futures=True)

    def _start_first(self, user: UserContext) -> None:
        with self._lock:
            attempted = user.data_dir in self._jobs

        # Do not retry a failure on every page load: the user decides.
        if not attempted:
            self.start(user)

    def _run(self, user: UserContext, job: _Job) -> None:
        job.started = time.monotonic()
        job.status = IngestStatus.RUNNING
        _logger.info("Ingesting %s", user.user)

        try:
            self._ingest(user, job)
            job.status = IngestStatus.IDLE
            _logger.info(
                "Ingested %s: %d messages, %d duplicates, %d skipped, %d ignored, %.0f s",
                user.user, job.messages, job.duplicates, job.skipped, job.ignored,
                time.monotonic() - job.started,
            )
        except _Cancelled:
            _logger.warning("Ingestion cancelled for %s", user.user)
            self._fail(job, "Cancelled")
        except source.SourceError as e:
            _logger.error("Ingestion failed for %s: %s", user.user, e)
            self._fail(job, str(e))
        except Exception:
            _logger.exception("Ingestion failed for %s", user.user)
            self._fail(job, _UNEXPECTED)
        finally:
            job.phase = None

    def _fail(self, job: _Job, error: str) -> None:
        # Error first: a reader seeing "failed" must find the reason.
        job.error = error
        job.status = IngestStatus.FAILED

    def _warn(self, job: _Job, name: str, problem: str) -> None:
        """Log, and show to the user."""
        warning = f"{name}: {problem}"
        _logger.warning("%s", warning)
        job.warnings.append(warning)

    def _ingest(self, user: UserContext, job: _Job) -> None:
        # Before any failure: may explain why there is nothing to ingest.
        for name in source.list_unsupported(user.source_dir):
            self._warn(job, name, _UNSUPPORTED)

        # Stamped before reading: a file changed meanwhile shows as changed.
        stamps = source.list_stamps(user.source_dir)
        if not stamps:
            raise source.SourceError(_NO_FILES)

        mailboxes = source.list_mailboxes(user.source_dir, stamps)
        for name in source.list_without_mbox(user.source_dir, stamps, mailboxes):
            self._warn(job, name, _NO_MBOX)

        job.total_bytes = sum(mailbox.size for mailbox in mailboxes)
        job.phase = IngestPhase.READING

        with IndexWriter(user.data_dir, self._ignored_labels, self._stripped_labels) as writer:
            finished_bytes = 0

            for mailbox in mailboxes:
                is_empty = True
                job.conflicts = 0

                for message in source.read_messages(mailbox):
                    is_empty = False
                    self._check_stopping()
                    self._add(writer, message.data, job, mailbox.label, message.end)
                    job.done_bytes = finished_bytes + message.end

                if is_empty:
                    self._warn(job, mailbox.label, _EMPTY_MBOX)
                if job.conflicts:
                    self._warn(job, mailbox.label, _CONFLICTS.format(count=job.conflicts))

                finished_bytes += mailbox.size
                job.done_bytes = finished_bytes

            # Never replace a good index with an empty one.
            if not job.messages:
                raise source.SourceError(_NO_MAIL)

            job.phase = IngestPhase.FINALIZING
            _logger.info("Finalizing %s", user.user)
            writer.finish(stamps)

    def _add(
        self, writer: IndexWriter, data: bytes, job: _Job, label: str, end: int
    ) -> None:
        try:
            result = writer.add(data)
        except BadMailError:
            # Counted, not listed: there may be thousands.
            _logger.warning("%s: skipping email ending at byte %d", label, end, exc_info=True)
            job.skipped += 1
            return

        if result == AddResult.ADDED:
            job.messages += 1
            return

        if result == AddResult.IGNORED:
            job.ignored += 1
            return

        job.duplicates += 1
        if result == AddResult.CONFLICT:
            _logger.warning(
                "%s: dropping email ending at byte %d, same Message-ID but other content",
                label, end,
            )
            job.conflicts += 1

    def _check_stopping(self) -> None:
        if self._stopping.is_set():
            raise _Cancelled
