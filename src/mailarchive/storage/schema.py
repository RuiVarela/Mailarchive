"""Index tables.

    threads 1 ── n messages n ── n labels
                      ├── 1 raw
                      └── 1 search
    sources
"""
from pathlib import Path

# Bump on any change to tables or their content: old indexes get rebuilt.
SCHEMA_VERSION = 2

_INDEX_FILE = "index.db"

CREATE_TABLES = """
CREATE TABLE sources (
    name  TEXT PRIMARY KEY,
    size  INTEGER NOT NULL,
    mtime INTEGER NOT NULL
);

CREATE TABLE threads (
    id        INTEGER PRIMARY KEY,
    key       TEXT NOT NULL UNIQUE,
    subject   TEXT NOT NULL DEFAULT '',
    last_date INTEGER NOT NULL DEFAULT 0,
    count     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE messages (
    id             INTEGER PRIMARY KEY,
    key            TEXT NOT NULL UNIQUE,
    thread_id      INTEGER NOT NULL REFERENCES threads(id),
    date           INTEGER,
    sender         TEXT NOT NULL,
    recipients     TEXT NOT NULL,
    subject        TEXT NOT NULL,
    has_attachment INTEGER NOT NULL
);

-- Complete email, zlib. Apart, so that lists never load it.
CREATE TABLE raw (
    message_id INTEGER PRIMARY KEY REFERENCES messages(id),
    data       BLOB NOT NULL
);

CREATE TABLE labels (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE message_labels (
    label_id   INTEGER NOT NULL REFERENCES labels(id),
    message_id INTEGER NOT NULL REFERENCES messages(id),
    PRIMARY KEY (label_id, message_id)
) WITHOUT ROWID;

-- rowid = messages.id
CREATE VIRTUAL TABLE search USING fts5(
    subject, people, body, attachment_names,
    tokenize = 'unicode61 remove_diacritics 2'
);
"""

# After the inserts: faster than maintaining them row by row.
CREATE_INDEXES = """
CREATE INDEX messages_by_thread ON messages(thread_id, date);
CREATE INDEX labels_by_message ON message_labels(message_id);
"""

# Subject comes from the oldest email: later ones add "Re:".
FILL_THREADS = """
-- A duplicate email may have named a thread of its own.
DELETE FROM threads WHERE id NOT IN (SELECT thread_id FROM messages);

UPDATE threads SET
    last_date = (SELECT coalesce(max(date), 0) FROM messages WHERE thread_id = threads.id),
    count     = (SELECT count(*) FROM messages WHERE thread_id = threads.id),
    subject   = (SELECT subject FROM messages WHERE thread_id = threads.id
                 ORDER BY date IS NULL, date, id LIMIT 1);

CREATE INDEX threads_by_date ON threads(last_date DESC, id DESC);
"""

OPTIMIZE_SEARCH = "INSERT INTO search(search) VALUES ('optimize')"


def index_path(data_dir: Path) -> Path:
    """The user's index."""
    return data_dir / _INDEX_FILE
