"""Ingestion control."""
from http import HTTPStatus

from fastapi import APIRouter, Request

from mailarchive.routes.user import CurrentUser
from mailarchive.services.ingestion import IngestionManager
from mailarchive.types import IngestProgressDict

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


@router.post("", status_code=HTTPStatus.ACCEPTED)
def start_ingest(user: CurrentUser, request: Request) -> IngestProgressDict:
    """Start, or return the progress of the active job."""
    manager: IngestionManager = request.app.state.ingestion
    manager.start(user)
    return manager.status(user)


@router.get("/status")
def get_ingest_status(user: CurrentUser, request: Request) -> IngestProgressDict:
    """Progress, for polling."""
    manager: IngestionManager = request.app.state.ingestion
    return manager.status(user)
