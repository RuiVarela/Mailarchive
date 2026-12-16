# Backend

FastAPI, strict typing, Python 3.12+.

## Layers
Each layer calls only the one below.

```
routes/    HTTP
services/  rules
storage/   source folders, index
drivers/   zip, mbox, MIME
```

`config.py` and `types.py` are shared.

| File | Role |
|---|---|
| `__main__.py` | Load config, run server |
| `app.py` | App factory |
| `config.py` | Load and validate config |
| `types.py` | `UserContext`, enums, response shapes |
| `routes/user.py` | `CurrentUser` dependency, `GET /api/me` |
| `routes/ingest.py` | Start, progress |
| `services/users.py` | Header to `UserContext` |
| `services/ingestion.py` | Background jobs, index state |
| `storage/source.py` | Find source files, stream raw emails |
| `storage/schema.py` | Tables, schema version |
| `storage/index_writer.py` | Build and swap the index |
| `storage/index_reader.py` | Read the index |
| `drivers/archive.py` | List and stream mboxes, plain or zipped |
| `drivers/mbox.py` | Split a stream into raw messages |
| `drivers/mime.py` | Raw message to `Mail` |
| `drivers/text.py` | Charsets, encoded headers, HTML to text |

## User resolution

```
header absent  ─► default_* set? ─► UserContext
                     └► 401
header present ─► validate ─► fill patterns ─► folder exists? ─► UserContext
                     └► 400                        └► 403
```

- Every mail endpoint must take `CurrentUser`.
- Repeated headers are rejected: one may be forged.
- Services raise `UserError` subclasses; the route maps them to HTTP statuses.

## Drivers

```
takeout-*.zip ─┐
               ├─► open_mbox ─► split_messages ─► parse_mail ─► Mail
*.mbox ────────┘
```

**Archive**
- Streams from the start, never extracts. The uncompressed size is known upfront.
- Corrupt or encrypted zips raise `ArchiveError`, possibly midway through reading.

**mbox**
- A message starts at a `From ` line with an mbox date, at file start or after a blank line.
- `>From ` is unescaped. One message in memory at a time.

**MIME**
- Bad input gives partial results. Charsets: declared, then UTF-8, then cp1252.
- `multipart/alternative`: first plain part, last HTML part. Other multiparts: all pieces, in order.
- Forwarded emails become `.eml` attachments.
- Attachment names lose any path.
- Date: `Date` header, else newest `Received`.

Measured on 500 MB of synthetic mail (8,341 messages): 7.5 s from `.mbox`, 8.6 s from `.zip`, 48 MB of memory.

## API

| Endpoint | Purpose | State |
|---|---|---|
| `GET /api/me` | `{"user": "ana", "has_index": true, "source_changed": false}` | Done |
| `GET /api/labels` | Names, counts | Planned |
| `GET /api/threads?q=&label=&cursor=` | Newest first, paginated | Planned |
| `GET /api/threads/{key}` | Messages in a thread | Planned |
| `GET /api/messages/{key}/html?images=blocked\|allowed` | Safe HTML | Planned |
| `GET /api/messages/{key}/attachments/{n}` | Download | Planned |
| `POST /api/ingest` | Start (202) | Done |
| `GET /api/ingest/status` | Progress | Done |

## Index
One SQLite file per user: `<data_dir>/index.db`. It holds each raw email, compressed: zips cannot be read from an offset. Once ingested, mail is readable without the source.

| Table | One row per | Columns |
|---|---|---|
| `messages` | Email | `id, key, thread_id, date, sender, recipients, subject, has_attachment` |
| `raw` | Email | `message_id, data` (complete email, zlib) |
| `search` (FTS5) | Email | `subject, people, body, attachment_names`; `rowid` = `messages.id` |
| `threads` | Conversation | `id, key, subject, last_date, count` |
| `labels` | Gmail label | `id, name` |
| `message_labels` | Email and label | `label_id, message_id` |
| `sources` | Ingested file | `name, size, mtime` |

- `messages.key`: hash of `Message-ID`, else of the raw email. Used in URLs; stable across ingests. A repeated key is a duplicate and is dropped.
- Thread: `X-GM-THRID`, else first reference, else the email itself. Its subject is the oldest email's.
- Labels: `X-Gmail-Labels`. Gmail localizes them, so none are hard-coded.
- Unknown dates: null in `messages`, 0 in `threads`.
- Only the first 1,000,000 characters of a body are searchable.
- `user_version` holds the schema version. Another version, or a damaged file, counts as no index and is rebuilt.

## Ingestion

```
scan *.zip, *.mbox ─► split ─► parse ─► index.db.tmp ─► optimize ─► rename to index.db
                                 └─ bad email: log, skipped++
```

- Always a full rebuild. The rename is atomic: an error or crash keeps the old index.
- Newest file first: its labels win on duplicates.
- Fails if a file is corrupt, or if there are no files or no emails. A partial index never replaces a good one.
- One job at a time; others are `queued`. State is in memory.
- `GET /api/me` starts the first ingestion. After a failure, only `POST /api/ingest` retries.
- `source_changed`: files differ from `sources`. False if all files are gone.
- Re-ingest briefly needs disk for two indexes.
- Stopping the server cancels the job.

```json
{"status": "running", "phase": "reading", "done_bytes": 1145766059, "total_bytes": 3000135966,
 "messages": 14389, "duplicates": 0, "skipped": 0, "eta_seconds": 100, "error": null}
```

`status`: `idle | queued | running | failed`. `phase`: `reading | finalizing`, or null. Bytes are uncompressed.

Measured on a 3 GB synthetic mbox in a 2.2 GB zip (38,928 emails): 166 s, 100 MB of memory, 2.3 GB index, status requests under 20 ms.

## Hostile HTML (planned)
- CSP: `sandbox`, `default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'none'`.
- `images=allowed` adds `http: https:` to `img-src`.
- `cid:` images become `data:` URIs.
- Attachments: `Content-Disposition: attachment`, `nosniff`.
