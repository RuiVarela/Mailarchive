# syntax=docker/dockerfile:1
FROM python:3.14-slim

ARG VERSION=0.1.0

LABEL org.opencontainers.image.title="mailarchive" \
      org.opencontainers.image.description="Self-hosted Gmail Takeout viewer" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.source="https://hub.docker.com/r/ruifilipevarela/mailarchive"

WORKDIR /app

# Non-editable install: package (code + static frontend) lands in site-packages.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && rm -rf src

# Config: the example, rewritten for the container.
# Listen beyond localhost; mail at /source (mount read-only), index at /data.
COPY config.example.json /app/config.json
RUN python <<'EOF'
import json
from pathlib import Path

path = Path("/app/config.json")
config = json.loads(path.read_text())
config.update(host="0.0.0.0", default_source_dir="/source", default_data_dir="/data")
path.write_text(json.dumps(config, indent=2))
EOF

# Entrypoint: start as root, give /data to PUID:PGID, run the app as them.
# Files in /data then belong to the host user, e.g. -e PUID=1026 -e PGID=100.
# Top folder only: a recursive chown is slow on a big index.
COPY <<'EOF' /usr/local/bin/entrypoint.sh
#!/bin/sh
set -eu
chown "$PUID:$PGID" /data
exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups "$@"
EOF
RUN chmod +x /usr/local/bin/entrypoint.sh && mkdir -p /source /data

ENV MAILARCHIVE_CONFIG=/app/config.json \
    PUID=1000 \
    PGID=1000 \
    PYTHONUNBUFFERED=1

VOLUME ["/data"]
EXPOSE 8000

# A static file: /api/* needs a user, and /api/me starts ingestion. No curl in slim.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/favicon.svg', timeout=4)" || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["python", "-m", "mailarchive"]
