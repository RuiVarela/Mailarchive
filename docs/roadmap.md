# Roadmap

Start here to continue the work. Conventions: [AGENTS.md](../AGENTS.md). Design: [global_spec.md](global_spec.md), [backend.md](backend.md), [frontend.md](frontend.md).

## State

| Step | State |
|---|---|
| 1. Config, user resolution | Done |
| 2. Zip, mbox and MIME drivers | Done |
| 3. Index, ingestion, progress | Done |
| 4. API, search | Done |
| 5. Frontend | Done |
| 6. Docker | **Next** |

Update the docs with each step. Keep `pytest` and `mypy --strict src tests` passing.

## Step 6: Docker
Adapt, from the Moments project (normally at `../moments`), `Dockerfile`, `docker-compose.yml`, `docker/entrypoint.sh`, without ffmpeg.

- Config must set `"host": "0.0.0.0"`: the default only accepts local connections.
- `/source` read-only, `/data` writable, `PUID`/`PGID`.
- Healthcheck: not `/api/me`. It needs a user, and it starts ingestion.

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

## To verify
Only synthetic mail has been tested. With a real Takeout:

- `messages` is close to Gmail's count. If far lower, the separator rule in `drivers/mbox.py` may be wrong: it expects a blank line before `From `.
- `duplicates` is low for a single export. Different emails sharing a `Message-ID` are dropped as duplicates, with a warning.
- Each file of a multi-part export is a complete zip. `.z01`-style pieces are not supported.

Missing test: two zips in one source folder.


## TODO
- we need a button on the ui to reindex