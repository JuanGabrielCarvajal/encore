# SPDX-License-Identifier: GPL-3.0-or-later
"""Popup window listing the clipboard history."""

from __future__ import annotations

import time
from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk, Pango  # noqa: E402

from .. import APP_NAME, _  # noqa: E402
from ..client import Client, Entry, ServiceError, ServiceUnavailable, ShellClient  # noqa: E402
from ..presentation import icon_name, subtitle, title  # noqa: E402
from .preferences import PreferencesDialog  # noqa: E402

LIST_LIMIT = 200
QUICK_PASTE_COUNT = 9

_QUICK_PASTE_KEYS = {
    **{getattr(Gdk, f"KEY_{n}"): n for n in range(1, QUICK_PASTE_COUNT + 1)},
    **{getattr(Gdk, f"KEY_KP_{n}"): n for n in range(1, QUICK_PASTE_COUNT + 1)},
}

_KEY_HINT = _(
    "Enter: paste · Ctrl+1–9: paste entry by number · Shift+Enter: paste as plain text · "
    "Ctrl+P: pin · Shift+Delete: delete · Ctrl+,: preferences · Esc: close"
)


class EntryRow(Gtk.ListBoxRow):
    """List row showing one history entry.

    The first rows show the number used to paste them with Ctrl and a digit.
    """

    def __init__(self, entry: Entry, position: int, now_ms: int) -> None:
        super().__init__()
        self.entry = entry

        number = Gtk.Label(
            label=str(position + 1) if position < QUICK_PASTE_COUNT else "",
            width_chars=1,
            css_classes=["dim-label", "numeric"],
        )

        icon = Gtk.Image.new_from_icon_name(icon_name(entry.kind))
        icon.add_css_class("dim-label")

        heading = Gtk.Label(
            label=title(entry.kind, entry.preview, entry.mime, entry.size),
            xalign=0,
            single_line_mode=True,
            ellipsize=Pango.EllipsizeMode.END,
        )
        detail = Gtk.Label(
            label=subtitle(entry.last_used_at, entry.note, now_ms),
            xalign=0,
            single_line_mode=True,
            ellipsize=Pango.EllipsizeMode.END,
            css_classes=["dim-label", "caption"],
        )
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, spacing=2)
        text.append(heading)
        text.append(detail)

        box = Gtk.Box(spacing=12, margin_top=6, margin_bottom=6, margin_start=6, margin_end=6)
        box.append(number)
        box.append(icon)
        box.append(text)
        if entry.pinned:
            pin = Gtk.Image.new_from_icon_name("view-pin-symbolic")
            pin.set_tooltip_text(_("Pinned"))
            box.append(pin)
        self.set_child(box)


