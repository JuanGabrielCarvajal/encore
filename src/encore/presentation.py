# SPDX-License-Identifier: GPL-3.0-or-later
"""Text shown for history entries in the user interface.

This module has no GTK dependency so that it can be unit tested.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import PurePosixPath
from urllib.parse import unquote, urlparse

from . import _

TITLE_MAX_CHARS = 200

_ICONS = {
    "text": "text-x-generic-symbolic",
    "html": "text-x-generic-symbolic",
    "image": "image-x-generic-symbolic",
    "files": "folder-symbolic",
}


def icon_name(kind: str) -> str:
    """Return the symbolic icon name for an entry kind."""
    return _ICONS.get(kind, "edit-paste-symbolic")


def human_size(size: int) -> str:
    """Format a byte count with a binary unit, for example "1.5 KiB"."""
    value = float(size)
    for unit in ("B", "KiB", "MiB"):
        if value < 1024 or unit == "MiB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GiB"


def _file_name(uri: str) -> str:
    parsed = urlparse(uri)
    path = unquote(parsed.path) if parsed.scheme in ("file", "") else uri
    return PurePosixPath(path).name or path


def file_paths(text: str) -> list[str]:
    """Return the local paths of a newline-separated file URI list.

    URIs that do not refer to local files are returned unchanged.
    """
    paths = []
    for line in text.splitlines():
        uri = line.strip()
        if not uri:
            continue
        parsed = urlparse(uri)
        paths.append(unquote(parsed.path) if parsed.scheme == "file" else uri)
    return paths


def details(kind: str, mime: str, size: int, text: str = "", width: int = 0,
            height: int = 0) -> str:
    """Describe the full content of an entry for the preview pane.

    Text is described by its length, images by format and dimensions, and file
    lists by the number of files. The size in bytes is appended in every case.
    """
    if kind == "image":
        subtype = mime.partition("/")[2].upper() or _("unknown format")
        parts = [_("{format} image").format(format=subtype)]
        if width and height:
            parts.append(f"{width} × {height}")
    elif kind == "files":
        count = len(file_paths(text))
        parts = [_("1 file") if count == 1 else _("{count} files").format(count=count)]
    else:
        lines = len(text.splitlines()) or 1
        parts = [
            _("HTML") if kind == "html" else _("Text"),
            _("{count} characters").format(count=len(text)),
            _("1 line") if lines == 1 else _("{count} lines").format(count=lines),
        ]
    parts.append(human_size(size))
    return " · ".join(parts)


def title(kind: str, preview: str, mime: str, size: int) -> str:
    """Return a single-line title for an entry.

    Text is reduced to its first non-blank line with whitespace collapsed.
    Images are described by format and size, and file lists by file names.
    """
    if kind == "image":
        subtype = mime.partition("/")[2].upper() or _("unknown format")
        return _("Image ({format}, {size})").format(format=subtype, size=human_size(size))

    if kind == "files":
        uris = [line for line in preview.splitlines() if line.strip()]
        names = [_file_name(uri) for uri in uris]
        if not names:
            return _("Files")
        if len(names) == 1:
            return names[0]
        return _("{count} files: {names}").format(count=len(names), names=", ".join(names))

    for line in preview.splitlines():
        collapsed = " ".join(line.split())
        if collapsed:
            if len(collapsed) > TITLE_MAX_CHARS:
                return collapsed[: TITLE_MAX_CHARS - 1] + "…"
            return collapsed
    return _("(blank text)")


def relative_time(timestamp_ms: int, now_ms: int) -> str:
    """Describe a past moment relative to ``now_ms``, for example "5 min ago"."""
    seconds = max(0, (now_ms - timestamp_ms) // 1000)
    if seconds < 60:
        return _("just now")
    if seconds < 3600:
        return _("{n} min ago").format(n=seconds // 60)
    if seconds < 86_400:
        return _("{n} h ago").format(n=seconds // 3600)

    moment = datetime.fromtimestamp(timestamp_ms / 1000)
    today = datetime.fromtimestamp(now_ms / 1000).date()
    days = (today - moment.date()).days
    if days == 1:
        return _("yesterday {time}").format(time=moment.strftime("%H:%M"))
    return moment.strftime("%Y-%m-%d %H:%M")


def subtitle(last_used_at: int, note: str, now_ms: int) -> str:
    """Return the secondary line of an entry: when it was last used and its note."""
    when = relative_time(last_used_at, now_ms)
    note = " ".join(note.split())
    return f"{when} · {note}" if note else when
