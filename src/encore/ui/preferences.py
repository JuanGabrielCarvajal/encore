# SPDX-License-Identifier: GPL-3.0-or-later
"""Preferences dialog: popup shortcut, history limits and excluded applications."""

from __future__ import annotations

import logging
from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, Gtk  # noqa: E402

from .. import _  # noqa: E402
from ..client import Client, ServiceError, ServiceUnavailable, ShellClient  # noqa: E402

log = logging.getLogger(__name__)

MIB = 1024 * 1024

_MODIFIER_KEYVALS = frozenset({
    Gdk.KEY_Shift_L, Gdk.KEY_Shift_R, Gdk.KEY_Control_L, Gdk.KEY_Control_R,
    Gdk.KEY_Alt_L, Gdk.KEY_Alt_R, Gdk.KEY_Meta_L, Gdk.KEY_Meta_R,
    Gdk.KEY_Super_L, Gdk.KEY_Super_R, Gdk.KEY_Hyper_L, Gdk.KEY_Hyper_R,
    Gdk.KEY_ISO_Level3_Shift, Gdk.KEY_ISO_Level5_Shift, Gdk.KEY_Caps_Lock,
    Gdk.KEY_Num_Lock,
})
_REQUIRED_MODIFIERS = (
    Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK
)


def _is_function_key(keyval: int) -> bool:
    return Gdk.KEY_F1 <= keyval <= Gdk.KEY_F35


def _application_info(app_id: str) -> Gio.DesktopAppInfo | None:
    try:
        return Gio.DesktopAppInfo.new(app_id)
    except TypeError:
        return None


def _application_icon(info: Gio.AppInfo | None) -> Gtk.Image:
    icon = info.get_icon() if info is not None else None
    image = Gtk.Image.new_from_gicon(icon) if icon else Gtk.Image.new_from_icon_name(
        "application-x-executable-symbolic")
    image.set_pixel_size(32)
    return image


class ShortcutDialog(Adw.Dialog):
    """Records a key combination for the popup shortcut.

    The current shortcut is suspended in the GNOME Shell extension while the
    dialog is open, so that pressing it does not close the popup.
    """

    def __init__(self, shell: ShellClient, on_chosen: Callable[[str], None]) -> None:
        super().__init__(title=_("Set Shortcut"), content_width=380)
        self._shell = shell
        self._on_chosen = on_chosen

        self._message = Gtk.Label(
            label=_("Press the new key combination, or Escape to cancel."),
            wrap=True,
            justify=Gtk.Justification.CENTER,
        )
        self._error = Gtk.Label(wrap=True, css_classes=["error"], visible=False)
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=12,
            margin_top=18, margin_bottom=24, margin_start=24, margin_end=24,
        )
        box.append(self._message)
        box.append(self._error)

        toolbar = Adw.ToolbarView(content=box)
        toolbar.add_top_bar(Adw.HeaderBar())
        self.set_child(toolbar)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key_pressed)
        self.add_controller(keys)
        self.connect("map", lambda *_args: self._suspend(True))
        self.connect("closed", lambda *_args: self._suspend(False))

    def _suspend(self, suspended: bool) -> None:
        try:
            self._shell.suspend_shortcut(suspended)
        except ServiceUnavailable as exc:
            log.warning("Could not suspend the popup shortcut: %s", exc)

    def _on_key_pressed(self, controller, keyval, keycode, state) -> bool:
        modifiers = state & Gtk.accelerator_get_default_mod_mask()
        if keyval == Gdk.KEY_Escape and not modifiers:
            self.close()
            return True
        if keyval in _MODIFIER_KEYVALS:
            return True

        display = self.get_display()
        found, base_keyval, *_rest = display.translate_key(keycode, 0, controller.get_group())
        keyval = Gdk.keyval_to_lower(base_keyval if found else keyval)

        if not modifiers & _REQUIRED_MODIFIERS and not _is_function_key(keyval):
            self._show_error(_("The shortcut must include Ctrl, Alt or Super."))
            return True
        if not Gtk.accelerator_valid(keyval, modifiers):
            self._show_error(_("This key combination cannot be used."))
            return True

        self._on_chosen(Gtk.accelerator_name(keyval, modifiers))
        self.close()
        return True

    def _show_error(self, text: str) -> None:
        self._error.set_label(text)
        self._error.set_visible(True)


