"""Read a finished index."""
import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Optional

from mailarchive.storage import schema
from mailarchive.storage.source import SourceStamp

_logger = logging.getLogger(__name__)


def load_stamps(data_dir: Path) -> Optional[list[SourceStamp]]:
    """Files the index was built from; None without a usable index."""
    path = schema.index_path(data_dir)
    if not path.is_file():
        return None

    try:
        with closing(_connect(path)) as db:
            [version] = db.execute("PRAGMA user_version").fetchone()
            if version != schema.SCHEMA_VERSION:
                return None

            rows = db.execute("SELECT name, size, mtime FROM sources").fetchall()
    except sqlite3.DatabaseError:
        _logger.exception("Unreadable index: %s", path)
        return None

    return [SourceStamp(*row) for row in rows]


def _connect(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