class PopupWindow(Adw.ApplicationWindow):
    """Search field and history list, operated from the keyboard.

    The window hides itself after an entry is chosen, on Escape and when it
    loses focus. ``on_paste`` receives the identifier of the chosen entry and
    whether it is to be pasted as plain text, after the window has been hidden.
    """

    def __init__(self, application: Adw.Application, client: Client, shell: ShellClient,
                 on_paste: Callable[[int, bool], None]) -> None:
        super().__init__(
            application=application,
            title=APP_NAME,
            default_width=480,
            default_height=560,
            hide_on_close=True,
        )
        self._client = client
        self._shell = shell
        self._on_paste = on_paste
        self._was_active = False

        self._search = Gtk.SearchEntry(
            placeholder_text=_("Search clipboard history"),
            hexpand=True,
        )
        self._search.connect("search-changed", lambda *_args: self.refresh())
        self._search.connect("stop-search", lambda *_args: self.close())

        self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self._list.add_css_class("navigation-sidebar")
        self._list.connect("row-activated", self._on_row_activated)
        self._scrolled = Gtk.ScrolledWindow(
            vexpand=True,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            child=self._list,
        )

        self._status = Adw.StatusPage(icon_name="edit-paste-symbolic")
        self._stack = Gtk.Stack()
        self._stack.add_named(self._scrolled, "list")
        self._stack.add_named(self._status, "status")

        hint = Gtk.Label(
            label=_KEY_HINT,
            wrap=True,
            justify=Gtk.Justification.CENTER,
            css_classes=["dim-label", "caption"],
            margin_top=6,
            margin_bottom=8,
            margin_start=12,
            margin_end=12,
        )

        preferences = Gtk.Button(
            icon_name="emblem-system-symbolic",
            tooltip_text=_("Preferences"),
            css_classes=["flat"],
        )
        preferences.connect("clicked", lambda *_args: self.open_preferences())

        search_bar = Gtk.Box(spacing=6, margin_top=12, margin_bottom=6, margin_start=12,
                             margin_end=12)
        search_bar.append(self._search)
        search_bar.append(preferences)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(search_bar)
        content.append(self._stack)
        content.append(hint)
        self.set_content(content)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key_pressed)
        self.add_controller(keys)
        self.connect("notify::is-active", self._on_active_changed)

    def prepare(self) -> None:
        """Reset the search and reload the history, selecting the most recent entry."""
        self._search.set_text("")
        self.refresh(keep_selection=False)
        self._search.grab_focus()

    def open_preferences(self) -> None:
        """Show the preferences dialog over the popup."""
        if self.get_visible_dialog() is None:
            PreferencesDialog(self._client, self._shell).present(self)

    def refresh(self, *, keep_selection: bool = True) -> None:
        """Reload the list.

        When keep_selection is true, the selected entry stays selected if it is
        still listed; otherwise the first entry is selected.
        """
        selected = self._selected_entry() if keep_selection else None
        query = self._search.get_text().strip()
        try:
            if query:
                entries = self._client.search(query, limit=LIST_LIMIT)
            else:
                entries = self._client.list(limit=LIST_LIMIT)
        except (ServiceUnavailable, ServiceError) as exc:
            self._show_status(_("History not available"), str(exc))
            return

        self._list.remove_all()
        now_ms = time.time_ns() // 1_000_000
        for position, entry in enumerate(entries):
            self._list.append(EntryRow(entry, position, now_ms))

        if not entries:
            if query:
                self._show_status(_("No results"), _("No entry contains the search text."))
            else:
                self._show_status(_("History is empty"), _("Copied content will appear here."))
            return

        self._stack.set_visible_child_name("list")
        index = 0
        if selected is not None:
            index = next((i for i, e in enumerate(entries) if e.id == selected.id), 0)
        self._select_index(index)

    def _show_status(self, heading: str, description: str) -> None:
        self._status.set_title(heading)
        self._status.set_description(description)
        self._stack.set_visible_child_name("status")

    def _selected_entry(self) -> Entry | None:
        row = self._list.get_selected_row()
        return row.entry if row is not None else None

    def _row_count(self) -> int:
        count = 0
        while self._list.get_row_at_index(count) is not None:
            count += 1
        return count

    def _select_index(self, index: int) -> None:
        count = self._row_count()
        if count == 0:
            return
        row = self._list.get_row_at_index(max(0, min(index, count - 1)))
        self._list.select_row(row)
        GLib.idle_add(self._scroll_to, row)

    def _scroll_to(self, row: Gtk.ListBoxRow) -> bool:
        ok, bounds = row.compute_bounds(self._list)
        if ok:
            adjustment = self._scrolled.get_vadjustment()
            top = bounds.get_y()
            bottom = top + bounds.get_height()
            if top < adjustment.get_value():
                adjustment.set_value(top)
            elif bottom > adjustment.get_value() + adjustment.get_page_size():
                adjustment.set_value(bottom - adjustment.get_page_size())
        return GLib.SOURCE_REMOVE

    def _move_selection(self, delta: int) -> None:
        row = self._list.get_selected_row()
        current = row.get_index() if row is not None else -1
        self._select_index(current + delta)

    def _on_key_pressed(self, _controller, keyval, _keycode, state) -> bool:
        if self.get_visible_dialog() is not None:
            return False
        shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
        control = bool(state & Gdk.ModifierType.CONTROL_MASK)

        if keyval == Gdk.KEY_Escape:
            self.close()
        elif keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            self._paste_selected(plain=shift)
        elif keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
            self._move_selection(1)
        elif keyval in (Gdk.KEY_Up, Gdk.KEY_KP_Up):
            self._move_selection(-1)
        elif keyval in (Gdk.KEY_Page_Down, Gdk.KEY_KP_Page_Down):
            self._move_selection(10)
        elif keyval in (Gdk.KEY_Page_Up, Gdk.KEY_KP_Page_Up):
            self._move_selection(-10)
        elif control and keyval in _QUICK_PASTE_KEYS:
            self._quick_paste(_QUICK_PASTE_KEYS[keyval] - 1, plain=shift)
        elif control and keyval == Gdk.KEY_comma:
            self.open_preferences()
        elif control and keyval in (Gdk.KEY_p, Gdk.KEY_P):
            self._toggle_pin()
        elif shift and keyval in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
            self._delete_selected()
        else:
            return False
        return True

    def _on_row_activated(self, _list, row: EntryRow) -> None:
        self._list.select_row(row)
        self._paste_selected(plain=False)

    def _on_active_changed(self, *_args) -> None:
        active = self.is_active()
        if self._was_active and not active and self.get_visible():
            self.close()
        self._was_active = active

    def _paste_selected(self, *, plain: bool) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        if plain and entry.kind == "image":
            return
        self._was_active = False
        self.set_visible(False)
        self._on_paste(entry.id, plain)

    def _quick_paste(self, index: int, *, plain: bool) -> None:
        if self._list.get_row_at_index(index) is None:
            return
        self._select_index(index)
        self._paste_selected(plain=plain)

    def _toggle_pin(self) -> None:
        entry = self._selected_entry()
        if entry is None:
            return
        try:
            self._client.set_pinned(entry.id, not entry.pinned)
        except (ServiceUnavailable, ServiceError) as exc:
            self._show_status(_("Could not update the entry"), str(exc))
            return
        self.refresh()

    def _delete_selected(self) -> None:
        row = self._list.get_selected_row()
        if row is None:
            return
        index = row.get_index()
        try:
            self._client.delete(row.entry.id)
        except (ServiceUnavailable, ServiceError) as exc:
            self._show_status(_("Could not delete the entry"), str(exc))
            return
        self._list.unselect_all()
        self.refresh()
        self._select_index(index)