class AppChooserDialog(Adw.Dialog):
    """Searchable list of installed applications."""

    def __init__(self, excluded: set[str], on_chosen: Callable[[str], None]) -> None:
        super().__init__(title=_("Choose Application"), content_width=420, content_height=520)
        self._on_chosen = on_chosen

        self._search = Gtk.SearchEntry(placeholder_text=_("Search applications"), hexpand=True)
        self._list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self._list.add_css_class("boxed-list")
        self._list.set_filter_func(self._filter)
        self._list.connect("row-activated", self._on_row_activated)
        self._search.connect("search-changed", lambda *_args: self._list.invalidate_filter())

        apps = [
            info for info in Gio.AppInfo.get_all()
            if info.should_show() and info.get_id() and info.get_id() not in excluded
        ]
        apps.sort(key=lambda info: info.get_display_name().casefold())
        for info in apps:
            row = Adw.ActionRow(
                title=info.get_display_name(), subtitle=info.get_id(), activatable=True,
            )
            row.add_prefix(_application_icon(info))
            row.app_id = info.get_id()
            self._list.append(row)

        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=12,
            margin_top=6, margin_bottom=12, margin_start=12, margin_end=12,
        )
        box.append(self._search)
        box.append(self._list)
        scrolled = Gtk.ScrolledWindow(
            child=box, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER,
        )
        toolbar = Adw.ToolbarView(content=scrolled)
        toolbar.add_top_bar(Adw.HeaderBar())
        self.set_child(toolbar)
        self.set_focus(self._search)

    def _filter(self, row: Adw.ActionRow) -> bool:
        query = self._search.get_text().strip().casefold()
        return not query or query in row.get_title().casefold() or query in row.app_id.casefold()

    def _on_row_activated(self, _list, row: Adw.ActionRow) -> None:
        self._on_chosen(row.app_id)
        self.close()


