# SPDX-License-Identifier: GPL-3.0-or-later
"""Synchronous D-Bus client for the Encore history service."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from . import (
    DBUS_INTERFACE,
    DBUS_NAME,
    DBUS_PATH,
    SHELL_DBUS_INTERFACE,
    SHELL_DBUS_NAME,
    SHELL_DBUS_PATH,
)
from .service import ITEM_SIGNATURE, NO_GROUP, SETTING_SIGNATURES

_TIMEOUT_MS = 5000

log = logging.getLogger(__name__)


class ServiceUnavailable(Exception):
    """The Encore service is not running on the session bus."""


class ServiceError(Exception):
    """The service rejected a request."""


@dataclass(frozen=True, slots=True)
class Entry:
    """A history entry as returned by List and Search."""

    id: int
    kind: str
    preview: str
    mime: str
    pinned: bool
    group_id: int | None
    note: str
    last_used_at: int
    size: int


def _entry(values: tuple) -> Entry:
    id_, kind, preview, mime, pinned, group_id, note, last_used_at, size = values
    return Entry(
        id_, kind, preview, mime, pinned,
        None if group_id == NO_GROUP else group_id,
        note, last_used_at, size,
    )


class Client:
    """Blocking client for the history service on the session bus.

    Calls start the service through D-Bus activation when it is not running.
    """

    def __init__(self, connection: Gio.DBusConnection | None = None) -> None:
        try:
            self._conn = connection or Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error as exc:
            raise ServiceUnavailable(exc.message) from exc

    def _call(self, method: str, signature: str | None, args: tuple, reply: str):
        params = GLib.Variant(signature, args) if signature else None
        try:
            result = self._conn.call_sync(
                DBUS_NAME, DBUS_PATH, DBUS_INTERFACE, method, params,
                GLib.VariantType(reply), Gio.DBusCallFlags.NONE,
                _TIMEOUT_MS, None,
            )
        except GLib.Error as exc:
            remote = Gio.DBusError.get_remote_error(exc) or ""
            message = Gio.DBusError.strip_remote_error(exc) or exc.message
            if remote in (
                "org.freedesktop.DBus.Error.ServiceUnknown",
                "org.freedesktop.DBus.Error.NameHasNoOwner",
            ):
                raise ServiceUnavailable(message) from exc
            raise ServiceError(exc.message if not remote else message) from exc
        return result

    def add_text(self, text: str, source_app: str = "") -> int:
        return self.add("text", text, b"", "text/plain", source_app)

    def add(self, kind: str, text: str, data: bytes, mime: str, source_app: str = "") -> int:
        result = self._call(
            "Add", "(ssayss)", (kind, text, data, mime, source_app), "(x)"
        )
        return result.unpack()[0]

    def list(self, group_id: int | None = None, offset: int = 0, limit: int = 100) -> list[Entry]:
        result = self._call(
            "List", "(xuu)",
            (NO_GROUP if group_id is None else group_id, offset, limit),
            f"(a{ITEM_SIGNATURE})",
        )
        return [_entry(v) for v in result.unpack()[0]]

    def search(self, query: str, group_id: int | None = None, limit: int = 100) -> list[Entry]:
        result = self._call(
            "Search", "(sxu)",
            (query, NO_GROUP if group_id is None else group_id, limit),
            f"(a{ITEM_SIGNATURE})",
        )
        return [_entry(v) for v in result.unpack()[0]]

    def get(self, item_id: int) -> Entry:
        result = self._call("Get", "(x)", (item_id,), f"({ITEM_SIGNATURE})")
        return _entry(result.unpack()[0])

    def get_content(self, item_id: int) -> tuple[str, bytes, str]:
        result = self._call("GetContent", "(x)", (item_id,), "(says)")
        text = result.get_child_value(0).get_string()
        data = result.get_child_value(1).get_data_as_bytes().get_data()
        mime = result.get_child_value(2).get_string()
        return text, data, mime

    def get_content_async(
        self, item_id: int, callback: Callable[[tuple[str, bytes, str] | None], None]
    ) -> None:
        """Fetch the content of an entry without blocking; None is passed on failure."""
        self._call_async(
            "GetContent", GLib.Variant("(x)", (item_id,)), "(says)", callback,
            lambda r: (
                r.get_child_value(0).get_string(),
                r.get_child_value(1).get_data_as_bytes().get_data(),
                r.get_child_value(2).get_string(),
            ),
        )

    def get_thumbnail_async(self, item_id: int, callback: Callable[[bytes | None], None]) -> None:
        """Fetch the PNG thumbnail of an image entry without blocking.

        The callback receives the PNG data, an empty value when the entry has no
        thumbnail, or None on failure.
        """
        self._call_async(
            "GetThumbnail", GLib.Variant("(x)", (item_id,)), "(ay)", callback,
            lambda r: r.get_child_value(0).get_data_as_bytes().get_data(),
        )

    def _call_async(self, method: str, params: GLib.Variant, reply: str,
                    callback: Callable, convert: Callable[[GLib.Variant], object]) -> None:
        def done(connection: Gio.DBusConnection, result: Gio.AsyncResult) -> None:
            try:
                value = convert(connection.call_finish(result))
            except GLib.Error as exc:
                log.warning("%s failed: %s", method, exc.message)
                value = None
            callback(value)

        self._conn.call(
            DBUS_NAME, DBUS_PATH, DBUS_INTERFACE, method, params,
            GLib.VariantType(reply), Gio.DBusCallFlags.NONE, _TIMEOUT_MS, None, done,
        )

    def touch(self, item_id: int) -> bool:
        return self._call("Touch", "(x)", (item_id,), "(b)").unpack()[0]

    def set_pinned(self, item_id: int, pinned: bool) -> bool:
        return self._call("SetPinned", "(xb)", (item_id, pinned), "(b)").unpack()[0]

    def set_note(self, item_id: int, note: str) -> bool:
        return self._call("SetNote", "(xs)", (item_id, note), "(b)").unpack()[0]

    def set_group(self, item_id: int, group_id: int | None) -> bool:
        gid = NO_GROUP if group_id is None else group_id
        return self._call("SetGroup", "(xx)", (item_id, gid), "(b)").unpack()[0]

    def delete(self, item_id: int) -> bool:
        return self._call("Delete", "(x)", (item_id,), "(b)").unpack()[0]

    def clear(self, keep_pinned: bool = True) -> int:
        return self._call("Clear", "(b)", (keep_pinned,), "(u)").unpack()[0]

    def get_settings(self) -> dict[str, object]:
        return dict(self._call("GetSettings", None, (), "(a{sv})").unpack()[0])

    def set_settings(self, **values: object) -> None:
        """Change settings, for example ``set_settings(max_items=100)``."""
        try:
            variants = {
                name: GLib.Variant(SETTING_SIGNATURES[name], value)
                for name, value in values.items()
            }
        except (KeyError, TypeError, OverflowError) as exc:
            raise ServiceError(f"invalid setting: {exc}") from exc
        self._call("SetSettings", "(a{sv})", (variants,), "()")

    def list_groups(self) -> list[tuple[int, str]]:
        return list(self._call("ListGroups", None, (), "(a(xs))").unpack()[0])

    def create_group(self, name: str) -> int:
        return self._call("CreateGroup", "(s)", (name,), "(x)").unpack()[0]

    def rename_group(self, group_id: int, name: str) -> bool:
        return self._call("RenameGroup", "(xs)", (group_id, name), "(b)").unpack()[0]

    def delete_group(self, group_id: int) -> bool:
        return self._call("DeleteGroup", "(x)", (group_id,), "(b)").unpack()[0]

    def version(self) -> str:
        result = self._conn.call_sync(
            DBUS_NAME, DBUS_PATH, "org.freedesktop.DBus.Properties", "Get",
            GLib.Variant("(ss)", (DBUS_INTERFACE, "Version")),
            GLib.VariantType("(v)"), Gio.DBusCallFlags.NONE,
            _TIMEOUT_MS, None,
        )
        return result.unpack()[0]


class ShellClient:
    """Blocking client for the D-Bus object exported by the GNOME Shell extension.

    The extension is never auto-started; ``ServiceUnavailable`` is raised when
    it is not enabled.
    """

    def __init__(self, connection: Gio.DBusConnection | None = None) -> None:
        try:
            self._conn = connection or Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error as exc:
            raise ServiceUnavailable(exc.message) from exc

    def _call(self, method: str, signature: str | None, args: tuple, reply: str):
        params = GLib.Variant(signature, args) if signature else None
        try:
            return self._conn.call_sync(
                SHELL_DBUS_NAME, SHELL_DBUS_PATH, SHELL_DBUS_INTERFACE, method, params,
                GLib.VariantType(reply), Gio.DBusCallFlags.NO_AUTO_START,
                _TIMEOUT_MS, None,
            )
        except GLib.Error as exc:
            raise ServiceUnavailable(
                Gio.DBusError.strip_remote_error(exc) or exc.message
            ) from exc

    def get_shortcut(self) -> list[str]:
        """Return the accelerators that open the popup."""
        return list(self._call("GetShortcut", None, (), "(as)").unpack()[0])

    def set_shortcut(self, accelerators: list[str]) -> None:
        self._call("SetShortcut", "(as)", (accelerators,), "()")

    def suspend_shortcut(self, suspended: bool) -> None:
        """Disable the popup shortcut while a new one is being recorded."""
        self._call("SuspendShortcut", "(b)", (suspended,), "()")
