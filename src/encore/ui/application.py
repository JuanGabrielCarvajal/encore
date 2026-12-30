# SPDX-License-Identifier: GPL-3.0-or-later
"""GTK application that owns the popup window.

The application stays resident after its first start so that the popup opens
without delay. The GNOME Shell extension opens and closes it by activating the
``toggle`` action over D-Bus. After an entry has been chosen, the extension is
asked to place it on the clipboard and paste it into the previously focused
window.
"""

from __future__ import annotations

import logging
import signal

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from .. import (  # noqa: E402
    APP_ID,
    DBUS_INTERFACE,
    DBUS_NAME,
    DBUS_PATH,
    SHELL_DBUS_INTERFACE,
    SHELL_DBUS_NAME,
    SHELL_DBUS_PATH,
)
from ..client import Client, ShellClient  # noqa: E402
from .window import PopupWindow  # noqa: E402

log = logging.getLogger(__name__)


class EncoreApplication(Adw.Application):
    """Resident application providing the ``toggle``, ``show``, ``preferences``
    and ``quit`` actions."""

    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self._window: PopupWindow | None = None
        self._client: Client | None = None
        self._changed_subscription = 0

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        Gtk.Window.set_default_icon_name(APP_ID)
        self.hold()
        for name, callback in (
            ("toggle", self.toggle_popup),
            ("show", self.show_popup),
            ("preferences", self.show_preferences),
            ("quit", self.quit),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_args, cb=callback: cb())
            self.add_action(action)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self._on_sigint)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self._on_sigint)

    def do_activate(self) -> None:
        self.show_popup()

    def do_shutdown(self) -> None:
        connection = self.get_dbus_connection()
        if connection is not None and self._changed_subscription:
            connection.signal_unsubscribe(self._changed_subscription)
        Adw.Application.do_shutdown(self)

    def _on_sigint(self) -> bool:
        self.quit()
        return GLib.SOURCE_REMOVE

    def _ensure_window(self) -> PopupWindow:
        if self._window is None:
            connection = self.get_dbus_connection()
            self._client = Client(connection)
            self._window = PopupWindow(
                self, self._client, ShellClient(connection), self._request_paste,
            )
            if connection is not None:
                self._changed_subscription = connection.signal_subscribe(
                    DBUS_NAME, DBUS_INTERFACE, "Changed", DBUS_PATH, None,
                    Gio.DBusSignalFlags.NONE, self._on_history_changed,
                )
        return self._window

    def show_popup(self) -> None:
        """Reload the history and present the popup."""
        window = self._ensure_window()
        window.prepare()
        window.present()

    def show_preferences(self) -> None:
        """Present the popup with the preferences dialog open."""
        self.show_popup()
        self._window.open_preferences()

    def toggle_popup(self) -> None:
        """Hide the popup if it is visible, otherwise show it."""
        if self._window is not None and self._window.get_visible():
            self._window.close()
        else:
            self.show_popup()

    def _on_history_changed(self, *_args) -> None:
        if self._window is not None and self._window.get_visible():
            self._window.refresh()

    def _request_paste(self, item_id: int, plain: bool) -> None:
        """Ask the GNOME Shell extension to paste an entry into the previous window."""
        connection = self.get_dbus_connection()
        if connection is None:
            return
        connection.call(
            SHELL_DBUS_NAME, SHELL_DBUS_PATH, SHELL_DBUS_INTERFACE, "Paste",
            GLib.Variant("(xb)", (item_id, plain)), None,
            Gio.DBusCallFlags.NO_AUTO_START, 2000, None, self._on_paste_done,
        )

    @staticmethod
    def _on_paste_done(connection: Gio.DBusConnection, result: Gio.AsyncResult) -> None:
        try:
            connection.call_finish(result)
        except GLib.Error as exc:
            log.warning("The GNOME Shell extension could not paste: %s", exc.message)


def run(argv: list[str]) -> int:
    """Run the application with GApplication command-line arguments."""
    return EncoreApplication().run(argv)
