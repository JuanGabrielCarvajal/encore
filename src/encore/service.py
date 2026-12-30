# SPDX-License-Identifier: GPL-3.0-or-later
"""Background service exposing the clipboard history over D-Bus.

The GNOME Shell extension feeds clipboard changes into ``Add``; the popup
window and the CLI query and manage the history through the same API.

``Add`` returns -1 without storing anything when the content comes from an
excluded application.

``GetThumbnail`` returns a PNG thumbnail of an image entry, generated on the
first request and stored with the entry. It returns an empty array for other
entries and for images that cannot be decoded.

Each entry returned by ``List`` and ``Search`` has the signature ``(xsssbxsxt)``:
id, kind, preview, mime type, pinned, group id (-1 for none), note,
last use in milliseconds since the epoch, and size in bytes.
"""

from __future__ import annotations

import logging
import signal
from collections.abc import Callable
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from . import DBUS_ERROR_PREFIX, DBUS_INTERFACE, DBUS_NAME, DBUS_PATH, VERSION
from .config import Settings, default_db_path
from .storage import Item, Kind, Storage

log = logging.getLogger(__name__)

ITEM_SIGNATURE = "(xsssbxsxt)"
PREVIEW_CHARS = 500
NO_GROUP = -1

INTERFACE_XML = f"""
<node>
  <interface name="{DBUS_INTERFACE}">
    <property name="Version" type="s" access="read"/>

    <method name="Add">
      <arg direction="in" name="kind" type="s"/>
      <arg direction="in" name="text" type="s"/>
      <arg direction="in" name="data" type="ay"/>
      <arg direction="in" name="mime" type="s"/>
      <arg direction="in" name="source_app" type="s"/>
      <arg direction="out" name="id" type="x"/>
    </method>
    <method name="List">
      <arg direction="in" name="group_id" type="x"/>
      <arg direction="in" name="offset" type="u"/>
      <arg direction="in" name="limit" type="u"/>
      <arg direction="out" name="items" type="a{ITEM_SIGNATURE}"/>
    </method>
    <method name="Search">
      <arg direction="in" name="query" type="s"/>
      <arg direction="in" name="group_id" type="x"/>
      <arg direction="in" name="limit" type="u"/>
      <arg direction="out" name="items" type="a{ITEM_SIGNATURE}"/>
    </method>
    <method name="Get">
      <arg direction="in" name="id" type="x"/>
      <arg direction="out" name="item" type="{ITEM_SIGNATURE}"/>
    </method>
    <method name="GetContent">
      <arg direction="in" name="id" type="x"/>
      <arg direction="out" name="text" type="s"/>
      <arg direction="out" name="data" type="ay"/>
      <arg direction="out" name="mime" type="s"/>
    </method>
    <method name="GetThumbnail">
      <arg direction="in" name="id" type="x"/>
      <arg direction="out" name="png" type="ay"/>
    </method>
    <method name="Touch">
      <arg direction="in" name="id" type="x"/>
      <arg direction="out" name="found" type="b"/>
    </method>
    <method name="SetPinned">
      <arg direction="in" name="id" type="x"/>
      <arg direction="in" name="pinned" type="b"/>
      <arg direction="out" name="found" type="b"/>
    </method>
    <method name="SetNote">
      <arg direction="in" name="id" type="x"/>
      <arg direction="in" name="note" type="s"/>
      <arg direction="out" name="found" type="b"/>
    </method>
    <method name="SetGroup">
      <arg direction="in" name="id" type="x"/>
      <arg direction="in" name="group_id" type="x"/>
      <arg direction="out" name="found" type="b"/>
    </method>
    <method name="Delete">
      <arg direction="in" name="id" type="x"/>
      <arg direction="out" name="found" type="b"/>
    </method>
    <method name="Clear">
      <arg direction="in" name="keep_pinned" type="b"/>
      <arg direction="out" name="deleted" type="u"/>
    </method>

    <method name="GetSettings">
      <arg direction="out" name="settings" type="a{{sv}}"/>
    </method>
    <method name="SetSettings">
      <arg direction="in" name="settings" type="a{{sv}}"/>
    </method>

    <method name="ListGroups">
      <arg direction="out" name="groups" type="a(xs)"/>
    </method>
    <method name="CreateGroup">
      <arg direction="in" name="name" type="s"/>
      <arg direction="out" name="id" type="x"/>
    </method>
    <method name="RenameGroup">
      <arg direction="in" name="id" type="x"/>
      <arg direction="in" name="name" type="s"/>
      <arg direction="out" name="found" type="b"/>
    </method>
    <method name="DeleteGroup">
      <arg direction="in" name="id" type="x"/>
      <arg direction="out" name="found" type="b"/>
    </method>

    <signal name="Changed"/>
  </interface>
</node>
"""

