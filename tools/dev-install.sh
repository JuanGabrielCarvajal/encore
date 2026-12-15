#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Installs or removes a development build of Encore for the current user:
# an "encore" launcher that runs the source tree, the D-Bus activation file
# and the GNOME Shell extension.
#
# Usage: tools/dev-install.sh [install|uninstall]

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_ID="io.github.JuanGabrielCarvajal.Encore"
UUID="encore@juangabrielcarvajal.github.io"
LAUNCHER="$BIN_DIR/encore"
DBUS_SERVICE="$DATA_DIR/dbus-1/services/$APP_ID.service"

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
    mkdir -p "$BIN_DIR" "$(dirname "$DBUS_SERVICE")"

    cat > "$LAUNCHER" <<EOF
#!/bin/sh
PYTHONPATH="$ROOT/src\${PYTHONPATH:+:\$PYTHONPATH}" exec /usr/bin/python3 -m encore "\$@"
EOF
    chmod 755 "$LAUNCHER"

    sed "s|@bindir@|$BIN_DIR|g" "$ROOT/data/$APP_ID.service.in" > "$DBUS_SERVICE"
    reload_dbus

    local tmp
    tmp="$(mktemp -d)"
    gnome-extensions pack "$ROOT/extension" --extra-source=clipboard.js --force --out-dir="$tmp"
    gnome-extensions install --force "$tmp/$UUID.shell-extension.zip"
    rm -rf "$tmp"
    enable_extension

    echo "Installed:"
    echo "  launcher   $LAUNCHER"
    echo "  D-Bus      $DBUS_SERVICE"
    echo "  extension  $UUID"
    echo
    echo "Log out and log back in to load the extension, then verify with:"
    echo "  gnome-extensions info $UUID"
    echo "  encore list"
}

uninstall() {
    gnome-extensions disable "$UUID" 2> /dev/null || true
    gnome-extensions uninstall "$UUID" 2> /dev/null || true
    rm -f "$LAUNCHER" "$DBUS_SERVICE"
    reload_dbus
    echo "Removed the development build. The history database was kept."
}

case "${1:-install}" in
    install) install ;;
    uninstall) uninstall ;;
    *) echo "Usage: $0 [install|uninstall]" >&2; exit 2 ;;
esac
