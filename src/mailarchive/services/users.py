"""Turn the user header into a UserContext.

    header values ─► none ─► default user, else MissingUserError
                  ─► one  ─► validate ─► fill patterns ─► folder exists?
                  ─► many ─► InvalidUserError
"""
import re
from pathlib import Path

from mailarchive.config import USER_PLACEHOLDER, Config
from mailarchive.storage import source
from mailarchive.types import UserContext

# Becomes a folder name: no "/", no leading ".". Emails pass.
_USER_NAME = re.compile(r"[a-z0-9_][a-z0-9._@+-]*")


class UserError(Exception):
    """User cannot be resolved."""


class InvalidUserError(UserError):
    """Header value is not a usable name."""


class MissingUserError(UserError):
    """No header and no default user."""


class UnknownUserError(UserError):
    """User has no source folder."""


def resolve_user(config: Config, header_values: list[str]) -> UserContext:
    """Find the user and their folders. Raises UserError."""
    if not header_values:
        return _default_context(config)

    # Duplicates: one may be forged by the client, so trust neither.
    if len(header_values) > 1:
        raise InvalidUserError("Several user headers")

    return _header_context(config, header_values[0])


def _default_context(config: Config) -> UserContext:
    user = config.default_user
    source_dir = config.default_source_dir
    data_dir = config.default_data_dir

    if user is None or source_dir is None or data_dir is None:
        raise MissingUserError("No user header")

    return UserContext(user, source_dir, data_dir)


def _header_context(config: Config, value: str) -> UserContext:
    if config.source_pattern is None or config.data_pattern is None:
        raise InvalidUserError("User header not configured")

    # One spelling per user: "Ana" and "ana" share an index.
    user = value.strip().lower()
    if not _USER_NAME.fullmatch(user):
        raise InvalidUserError("Invalid user name")

    source_dir = _fill(config.source_pattern, user)
    if not source.source_exists(source_dir):
        raise UnknownUserError("Unknown user")

    return UserContext(user, source_dir, _fill(config.data_pattern, user))


def _fill(pattern: str, user: str) -> Path:
    """("/source/{user}", "ana") → /source/ana"""
    return Path(pattern.replace(USER_PLACEHOLDER, user))
