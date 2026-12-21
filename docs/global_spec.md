# Specification

Browse and search a Gmail Takeout archive (up to 3 GB).

## Non-goals
- Sending, editing or deleting mail.
- Login: left to the proxy.
- Reading `.tgz` Takeout files.
- Reading split zips (`.z01` pieces). Each part of a multi-part export must be a complete zip.

## Users
A request header names the user. Patterns give their folders.

```
X-Forwarded-User: ana ─► /source/ana (mail, read-only)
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

## Ingestion
- Reads every `.zip` and `.mbox` under the source folder. No unzipping needed.
- Copies emails into the index, compressed. Disk: roughly the zip's size, plus the search index.
- Starts on first visit, or on request.
- Reports progress, email, duplicate and skipped counts, and time left.
- Warns about files that give no email, and dropped duplicates whose content differs.
- Leaves out emails with a label listed in the config.
- Skips and logs bad emails. A corrupt file stops ingestion and keeps the old index.
- A new Takeout replaces the old index. The old one stays usable meanwhile.

## Search
Words, `"phrases"`, `word*`, `from:`, `to:`, `subject:`, `label:`, `before:`, `after:`, `has:attachment`. Ignores case and accents.

## Reading mail
- Conversations, newest first. Gmail labels.
- Scripts never run. Remote images load when the email is opened, so senders can tell.
- Attachments are downloaded, never displayed.

## Decisions

| Decision | Reason |
|---|---|
| SQLite FTS5, not notmuch | notmuch needs one file per email; Takeout already gives threads and labels |
| Visible parts in SQLite, not raw emails | Zips cannot be read from an offset; reading never parses. A "View original" would need raw emails back |
| Full rebuild, no update | Each Takeout is a full export; about 3 min for 3 GB |
| One ingest thread for all users | Parsing holds the GIL; more threads would not be faster |
| Trust the user header | Login belongs to the proxy; risk in [README](../README.md#security) |
| Unknown user gets 403 | Must never see the default user's mail |
| Package `mailarchive` | `mailbox` would shadow Python's stdlib |

Consequence of rebuilding: the index mirrors the source folder. Remove an old zip and re-ingest, and emails found only there are gone.
