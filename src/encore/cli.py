# SPDX-License-Identifier: GPL-3.0-or-later
"""Command-line interface.

``encore daemon`` runs the history service, ``encore popup`` runs the popup
window application, and the other subcommands talk to the service over D-Bus.
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

from . import APP_NAME, VERSION, _


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="encore",
        description=_("Encore clipboard manager."),
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    p = sub.add_parser("daemon", help=_("run the background service"))
    p.add_argument("--db", type=Path, help=_("history database path"))
    p.add_argument("-v", "--verbose", action="store_true", help=_("verbose logging"))

    sub.add_parser(
        "popup",
        help=_("run the popup window application (accepts GApplication options)"),
    )

    sub.add_parser("preferences", help=_("open the preferences"))

    p = sub.add_parser("add", help=_("add text to the history (reads stdin if omitted)"))
    p.add_argument("text", nargs="?")

    p = sub.add_parser("list", help=_("show the most recent items"))
    p.add_argument("-n", "--limit", type=int, default=20)
    p.add_argument("-g", "--group", type=int, help=_("only items in this group id"))

    p = sub.add_parser("search", help=_("search the history"))
    p.add_argument("query")
    p.add_argument("-n", "--limit", type=int, default=20)

    p = sub.add_parser("show", help=_("print the full content of an item"))
    p.add_argument("id", type=int)

    for name, help_text in (
        ("pin", _("pin an item so it is never deleted")),
        ("unpin", _("unpin an item")),
        ("delete", _("delete an item")),
    ):
        sub.add_parser(name, help=help_text).add_argument("id", type=int)

    p = sub.add_parser("clear", help=_("delete the history (keeps pinned items)"))
    p.add_argument("--all", action="store_true", help=_("also delete pinned items"))

    sub.add_parser("groups", help=_("list groups"))
    return parser


def _one_line(text: str, width: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= width else text[: width - 1] + "…"


def _print_entries(entries) -> None:
    if not entries:
        print(_("(no items)"))
        return
    for e in entries:
        when = datetime.fromtimestamp(e.last_used_at / 1000).strftime("%Y-%m-%d %H:%M")
        pin = "*" if e.pinned else " "
        label = e.preview if e.kind in ("text", "html", "files") else f"[{e.kind} {e.mime}]"
        print(f"{e.id:>6} {pin} {when}  {_one_line(label)}")


def main(argv: list[str] | None = None) -> int:
    """Entry point of the ``encore`` command. Returns the process exit code."""
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "popup":
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
        from .ui.application import run as run_popup

        return run_popup(["encore", *argv[1:]])

    args = _build_parser().parse_args(argv)

    if args.command == "daemon":
        logging.basicConfig(
            level=logging.DEBUG if args.verbose else logging.INFO,
            format="%(levelname)s %(name)s: %(message)s",
        )
        from .service import run

        return run(args.db)

    if args.command == "preferences":
        return _open_preferences()

    from .client import Client, ServiceError, ServiceUnavailable

    try:
        client = Client()
        return _run_client_command(client, args)
    except ServiceUnavailable:
        print(_("Encore service is not running. Start it with: encore daemon"), file=sys.stderr)
        return 2
    except ServiceError as exc:
        print(_("Error: {}").format(exc), file=sys.stderr)
        return 1


def _open_preferences() -> int:
    """Activate the ``preferences`` action of the popup application over D-Bus."""
    import gi

    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib

    from . import APP_ID

    try:
        Gio.bus_get_sync(Gio.BusType.SESSION, None).call_sync(
            APP_ID, "/" + APP_ID.replace(".", "/"), "org.freedesktop.Application",
            "ActivateAction", GLib.Variant("(sava{sv})", ("preferences", [], {})),
            None, Gio.DBusCallFlags.NONE, 10_000, None,
        )
    except GLib.Error as exc:
        print(_("Could not open the preferences: {}").format(exc.message), file=sys.stderr)
        return 1
    return 0


def _run_client_command(client, args) -> int:
    def not_found() -> int:
        print(_("No item with id {}").format(args.id), file=sys.stderr)
        return 1

    match args.command:
        case "add":
            text = args.text if args.text is not None else sys.stdin.read()
            print(client.add_text(text, source_app="encore-cli"))
        case "list":
            _print_entries(client.list(group_id=args.group, limit=args.limit))
        case "search":
            _print_entries(client.search(args.query, limit=args.limit))
        case "show":
            text, data, _mime = client.get_content(args.id)
            if data:
                sys.stdout.buffer.write(data)
            else:
                sys.stdout.write(text)
        case "pin" | "unpin":
            if not client.set_pinned(args.id, args.command == "pin"):
                return not_found()
        case "delete":
            if not client.delete(args.id):
                return not_found()
        case "clear":
            print(_("{} items deleted").format(client.clear(keep_pinned=not args.all)))
        case "groups":
            for gid, name in client.list_groups():
                print(f"{gid:>6}  {name}")
    return 0
