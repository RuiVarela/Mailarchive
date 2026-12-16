# Roadmap

Start here to continue the work. Conventions: [AGENTS.md](../AGENTS.md). Design: [global_spec.md](global_spec.md), [backend.md](backend.md), [frontend.md](frontend.md).

## State

| Step | State |
|---|---|
| 1. Config, user resolution | Done |
| 2. Zip, mbox and MIME drivers | Done |
| 3. Index, ingestion, progress | Done |
| 4. API, search | **Next** |
| 5. Frontend | Planned |
| 6. Docker | Planned |

Update the docs with each step. Keep `pytest` and `mypy --strict src tests` passing.

## Step 4: API, search
Endpoints: [backend.md](backend.md#api). Each must take `CurrentUser`.

- `services/search.py`: query text to a structured filter. `services/mail.py`: threads, messages, HTML, attachments. SQL stays in `storage/index_reader.py`.
- Operators: words, `"phrases"`, `word*`, `from:`, `to:`, `subject:`, `label:`, `before:`, `after:`, `has:attachment`.
- Quote every term before FTS5, so no input is a syntax error.
- `search.people` mixes senders and recipients: `from:` and `to:` must use `messages.sender` and `messages.recipients`. Keep them accent-insensitive.
- Threads: newest first, cursor on `(last_date, id)`, index `threads_by_date`. Results show a `snippet()`.
- Open an email: read `raw`, decompress, `parse_mail`. `storage` wraps the driver.
- Serve email HTML as described in [backend.md](backend.md#hostile-html-planned).
- Tests: every operator, accents, malformed queries; a user cannot read another's threads, messages or attachments.

## Step 5: Frontend
Design: [frontend.md](frontend.md). Reuse from the Moments project, normally at `../moments`, under `src/moments/static/`:

- As is: `js/dom.js`, `js/poll.js`, `js/query.js`, `js/scroll.js`, `js/components/search-input.js`, `css/tokens.css`, `css/base.css`.
- Adapt: `js/main.js`, `js/router.js`, `js/api.js`, `js/components/status-banner.js`.
- `_RevalidatedFiles` in `src/moments/app.py`: serves static files with `no-cache`.
- Add `static/**/*` to `package-data` in `pyproject.toml`. Test the wheel contents, as in Moments' `tests/test_packaging.py`.
- Playwright tests, as in Moments' `tests/test_viewer_ui.py`: scripts in emails do not run; remote images are not requested.

## Step 6: Docker
Adapt Moments' `Dockerfile`, `docker-compose.yml`, `docker/entrypoint.sh`, without ffmpeg.

- Config must set `"host": "0.0.0.0"`: the default only accepts local connections.
- `/source` read-only, `/data` writable, `PUID`/`PGID`.
- Healthcheck: not `/api/me`. It needs a user, and it starts ingestion.

## Decisions

| Decision | Reason |
|---|---|
| SQLite FTS5, not notmuch | notmuch needs one file per email; Takeout already gives threads and labels |
| Complete emails in SQLite | Zips cannot be read from an offset; one file to replace |
| Full rebuild, no update | Each Takeout is a full export; about 3 min for 3 GB |
| One ingest thread for all users | Parsing holds the GIL; more threads would not be faster |
| Trust the user header | Login belongs to the proxy; risk in [README](../README.md#security) |
| Unknown user gets 403 | Must never see the default user's mail |
| Package `mailarchive` | `mailbox` would shadow Python's stdlib |

Consequence of rebuilding: the index mirrors the source folder. Remove an old zip and re-ingest, and emails found only there are gone.

## To verify
Only synthetic mail has been tested. With a real Takeout:

- `messages` is close to Gmail's count. If far lower, the separator rule in `drivers/mbox.py` may be wrong: it expects a blank line before `From `.
- `duplicates` is low for a single export. Different emails sharing a `Message-ID` are dropped as duplicates.
- Each file of a multi-part export is a complete zip. `.z01`-style pieces are not supported.

Missing test: two zips in one source folder.
