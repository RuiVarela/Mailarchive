"""FastAPI application factory."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from mailarchive.config import Config
from mailarchive.routes import ingest, mail, user
from mailarchive.services.ingestion import IngestionManager

_STATIC_DIR = Path(__file__).parent / "static"

# Smaller bodies gain nothing from compression.
_GZIP_MIN_BYTES = 1000

_STATIC_HEADERS = {
    # Revalidate on every load, or browsers miss new versions.
    "Cache-Control": "no-cache",
    # Second barrier, should mail content ever reach the page as HTML.
    "Content-Security-Policy": "default-src 'self'; base-uri 'none'; form-action 'none'",
}


class _AppFiles(StaticFiles):
    """The frontend."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers.update(_STATIC_HEADERS)
        return response


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """On shutdown, abort ingestion: Python would wait for its thread."""
    yield
    app.state.ingestion.stop()


def create_app(config: Config) -> FastAPI:
    """Create and configure the app."""
    app = FastAPI(title="Mailarchive", lifespan=_lifespan)
    app.state.config = config
    app.state.ingestion = IngestionManager(config.ignored_labels, config.stripped_labels)

    # Thread lists and emails compress about 5x.
    app.add_middleware(GZipMiddleware, minimum_size=_GZIP_MIN_BYTES)

    app.include_router(user.router)
    app.include_router(ingest.router)
    app.include_router(mail.router)

    # Last: it answers every other path.
    app.mount("/", _AppFiles(directory=_STATIC_DIR, html=True))

    return app
