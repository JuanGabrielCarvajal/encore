#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Installs or removes a development build of Encore for the current user:
# an "encore" launcher that runs the source tree, the D-Bus activation files
# of the history service and the popup application, the desktop entry and
# icon, and the GNOME Shell extension. Running Encore processes are stopped so that the new code is used.
#
# Usage: tools/dev-install.sh [install|uninstall]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_ID="io.github.JuanGabrielCarvajal.Encore"
UUID="encore@juangabrielcarvajal.github.io"
LAUNCHER="$BIN_DIR/encore"
DBUS_DIR="$DATA_DIR/dbus-1/services"
DBUS_FILES=("$APP_ID.service" "$APP_ID.Service.service")
DESKTOP_FILE="$DATA_DIR/applications/$APP_ID.desktop"
ICON_DIR="$DATA_DIR/icons/hicolor"
ICON_FILE="scalable/apps/$APP_ID.svg"

stop_running() {
    pkill -f "python3 -m encore (daemon|popup)" 2> /dev/null || true
}

refresh_desktop() {
    update-desktop-database "$DATA_DIR/applications" 2> /dev/null || true
    gtk-update-icon-cache --quiet --ignore-theme-index "$ICON_DIR" 2> /dev/null || true
}

reload_dbus() {
    gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus \
        --method org.freedesktop.DBus.ReloadConfig > /dev/null || true
}

enable_extension() {
    if gnome-extensions enable "$UUID" 2> /dev/null; then
        return
    fi
    python3 - "$UUID" <<'EOF'
import ast, subprocess, sys
uuid = sys.argv[1]
raw = subprocess.check_output(["gsettings", "get", "org.gnome.shell", "enabled-extensions"], text=True)
current = ast.literal_eval(raw.removeprefix("@as ").strip())
if uuid not in current:
    subprocess.check_call(["gsettings", "set", "org.gnome.shell", "enabled-extensions", str(current + [uuid])])
EOF
}

install() {
    mkdir -p "$BIN_DIR" "$DBUS_DIR"
    stop_running

    cat > "$LAUNCHER" <<EOF
#!/bin/sh
PYTHONPATH="$ROOT/src\${PYTHONPATH:+:\$PYTHONPATH}" exec /usr/bin/python3 -m encore "\$@"
EOF
    chmod 755 "$LAUNCHER"

    for file in "${DBUS_FILES[@]}"; do
        sed "s|@bindir@|$BIN_DIR|g" "$ROOT/data/$file.in" > "$DBUS_DIR/$file"
    done
    reload_dbus

    mkdir -p "$(dirname "$DESKTOP_FILE")" "$(dirname "$ICON_DIR/$ICON_FILE")"
    sed "s|@bindir@|$BIN_DIR|g" "$ROOT/data/$APP_ID.desktop.in" > "$DESKTOP_FILE"
    command install -m 644 "$ROOT/data/icons/hicolor/$ICON_FILE" "$ICON_DIR/$ICON_FILE"
    refresh_desktop

    local tmp
    tmp="$(mktemp -d)"
    gnome-extensions pack "$ROOT/extension" --extra-source=clipboard.js --force --out-dir="$tmp"
    gnome-extensions install --force "$tmp/$UUID.shell-extension.zip"
    glib-compile-schemas "$DATA_DIR/gnome-shell/extensions/$UUID/schemas"
    rm -rf "$tmp"
    enable_extension

    echo "Installed:"
    echo "  launcher   $LAUNCHER"
    for file in "${DBUS_FILES[@]}"; do
        echo "  D-Bus      $DBUS_DIR/$file"
    done
    echo "  desktop    $DESKTOP_FILE"
    echo "  icon       $ICON_DIR/$ICON_FILE"
    echo "  extension  $UUID"
    echo
    echo "Log out and log back in to load the extension, then verify with:"
    echo "  gnome-extensions info $UUID"
    echo "  encore list"
}

uninstall() {
    gnome-extensions disable "$UUID" 2> /dev/null || true
    gnome-extensions uninstall "$UUID" 2> /dev/null || true
    stop_running
    rm -f "$LAUNCHER"
    for file in "${DBUS_FILES[@]}"; do
        rm -f "$DBUS_DIR/$file"
    done
    reload_dbus
    rm -f "$DESKTOP_FILE" "$ICON_DIR/$ICON_FILE"
    refresh_desktop
    echo "Removed the development build. The history database was kept."
}

case "${1:-install}" in
    install) install ;;
    uninstall) uninstall ;;
    *) echo "Usage: $0 [install|uninstall]" >&2; exit 2 ;;
esac
