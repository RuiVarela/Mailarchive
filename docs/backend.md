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
| `app.py` | App factory, serves the [frontend](frontend.md) |
| `config.py` | Load and validate config |
| `types.py` | `UserContext`, enums, response shapes |
| `routes/user.py` | `CurrentUser` dependency, `GET /api/me` |
| `routes/ingest.py` | Start, progress |
| `routes/mail.py` | Labels, conversations, text, HTML, attachments |
| `services/users.py` | Header to `UserContext` |
| `services/ingestion.py` | Background jobs, index state |
| `services/search.py` | Query text to `MailFilter` |
| `services/mail.py` | Pages, conversations, text, HTML, attachments |
| `storage/source.py` | Find source files, stream raw emails |
| `storage/schema.py` | Tables, schema version |
| `storage/index_writer.py` | Build and swap the index |
| `storage/index_reader.py` | Read the index |
| `drivers/archive.py` | List and stream mboxes, plain or zipped |
| `drivers/mbox.py` | Split a stream into raw messages |
| `drivers/mime.py` | Raw message to `Mail` |
| `drivers/text.py` | Charsets, encoded headers, HTML to text |
| `drivers/quote.py` | Where the quoted original starts in a reply, text or HTML |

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
- A message starts at a `From ` line with an mbox date, at file start or after a blank line. Far fewer messages than Gmail shows: suspect this rule.
- `>From ` is unescaped. One message in memory at a time.

**MIME**
- Bad input gives partial results. Charsets: declared, then UTF-8, then cp1252.
- `multipart/alternative`: first plain part, last HTML part. Other multiparts: all pieces, in order.
- Forwarded emails become `.eml` attachments.
- Attachment names lose any path.
- Date: `Date` header, else newest `Received`.

Measured on 500 MB of synthetic mail (8,341 messages): 7.5 s from `.mbox`, 8.6 s from `.zip`, 48 MB of memory.

Measured on a real 750 MB Takeout: full import 45 s; index 960 MB. A 23-email conversation with 38 MB of attachments: 25 ms.

A real 1.5 GB Takeout: 17,521 messages, 1 duplicate, 908 ignored. Not yet compared with Gmail's count.

## API

| Endpoint | Purpose | State |
|---|---|---|
| `GET /api/me` | `{"user": "ana", "has_index": true, "source_changed": false}` | Done |
| `GET /api/labels` | Names, kind (`system` or `user`), conversation counts | Done |
| `GET /api/threads?q=&label=&cursor=` | Newest first, 50 per page | Done |
| `GET /api/threads/{key}` | Emails in a conversation, oldest first. No bodies: `preview` (200 chars) and `content_type` (`html` or `text`) | Done |
| `GET /api/messages/{key}/text?view=` | Plain text; `view=reply` drops the quoted original; 404 for HTML emails | Done |
| `GET /api/messages/{key}/html?view=` | HTML for an iframe; `view=reply` drops the quoted original; 404 for text emails | Done |
| `GET /api/messages/{key}/attachments/{n}` | Download; `n` is the position in the message's `attachments` | Done |
| `POST /api/ingest` | Start (202) | Done |
| `GET /api/ingest/status` | Progress | Done |

Bodies load on demand: a long thread repeats its history in every email. Responses over 1000 bytes are gzipped.

Quoted originals: `has_quote` per email, `view=reply` on its body, from cuts found at import. Markers: Gmail, Outlook, Apple Mail, Thunderbird, Yahoo, Proton classes and ids; in text, "On … wrote:" (also pt, fr, es, de, it, nl), "Original Message", Outlook headers, trailing `>` lines. Forwards (`Fwd:`, `Enc:`…) stay whole.

Mail endpoints return 409 without a usable index, 404 for unknown keys, 400 for a bad cursor. Response shapes: `types.py`.

## Search

```
q ─► parse_query ─► MailFilter ─► _Query (SQL) ─► threads with a matching email
```

- One email must satisfy every condition.
- Text and `subject:`: FTS5, every term quoted. Whole words, unless `word*`.
- `from:`, `to:`: part of a name or address, by scanning `messages`.
- `label:`: full name. All of these ignore case and accents.
- `after:` includes the day, `before:` excludes it. UTC.
- Invalid operators are searched as text. Operators without a value, and punctuation, are ignored.
- Cursor: `<last_date>_<thread id>` of the last row.
- Snippet: from the newest matching email.

Measured on 100,000 synthetic emails: 1 ms to browse, up to about 200 ms to search.

