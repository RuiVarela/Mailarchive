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
| `types.py` | `UserContext` |
| `routes/user.py` | `CurrentUser` dependency, `GET /api/me` |
| `services/users.py` | Header to `UserContext` |
| `storage/source.py` | Source folder access |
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
| `GET /api/me` | `{"user": "ana"}` | Done |
| `GET /api/labels` | Names, counts | Planned |
| `GET /api/threads?q=&label=&cursor=` | Newest first, paginated | Planned |
| `GET /api/threads/{key}` | Messages in a thread | Planned |
| `GET /api/messages/{key}/html?images=blocked\|allowed` | Safe HTML | Planned |
| `GET /api/messages/{key}/attachments/{n}` | Download | Planned |
| `POST /api/ingest` | Start | Planned |
| `GET /api/ingest/status` | Progress | Planned |

`/api/me` will also report whether an index exists and whether the source changed.

## Index (planned)
SQLite with FTS5 in `<data_dir>/index.db`. It also holds each raw email, compressed: zips cannot be read from an offset. Once ingested, mail is readable without the source.

```
sources(path, size, mtime)
messages(id, key, thread_id, date, sender, recipients, subject, has_attachment)
raw(message_id, data)   zlib
threads(id, key, subject, last_date, count)
labels(id, name)   message_labels(message_id, label_id)
search: FTS5(subject, people, body, attachment_names), unicode61 remove_diacritics 2
```

- `key`: hash of `Message-ID`, else of the raw message. Removes duplicates; stable across ingests.
- Thread: `X-GM-THRID`, else first `References` id, else the message itself.
- Labels: `X-Gmail-Labels`. Gmail localizes them, so none are hard-coded.

## Ingestion (planned)

```
scan *.zip, *.mbox ─► split ─► parse ─► index.db.tmp ─► optimize ─► rename to index.db
                                 └─ bad email: log, skipped++
```

- Always a full rebuild. The rename is atomic, so a crash keeps the old index.
- Newest file first: its labels win on duplicates.
- One job at a time; others are `queued`.
- If `sources` no longer match the folder, the UI offers re-ingest. The old index keeps working.
- Re-ingest briefly needs disk for two indexes.
- `done_bytes` and `total_bytes` are uncompressed.

```json
{"status": "running", "phase": "reading", "done_bytes": 1200000000, "total_bytes": 3000000000,
 "messages": 41200, "skipped": 3, "eta_seconds": 95, "error": null}
```

`status`: `idle | queued | running | failed`. `phase`: `reading | finalizing`.

## Hostile HTML (planned)
- CSP: `sandbox`, `default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'none'`.
- `images=allowed` adds `http: https:` to `img-src`.
- `cid:` images become `data:` URIs.
- Attachments: `Content-Disposition: attachment`, `nosniff`.
