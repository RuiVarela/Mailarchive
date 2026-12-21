# Mailarchive

Browse and search a Gmail Takeout archive. Self-hosted, read-only.  
Keep years of mail readable after leaving Gmail, on a low spec machine, with a familiar UI.

- Reads Takeout `.zip` and `.mbox` files as they are. No unzipping.
- Conversations, labels and attachments, as in Gmail.
- Gmail-style search: `from:`, `label:`, `has:attachment`, `before:`…
- Replies shown without the quoted original.
- Scripts never run; remote images load only when an email is opened.
- Several users behind an auth proxy, each with their own archive.
- Docker image for `amd64` and `arm64`.

This was developed using AI.

## Screenshots
Conversations, newest first, with Gmail labels:

![Conversations](docs/screenshots/threads.png)

Conversation, quoted originals hidden, attachments below:

![Conversation](docs/screenshots/thread.png)

Search with operators:

![Search](docs/screenshots/search.png)

Mobile:

<img src="docs/screenshots/mobile.png" alt="Mobile conversations" width="300">

Screenshots use synthetic mail.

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

## Docker
```bash
SOURCE_DIR=/path/to/takeout docker compose up -d
```

Or:

```bash
docker build -t mailarchive .
docker run -d --name mailarchive -p 8000:8000 \
  -v /path/to/takeout:/source:ro \
  -v mailarchive_data:/data \
  -e PUID=$(id -u) -e PGID=$(id -g) \
  mailarchive
```

| Path | Purpose |
|---|---|
| `/source` | Takeout files, read-only |
| `/data` | Index |
| `/app/config.json` | `config.example.json` with Docker host and paths; mount your own for labels or an auth proxy |

`PUID`/`PGID`: owner of files written to `/data`. Default `1000`.

## Publishing (Docker Hub)
Multi-arch push; the version comes from `pyproject.toml`.

```bash
docker login
docker buildx create --name mailarchive-builder --use   # Once

VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
echo "Version: ${VERSION}"

docker buildx build --platform linux/amd64,linux/arm64 \
  --build-arg VERSION=${VERSION} \
  -t ruifilipevarela/mailarchive:${VERSION} -t ruifilipevarela/mailarchive:latest \
  --push .
```

Verify:

```bash
docker buildx imagetools inspect ruifilipevarela/mailarchive:latest   # Lists amd64 + arm64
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
| `user_header` | Request header naming the user, e.g. `X-Forwarded-User` |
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
  "user_header": "X-Forwarded-User",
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
- [Specification](docs/global_spec.md)
- [Backend](docs/backend.md)
- [Frontend](docs/frontend.md)

