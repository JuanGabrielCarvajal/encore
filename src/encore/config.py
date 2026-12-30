# SPDX-License-Identifier: GPL-3.0-or-later
"""File locations (XDG) and user settings."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field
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
            A value of 0 disables the limit.
        max_age_days: Unpinned items unused for longer than this are deleted.
            A value of 0 disables the limit.
        max_item_bytes: Clipboard contents larger than this are not stored.
        excluded_apps: Desktop file identifiers of applications whose copied
            content is not stored, for example "org.keepassxc.KeePassXC.desktop".
        show_preview: Whether the popup shows the preview pane.
    """

    max_items: int = 500
    max_age_days: int = 30
    max_item_bytes: int = 20 * 1024 * 1024
    excluded_apps: list[str] = field(default_factory=list)
    show_preview: bool = False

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
        for name in _FIELD_TYPES:
            if name not in raw:
                continue
            try:
                settings.update({name: raw[name]})
            except ValueError as exc:
                log.warning("Ignoring invalid setting %s: %s", name, exc)
        return settings

    def update(self, values: dict[str, object]) -> None:
        """Validate and apply new values.

        Raises:
            ValueError: If a key is unknown or a value has the wrong type. No
                value is applied in that case.
        """
        validated: dict[str, object] = {}
        for name, value in values.items():
            expected = _FIELD_TYPES.get(name)
            if expected is None:
                raise ValueError(f"unknown setting {name!r}")
            if expected is int:
                if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                    raise ValueError(f"{name} must be a non-negative integer")
            elif expected is bool:
                if not isinstance(value, bool):
                    raise ValueError(f"{name} must be a boolean")
            elif not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise ValueError(f"{name} must be a list of strings")
            else:
                value = list(dict.fromkeys(v.strip() for v in value if v.strip()))
            validated[name] = value
        for name, value in validated.items():
            setattr(self, name, value)

    def to_dict(self) -> dict[str, object]:
        """Return the settings as a dictionary of plain values."""
        return asdict(self)

    def save(self, path: Path | None = None) -> None:
        """Write the settings atomically."""
        path = path or settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)


_FIELD_TYPES: dict[str, type] = {
    "max_items": int,
    "max_age_days": int,
    "max_item_bytes": int,
    "excluded_apps": list,
    "show_preview": bool,
}
