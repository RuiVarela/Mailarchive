"""Current user: shared dependency and endpoint."""
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from mailarchive.config import Config
from mailarchive.services import users
from mailarchive.services.ingestion import IngestionManager
from mailarchive.types import UserContext, UserStateDict

router = APIRouter(prefix="/api/me", tags=["user"])

_ERROR_STATUS: dict[type[users.UserError], HTTPStatus] = {
    users.InvalidUserError: HTTPStatus.BAD_REQUEST,
    users.MissingUserError: HTTPStatus.UNAUTHORIZED,
    users.UnknownUserError: HTTPStatus.FORBIDDEN,
}


def current_user(request: Request) -> UserContext:
    """Resolve the caller. Every mail endpoint must depend on this."""
    config: Config = request.app.state.config
    header = config.user_header
    values = request.headers.getlist(header) if header else []

    try:
        return users.resolve_user(config, values)
    except users.UserError as e:
        raise HTTPException(_ERROR_STATUS[type(e)], str(e)) from e


CurrentUser = Annotated[UserContext, Depends(current_user)]


@router.get("")
def get_me(user: CurrentUser, request: Request) -> UserStateDict:
    """Name and index state; folder paths stay private."""
    manager: IngestionManager = request.app.state.ingestion
    return manager.user_state(user)
