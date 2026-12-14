# SPDX-License-Identifier: GPL-3.0-or-later
"""Encore: a Ditto-style clipboard manager for GNOME/Wayland."""

import gettext

APP_NAME = "Encore"
APP_ID = "io.github.JuanGabrielCarvajal.Encore"
VERSION = "0.1.0"

DBUS_NAME = APP_ID
DBUS_PATH = "/io/github/JuanGabrielCarvajal/Encore"
DBUS_INTERFACE = f"{APP_ID}.History"
DBUS_ERROR_PREFIX = f"{APP_ID}.Error"

GETTEXT_DOMAIN = "encore"
_translation = gettext.translation(GETTEXT_DOMAIN, fallback=True)
_ = _translation.gettext
