"""Entry point: load config, run server."""
import logging
import sys

import uvicorn

from mailarchive.app import create_app
from mailarchive.config import load_config


def main() -> None:
    """Run the server; exit 1 on bad config."""
    try:
        config = load_config()
    except (FileNotFoundError, ValueError) as e:
        print(f"Config error: {e}", file=sys.stderr)
        sys.exit(1)

    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(config), host=config.host, port=config.port)


if __name__ == "__main__":
    main()
