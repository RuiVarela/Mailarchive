# Specification

Browse and search a Gmail Takeout archive (up to 3 GB).

Progress: [roadmap.md](roadmap.md).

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
