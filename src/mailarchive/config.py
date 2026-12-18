"""Application configuration, loaded from JSON."""
import json
import os
from pathlib import Path
from typing import Optional, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

USER_PLACEHOLDER = "{user}"

_CONFIG_ENV_VAR = "MAILARCHIVE_CONFIG"
_CONFIG_DEFAULT_FILE = "config.json"

_HEADER_GROUP = ("user_header", "source_pattern", "data_pattern")
_DEFAULT_GROUP = ("default_user", "default_source_dir", "default_data_dir")
_PATTERNS = ("source_pattern", "data_pattern")


class Config(BaseModel):
    """Two ways to pick a user; at least one is required.

    header group:  user_header + patterns   "Remote-User: ana" → /source/ana
    default group: default_*                no header          → default_source_dir
    """

    # A typo must fail, not silently change who sees what.
    model_config = ConfigDict(extra="forbid")

    host: str = Field(default="127.0.0.1", description="Listen address")
    port: int = Field(default=8000, description="HTTP server port")

    user_header: Optional[str] = Field(default=None, min_length=1)
    source_pattern: Optional[str] = None
    data_pattern: Optional[str] = None

    default_user: Optional[str] = Field(default=None, min_length=1)
    default_source_dir: Optional[Path] = None
    default_data_dir: Optional[Path] = None

    ignored_labels: list[str] = Field(default=[], description="Emails with any of these are not imported")
    stripped_labels: list[str] = Field(default=[], description="Removed from emails, which are still imported")

    @model_validator(mode="after")
    def check_groups(self) -> Self:
        """Each group is all or nothing."""
        has_header = self._is_group_set(_HEADER_GROUP)
        has_default = self._is_group_set(_DEFAULT_GROUP)

        if not has_header and not has_default:
            raise ValueError(f"Set {_HEADER_GROUP} and/or {_DEFAULT_GROUP}")

        return self

    @model_validator(mode="after")
    def check_patterns(self) -> Self:
        """Without the placeholder, all users would share one folder."""
        for name in _PATTERNS:
            pattern = getattr(self, name)
            if pattern is not None and USER_PLACEHOLDER not in pattern:
                raise ValueError(f"{name} must contain {USER_PLACEHOLDER}")

        return self

    @model_validator(mode="after")
    def check_default_source(self) -> Self:
        """Fail fast if the default source folder is missing."""
        source = self.default_source_dir
        if source is not None and not source.is_dir():
            raise ValueError(f"default_source_dir is not a directory: {source}")

        return self

    def _is_group_set(self, names: tuple[str, ...]) -> bool:
        """True if all set, False if none; raises if partial."""
        missing = [name for name in names if getattr(self, name) is None]

        if missing and len(missing) < len(names):
            raise ValueError(f"Incomplete config, missing: {', '.join(missing)}")

        return not missing


def load_config(path: Path | None = None) -> Config:
    """Load from path, else $MAILARCHIVE_CONFIG, else ./config.json.

    Raises:
        FileNotFoundError: no config file.
        ValueError: invalid JSON or values.
    """
    if path is None:
        path = Path(os.environ.get(_CONFIG_ENV_VAR) or _CONFIG_DEFAULT_FILE)

    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in {path}: {e}") from e

    return Config.model_validate(data)
