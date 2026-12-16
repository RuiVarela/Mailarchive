"""FastAPI application factory."""
from fastapi import FastAPI

from mailarchive.config import Config
from mailarchive.routes import user


def create_app(config: Config) -> FastAPI:
    """Create and configure the app."""
    app = FastAPI(title="Mailarchive")
    app.state.config = config

    app.include_router(user.router)

    return app
