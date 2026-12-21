"""Index tables.

    threads 1 ── n messages n ── n labels
                      ├── 1 bodies
                      ├── n attachments
                      └── 1 search

What the user sees, extracted at import: reading never parses an email.
    sources
"""
from pathlib import Path

# Bump on any change to tables or their content: old indexes get rebuilt.
SCHEMA_VERSION = 6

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
    has_attachment INTEGER NOT NULL,
    content_hash   TEXT NOT NULL  -- Tells duplicates from conflicts.
);

-- Apart, so that lists never load them.
-- Content: HTML if the email has any, else text (content_type). zlib.
-- Cut: string index where the quoted original starts; NULL: none.
-- People: "Ana <ana@x.com>, bob@x.com"; messages.recipients joins all three.
-- Preview: start of the reply, so that threads never load the content.
CREATE TABLE bodies (
    message_id INTEGER PRIMARY KEY REFERENCES messages(id),
    to_people  TEXT NOT NULL,
    cc_people  TEXT NOT NULL,
    bcc_people TEXT NOT NULL,
    content_type TEXT NOT NULL,
    content      BLOB NOT NULL,
    cut          INTEGER,
    preview      TEXT NOT NULL
);

-- number: position in the email, the attachment's address.
CREATE TABLE attachments (
    message_id   INTEGER NOT NULL REFERENCES messages(id),
    number       INTEGER NOT NULL,
    name         TEXT NOT NULL,
    content_type TEXT NOT NULL,
    content_id   TEXT,
    is_inline    INTEGER NOT NULL,
    size         INTEGER NOT NULL,
    data         BLOB NOT NULL,
    PRIMARY KEY (message_id, number)
) WITHOUT ROWID;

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
