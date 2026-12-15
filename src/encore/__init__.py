# SPDX-License-Identifier: GPL-3.0-or-later
"""Encore: a Ditto-style clipboard manager for GNOME/Wayland."""

import gettext

APP_NAME = "Encore"
APP_ID = "io.github.JuanGabrielCarvajal.Encore"
VERSION = "0.1.0"

DBUS_NAME = f"{APP_ID}.Service"
DBUS_PATH = "/io/github/JuanGabrielCarvajal/Encore/History"
DBUS_INTERFACE = f"{APP_ID}.History"
DBUS_ERROR_PREFIX = f"{APP_ID}.Error"

SHELL_DBUS_NAME = "org.gnome.Shell"
SHELL_DBUS_PATH = "/io/github/JuanGabrielCarvajal/Encore/Shell"
SHELL_DBUS_INTERFACE = f"{APP_ID}.Shell"

GETTEXT_DOMAIN = "encore"
_translation = gettext.translation(GETTEXT_DOMAIN, fallback=True)
_ = _translation.gettext
