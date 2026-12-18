# Mailarchive

Browse and search a Gmail Takeout archive. Self-hosted, read-only.

**Status**: step 5 of 6. Usable; there is no Docker image yet.

## Setup
Requires Python 3.12+.

```bash
python3 -m venv venv
source venv/bin/activate
pip install -e ".[dev]"

mkdir -p working_folder/source/me   # Takeout .zip or .mbox files go here
cp config.example.json config.json
```

## Run
```bash
python -m mailarchive
```

Open <http://localhost:8000>. The first visit starts ingestion.

Or use the API:

```bash
curl http://localhost:8000/api/me              # First call starts ingestion
curl http://localhost:8000/api/ingest/status   # Progress
curl -X POST http://localhost:8000/api/ingest  # Re-ingest
curl "http://localhost:8000/api/threads?q=from:ana+report"  # Search
```

## Test
```bash
pytest                  # UI tests need Chrome
mypy --strict src tests
```

## Configuration
Read from `$MAILARCHIVE_CONFIG`, else `./config.json`.

| Key | Purpose |
|---|---|
| `host` | Listen address (default `127.0.0.1`) |
| `port` | Default `8000` |
| `user_header` | Request header naming the user, e.g. `Remote-User` |
| `source_pattern` | Mail folder, e.g. `/source/{user}` |
| `data_pattern` | Index folder, e.g. `/data/{user}` |
| `default_user` | User when the header is absent |
| `default_source_dir` | Their mail folder; must exist |
| `default_data_dir` | Their index folder |
| `ignored_labels` | Emails with any of these labels are not imported, e.g. `["Spam", "Trash"]`. Full names, any case. All users |
| `stripped_labels` | Labels removed from emails, which are still imported, e.g. `["Opened"]`. Full names, any case. All users |

Set the header group (`user_header` and patterns), the `default_*` group, or both. A partial group stops startup.

After changing `ignored_labels` or `stripped_labels`, restart and re-ingest: `curl -X POST http://localhost:8000/api/ingest`.

Behind an auth proxy:

```json
{
  "host": "0.0.0.0",
  "user_header": "Remote-User",
  "source_pattern": "/source/{user}",
  "data_pattern": "/data/{user}"
}
```

## Security
**The user header is trusted as is.** Anyone who reaches the app directly can read any archive.

- Make the app reachable only through the proxy.
- The proxy must overwrite the header sent by clients.
- Leave `default_*` unset, or requests without the header see the default archive.

## Documentation
- [Roadmap](docs/roadmap.md): start here to continue the work
- [Specification](docs/global_spec.md)
- [Backend](docs/backend.md)
- [Frontend](docs/frontend.md)


# TODO
- show cc, bcc if possible
- expand and contract the replied region of the email
- check if the user is actually working