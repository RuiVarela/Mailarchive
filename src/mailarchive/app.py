"""FastAPI application factory."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from mailarchive.config import Config
from mailarchive.routes import ingest, mail, user
from mailarchive.services.ingestion import IngestionManager


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """On shutdown, abort ingestion: Python would wait for its thread."""
    yield
    app.state.ingestion.stop()


def create_app(config: Config) -> FastAPI:
    """Create and configure the app."""
    app = FastAPI(title="Mailarchive", lifespan=_lifespan)
    app.state.config = config
    app.state.ingestion = IngestionManager()

    app.include_router(user.router)
    app.include_router(ingest.router)
    app.include_router(mail.router)

    return app