_READ_ONLY = {
    "Get", "List", "Search", "GetContent", "GetThumbnail", "ListGroups", "GetSettings",
}

SETTING_SIGNATURES = {
    "max_items": "u",
    "max_age_days": "u",
    "max_item_bytes": "u",
    "excluded_apps": "as",
    "show_preview": "b",
}
NOT_STORED = -1


class InvalidArgs(Exception):
    """A D-Bus caller passed invalid arguments."""


def _item_tuple(item: Item) -> tuple:
    return (
        item.id,
        str(item.kind),
        item.text[:PREVIEW_CHARS],
        item.mime,
        item.pinned,
        item.group_id if item.group_id is not None else NO_GROUP,
        item.note,
        item.last_used_at,
        item.size,
    )


def _group_arg(group_id: int) -> int | None:
    return None if group_id < 0 else group_id


class HistoryService:
    """Exports a Storage on D-Bus and emits ``Changed`` after every modification."""

    def __init__(
        self, storage: Storage, settings: Settings, settings_file: Path | None = None
    ) -> None:
        self.storage = storage
        self.settings = settings
        self.settings_file = settings_file
        self._connection: Gio.DBusConnection | None = None
        self._handlers: dict[str, Callable[[GLib.Variant], GLib.Variant]] = {
            "Add": self._add,
            "List": self._list,
            "Search": self._search,
            "Get": self._get,
            "GetContent": self._get_content,
            "GetThumbnail": self._get_thumbnail,
            "Touch": lambda p: self._bool(self.storage.touch(p[0])),
            "SetPinned": lambda p: self._bool(self.storage.set_pinned(p[0], p[1])),
            "SetNote": lambda p: self._bool(self.storage.set_note(p[0], p[1])),
            "SetGroup": lambda p: self._bool(
                self.storage.set_group(p[0], _group_arg(p[1]))
            ),
            "Delete": lambda p: self._bool(self.storage.delete(p[0])),
            "Clear": lambda p: GLib.Variant(
                "(u)", (self.storage.clear(keep_pinned=p[0]),)
            ),
            "GetSettings": self._get_settings,
            "SetSettings": self._set_settings,
            "ListGroups": self._list_groups,
            "CreateGroup": lambda p: GLib.Variant(
                "(x)", (self.storage.create_group(p[0]),)
            ),
            "RenameGroup": lambda p: self._bool(self.storage.rename_group(p[0], p[1])),
            "DeleteGroup": lambda p: self._bool(self.storage.delete_group(p[0])),
        }

    def register(self, connection: Gio.DBusConnection) -> None:
        """Export the history object on the given connection."""
        node = Gio.DBusNodeInfo.new_for_xml(INTERFACE_XML)
        connection.register_object(
            DBUS_PATH,
            node.interfaces[0],
            self._on_method_call,
            self._on_get_property,
            None,
        )
        self._connection = connection

    def _on_get_property(self, _conn, _sender, _path, _iface, name):
        if name == "Version":
            return GLib.Variant("s", VERSION)
        return None

    def _on_method_call(
        self, _conn, _sender, _path, _iface, method, params, invocation
    ) -> None:
        handler = self._handlers.get(method)
        if handler is None:
            invocation.return_dbus_error(
                "org.freedesktop.DBus.Error.UnknownMethod", f"Unknown method {method}"
            )
            return
        try:
            result = handler(params)
        except (ValueError, InvalidArgs) as exc:
            invocation.return_dbus_error(f"{DBUS_ERROR_PREFIX}.InvalidArgs", str(exc))
            return
        except Exception as exc:
            log.exception("Error handling %s", method)
            invocation.return_dbus_error(f"{DBUS_ERROR_PREFIX}.Failed", str(exc))
            return
        invocation.return_value(result)
        if method not in _READ_ONLY:
            self._emit_changed()

    def _emit_changed(self) -> None:
        if self._connection is not None:
            self._connection.emit_signal(
                None, DBUS_PATH, DBUS_INTERFACE, "Changed", None
            )

    @staticmethod
    def _bool(value: bool) -> GLib.Variant:
        return GLib.Variant("(b)", (value,))

    def _add(self, params: GLib.Variant) -> GLib.Variant:
        kind = params.get_child_value(0).get_string()
        text = params.get_child_value(1).get_string()
        data = params.get_child_value(2).get_data_as_bytes().get_data()
        mime = params.get_child_value(3).get_string()
        source_app = params.get_child_value(4).get_string()
        if source_app and source_app in self.settings.excluded_apps:
            return GLib.Variant("(x)", (NOT_STORED,))
        try:
            item_id = self.storage.add(kind, text, data, mime, source_app)
        except ValueError as exc:
            raise InvalidArgs(str(exc)) from exc
        self.storage.prune(
            max_items=self.settings.max_items,
            max_age_days=self.settings.max_age_days,
        )
        return GLib.Variant("(x)", (item_id,))

    def _list(self, params: GLib.Variant) -> GLib.Variant:
        group_id, offset, limit = params.unpack()
        items = self.storage.list(
            group_id=_group_arg(group_id), offset=offset, limit=limit
        )
        return GLib.Variant(f"(a{ITEM_SIGNATURE})", ([_item_tuple(i) for i in items],))

    def _search(self, params: GLib.Variant) -> GLib.Variant:
        query, group_id, limit = params.unpack()
        items = self.storage.search(query, group_id=_group_arg(group_id), limit=limit)
        return GLib.Variant(f"(a{ITEM_SIGNATURE})", ([_item_tuple(i) for i in items],))

    def _get(self, params: GLib.Variant) -> GLib.Variant:
        (item_id,) = params.unpack()
        item = self.storage.get(item_id)
        if item is None:
            raise InvalidArgs(f"no item with id {item_id}")
        return GLib.Variant(f"({ITEM_SIGNATURE})", (_item_tuple(item),))

    def _get_content(self, params: GLib.Variant) -> GLib.Variant:
        (item_id,) = params.unpack()
        content = self.storage.get_content(item_id)
        if content is None:
            raise InvalidArgs(f"no item with id {item_id}")
        return GLib.Variant("(says)", (content.text, content.data, content.mime))

    def _get_thumbnail(self, params: GLib.Variant) -> GLib.Variant:
        (item_id,) = params.unpack()
        item = self.storage.get(item_id)
        if item is None:
            raise InvalidArgs(f"no item with id {item_id}")
        if item.kind != Kind.IMAGE:
            return GLib.Variant("(ay)", (b"",))
        thumbnail = self.storage.get_thumbnail(item_id)
        if thumbnail is None:
            from .thumbnails import make_thumbnail

            content = self.storage.get_content(item_id)
            try:
                thumbnail = make_thumbnail(content.data)
            except ValueError as exc:
                log.warning("No thumbnail for item %d: %s", item_id, exc)
                thumbnail = b""
            self.storage.set_thumbnail(item_id, thumbnail)
        return GLib.Variant("(ay)", (thumbnail,))

    def _get_settings(self, _params: GLib.Variant) -> GLib.Variant:
        values = {
            name: GLib.Variant(SETTING_SIGNATURES[name], value)
            for name, value in self.settings.to_dict().items()
        }
        return GLib.Variant("(a{sv})", (values,))

    def _set_settings(self, params: GLib.Variant) -> GLib.Variant:
        (values,) = params.unpack()
        self.settings.update(values)
        self.settings.save(self.settings_file)
        self.storage.max_item_bytes = self.settings.max_item_bytes
        self.storage.prune(
            max_items=self.settings.max_items,
            max_age_days=self.settings.max_age_days,
        )
        return None

    def _list_groups(self, _params: GLib.Variant) -> GLib.Variant:
        groups = [(g.id, g.name) for g in self.storage.list_groups()]
        return GLib.Variant("(a(xs))", (groups,))

    def prune(self) -> bool:
        """Apply the configured history limits. Used as a periodic GLib source."""
        deleted = self.storage.prune(
            max_items=self.settings.max_items,
            max_age_days=self.settings.max_age_days,
        )
        if deleted:
            log.info("Pruned %d old items", deleted)
            self._emit_changed()
        return GLib.SOURCE_CONTINUE


def run(db_path: Path | None = None) -> int:
    """Run the service until it receives SIGINT/SIGTERM. Returns an exit code."""
    settings = Settings.load()
    storage = Storage(db_path or default_db_path(), max_item_bytes=settings.max_item_bytes)
    service = HistoryService(storage, settings)
    loop = GLib.MainLoop()
    exit_code = 0

    def on_bus_acquired(connection: Gio.DBusConnection, _name: str) -> None:
        service.register(connection)

    def on_name_acquired(_connection, name: str) -> None:
        log.info("Encore %s running as %s", VERSION, name)

    def on_name_lost(_connection, name: str) -> None:
        nonlocal exit_code
        log.error("Could not own %s: is another Encore service running?", name)
        exit_code = 1
        loop.quit()

    owner_id = Gio.bus_own_name(
        Gio.BusType.SESSION,
        DBUS_NAME,
        Gio.BusNameOwnerFlags.NONE,
        on_bus_acquired,
        on_name_acquired,
        on_name_lost,
    )
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: loop.quit() or False)
    service.prune()
    GLib.timeout_add_seconds(3600, service.prune)

    try:
        loop.run()
    finally:
        Gio.bus_unown_name(owner_id)
        storage.close()
    return exit_code