## Index
One SQLite file per user: `<data_dir>/index.db`. Import extracts what the user sees; reading and searching never parse an email. The raw email is not kept: once ingested, mail is readable without the source, but rebuilding needs it.

| Table | One row per | Columns |
|---|---|---|
| `messages` | Email | `id, key, thread_id, date, sender, recipients, subject, has_attachment, content_hash` |
| `bodies` | Email | `message_id, to_people, cc_people, bcc_people`, `content_type` (`html` if the email has any, else `text`), `content` (zlib), `cut` (index where the quoted original starts), `preview` (start of the reply, 200 chars) |
| `attachments` | Attachment | `message_id, number, name, content_type, content_id, is_inline, size, data` |
| `search` (FTS5) | Email | `subject, people, body, attachment_names`; `rowid` = `messages.id` |
| `threads` | Conversation | `id, key, subject, last_date, count` |
| `labels` | Gmail label | `id, name` |
| `message_labels` | Email and label | `label_id, message_id` |
| `sources` | Ingested file | `name, size, mtime` |

- `messages.key`: hash of `Message-ID`, else of the raw email. Used in URLs; stable across ingests. A repeated key is a duplicate and is dropped, with a warning if `content_hash` differs (hash of the raw email without `X-Gmail-Labels`).
- Thread: `X-GM-THRID`, else first reference, else the email itself. Its subject is the oldest email's.
- Labels: `X-Gmail-Labels`. Gmail localizes them: its own (Inbox, Sent…) are recognized in English only, in `services/mail.py`. In other languages they count as user labels.
- Unknown dates: null in `messages`, 0 in `threads`.
- Only the first 1,000,000 characters of a body are searchable.
- `user_version` holds the schema version. Another version, or a damaged file, counts as no index and is rebuilt.

## Ingestion

```
scan *.zip, *.mbox ─► split ─► parse ─► quote cuts ─► index.db.tmp ─► optimize ─► rename to index.db
                                 └─ bad email: log with file name, skipped++
```

- Always a full rebuild. The rename is atomic: an error or crash keeps the old index.
- Newest file first: its labels win on duplicates.
- Emails with a label in `ignored_labels` are left out and counted as `ignored`, also if an older copy lacks the label.
- Labels in `stripped_labels` are dropped from emails; the emails are kept.
- Fails if a file is corrupt, or if there are no files or no emails. A partial index never replaces a good one.
- `warnings`, also logged: `.tgz`/`.gz` files, zips without an mbox, mboxes without emails, conflicting duplicates (one count per mbox). Kept on failure, cleared by the next job.
- One job at a time; others are `queued`. State is in memory.
- `GET /api/me` starts the first ingestion. After a failure, only `POST /api/ingest` retries.
- `source_changed`: files differ from `sources`. False if all files are gone.
- Re-ingest briefly needs disk for two indexes.
- Stopping the server cancels the job.

```json
{"status": "running", "phase": "reading", "done_bytes": 1145766059, "total_bytes": 3000135966,
 "messages": 14389, "duplicates": 0, "skipped": 0, "ignored": 0, "eta_seconds": 100, "error": null,
 "warnings": ["photos.zip: no .mbox inside, ignored"]}
```

`status`: `idle | queued | running | failed`. `phase`: `reading | finalizing`, or null. Bytes are uncompressed.

Measured on a 3 GB synthetic mbox in a 2.2 GB zip (38,928 emails): 166 s, 100 MB of memory, 2.3 GB index, status requests under 20 ms.

## Hostile HTML
- CSP: no scripts, forms, frames or remote content, except images; inline styles only.
- CSP `sandbox` must allow what the iframe's attribute allows: the stricter wins.
- `<base target="_blank">` opens links in a new tab. No referrer, no DNS prefetch.
- Remote images always load: the sender can see that, when, and from which address an email was opened.
- `cid:` images become `data:` URIs.
- Attachments: `Content-Disposition: attachment`, `nosniff`, always `application/octet-stream`.

## Docker
`Dockerfile`, `docker-compose.yml`: adapted from the Moments project, without ffmpeg.

- Config: `config.example.json`, rewritten at build: host `0.0.0.0` (the default only accepts local connections), `/source`, `/data`.
- `/source` read-only, `/data` writable. The entrypoint, written by the Dockerfile, gives `/data` to `PUID`/`PGID` and drops root.
- Healthcheck reads `/favicon.svg`: `/api/*` needs a user, and `/api/me` starts ingestion.
