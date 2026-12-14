# SPDX-License-Identifier: GPL-3.0-or-later
"""File locations (XDG) and user settings."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

log = logging.getLogger(__name__)

_DIR_NAME = "encore"


def _xdg_dir(env_var: str, fallback: str) -> Path:
    value = os.environ.get(env_var)
    base = Path(value) if value and os.path.isabs(value) else Path.home() / fallback
    return base / _DIR_NAME


def data_dir() -> Path:
    return _xdg_dir("XDG_DATA_HOME", ".local/share")


def config_dir() -> Path:
    return _xdg_dir("XDG_CONFIG_HOME", ".config")


def default_db_path() -> Path:
    return data_dir() / "history.db"


def settings_path() -> Path:
    return config_dir() / "settings.json"


@dataclass
class Settings:
    """User settings stored as JSON.

    Attributes:
        max_items: Maximum number of unpinned items kept; older ones are deleted.
        max_age_days: Unpinned items unused for longer than this are deleted.
            A value of 0 disables the limit.
        max_item_bytes: Clipboard contents larger than this are not stored.
    """

    max_items: int = 500
    max_age_days: int = 30
    max_item_bytes: int = 20 * 1024 * 1024

    @classmethod
    def load(cls, path: Path | None = None) -> Settings:
        """Load settings, falling back to defaults for missing or invalid values."""
        path = path or settings_path()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError) as exc:
            log.warning("Ignoring unreadable settings file %s: %s", path, exc)
            return cls()

        settings = cls()
        if not isinstance(raw, dict):
            return settings
        for field in fields(cls):
            value = raw.get(field.name)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                setattr(settings, field.name, value)
        return settings

    def save(self, path: Path | None = None) -> None:
        """Write the settings atomically."""
        path = path or settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
