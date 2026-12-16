# Specification

Browse and search a Gmail Takeout archive (up to 3 GB).

## Status

| Step | State |
|---|---|
| 1. Config, user resolution | Done |
| 2. Zip, mbox and MIME drivers | Done |
| 3. Index, ingestion, progress | Planned |
| 4. API, search | Planned |
| 5. Frontend | Planned |
| 6. Docker | Planned |

## Non-goals
- Sending, editing or deleting mail.
- Login: left to the proxy.
- Reading `.tgz` Takeout files.

## Users
A request header names the user. Patterns give their folders.

```
Remote-User: ana ─► /source/ana (mail, read-only)
                 ─► /data/ana   (index, disposable)
```

| Request | Result |
|---|---|
| Valid header, folder exists | That user |
| Invalid name, or several headers | 400 |
| Valid name, no source folder | 403 |
| No header, default configured | Default user |
| No header, no default | 401 |

- Names are lowercased. Allowed: letters, digits, `_ . @ + -`; no leading `.`, `@`, `+` or `-`.
- A bad or unknown user never falls back to the default.

## Ingestion (planned)
- Reads every `.zip` and `.mbox` under the source folder. No unzipping needed.
- Copies emails into the index, compressed. Disk: roughly the zip's size, plus the search index.
- Starts on first visit, or on request.
- Shows percentage, message count, skipped count and time left.
- Skips and logs bad emails.
- A new Takeout replaces the old index. The old one stays usable meanwhile.

## Search (planned)
Words, `"phrases"`, `from:`, `to:`, `subject:`, `label:`, `before:`, `after:`, `has:attachment`. Ignores case and accents.

## Reading mail (planned)
- Conversations, newest first. Gmail labels.
- Scripts never run. Remote images load only on request.
- Attachments are downloaded, never displayed.