class PreferencesDialog(Adw.PreferencesDialog):
    """Edits the popup shortcut immediately and the history settings on close."""

    def __init__(self, client: Client, shell: ShellClient) -> None:
        super().__init__(title=_("Preferences"), content_width=460, content_height=560)
        self._client = client
        self._shell = shell
        self._changes: dict[str, object] = {}

        try:
            self._settings = client.get_settings()
        except (ServiceUnavailable, ServiceError) as exc:
            log.warning("Could not read settings: %s", exc)
            self._settings = None

        page = Adw.PreferencesPage(title=_("General"), icon_name="preferences-system-symbolic")
        page.add(self._build_shortcut_group())
        page.add(self._build_history_group())
        page.add(self._build_excluded_group())
        self.add(page)
        self.connect("closed", lambda *_args: self._apply())

    def _build_shortcut_group(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup(title=_("Popup"))
        self._shortcut_label = Adw.ShortcutLabel(
            accelerator="", disabled_text=_("Disabled"), valign=Gtk.Align.CENTER,
        )
        self._shortcut_row = Adw.ActionRow(
            title=_("Keyboard shortcut"),
            subtitle=_("Opens and closes the clipboard history"),
            activatable=True,
        )
        self._shortcut_row.add_suffix(self._shortcut_label)
        self._shortcut_row.connect("activated", lambda *_args: self._choose_shortcut())
        group.add(self._shortcut_row)

        preview_row = Adw.SwitchRow(
            title=_("Show preview"),
            subtitle=_("Displays the full content of the selected entry (F3)"),
            active=bool((self._settings or {}).get("show_preview", False)),
            sensitive=self._settings is not None,
        )
        preview_row.connect(
            "notify::active",
            lambda row, _pspec: self._changes.__setitem__("show_preview", row.get_active()),
        )
        group.add(preview_row)

        try:
            accelerators = self._shell.get_shortcut()
            self._shortcut_label.set_accelerator(accelerators[0] if accelerators else "")
        except ServiceUnavailable:
            self._shortcut_row.set_sensitive(False)
            self._shortcut_row.set_subtitle(_("Requires the Encore GNOME Shell extension"))
        return group

    def _build_history_group(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup(
            title=_("History"),
            description=_("Pinned entries are never deleted. Lower limits take effect "
                          "when this window is closed."),
        )
        settings = self._settings or {}
        rows = (
            ("max_items", _("Maximum number of entries"), None, 10, 100_000, 10, 1),
            ("max_age_days", _("Delete entries unused for (days)"),
             _("0 keeps entries indefinitely"), 0, 3650, 1, 1),
            ("max_item_bytes", _("Maximum entry size (MiB)"),
             _("Larger content is not saved"), 1, 200, 1, MIB),
        )
        for key, title, subtitle, lower, upper, step, unit in rows:
            row = Adw.SpinRow.new_with_range(lower, upper, step)
            row.set_title(title)
            if subtitle:
                row.set_subtitle(subtitle)
            if key in settings:
                row.set_value(settings[key] // unit)
            row.connect(
                "notify::value",
                lambda spin, _pspec, key=key, unit=unit: self._changes.__setitem__(
                    key, int(spin.get_value()) * unit),
            )
            row.set_sensitive(self._settings is not None)
            group.add(row)
        return group

    def _build_excluded_group(self) -> Adw.PreferencesGroup:
        self._excluded = list((self._settings or {}).get("excluded_apps", []))
        self._excluded_group = Adw.PreferencesGroup(
            title=_("Excluded Applications"),
            description=_("Content copied from these applications is not saved."),
        )
        add_button = Gtk.Button(
            icon_name="list-add-symbolic", tooltip_text=_("Add Application"),
            valign=Gtk.Align.CENTER, css_classes=["flat"],
        )
        add_button.connect("clicked", lambda *_args: self._choose_application())
        add_button.set_sensitive(self._settings is not None)
        self._excluded_group.set_header_suffix(add_button)
        self._excluded_rows: list[Gtk.Widget] = []
        self._fill_excluded()
        return self._excluded_group

    def _fill_excluded(self) -> None:
        for row in self._excluded_rows:
            self._excluded_group.remove(row)
        self._excluded_rows = []

        if not self._excluded:
            empty = Adw.ActionRow(title=_("No excluded applications"))
            empty.add_css_class("dim-label")
            self._excluded_rows.append(empty)

        for app_id in self._excluded:
            info = _application_info(app_id)
            row = Adw.ActionRow(
                title=info.get_display_name() if info else app_id,
                subtitle=app_id if info else _("Not installed"),
            )
            row.add_prefix(_application_icon(info))
            remove = Gtk.Button(
                icon_name="user-trash-symbolic", tooltip_text=_("Remove"),
                valign=Gtk.Align.CENTER, css_classes=["flat"],
            )
            remove.connect("clicked", lambda *_args, app_id=app_id: self._remove_excluded(app_id))
            row.add_suffix(remove)
            self._excluded_rows.append(row)

        for row in self._excluded_rows:
            self._excluded_group.add(row)

    def _choose_shortcut(self) -> None:
        ShortcutDialog(self._shell, self._set_shortcut).present(self)

    def _set_shortcut(self, accelerator: str) -> None:
        try:
            self._shell.set_shortcut([accelerator])
        except ServiceUnavailable as exc:
            self.add_toast(Adw.Toast(title=_("Could not change the shortcut: {}").format(exc)))
            return
        self._shortcut_label.set_accelerator(accelerator)

    def _choose_application(self) -> None:
        AppChooserDialog(set(self._excluded), self._add_excluded).present(self)

    def _add_excluded(self, app_id: str) -> None:
        if app_id not in self._excluded:
            self._excluded.append(app_id)
            self._changes["excluded_apps"] = list(self._excluded)
            self._fill_excluded()

    def _remove_excluded(self, app_id: str) -> None:
        self._excluded.remove(app_id)
        self._changes["excluded_apps"] = list(self._excluded)
        self._fill_excluded()

    def _apply(self) -> None:
        if not self._changes or self._settings is None:
            return
        try:
            self._client.set_settings(**self._changes)
        except (ServiceUnavailable, ServiceError) as exc:
            log.warning("Could not save settings: %s", exc)
        self._changes = {}
