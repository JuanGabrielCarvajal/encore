# SPDX-License-Identifier: GPL-3.0-or-later
"""Thumbnails of image entries, generated with GdkPixbuf."""

from __future__ import annotations

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import GdkPixbuf, GLib  # noqa: E402

THUMBNAIL_SIZE = 128


def scaled_size(width: int, height: int, max_size: int) -> tuple[int, int]:
    """Return the dimensions of an image reduced to fit in a square of ``max_size``.

    Images that already fit keep their dimensions. The aspect ratio is kept and
    neither dimension falls below one pixel.
    """
    if width <= max_size and height <= max_size:
        return width, height
    scale = max_size / max(width, height)
    return max(1, round(width * scale)), max(1, round(height * scale))


def make_thumbnail(data: bytes, max_size: int = THUMBNAIL_SIZE) -> bytes:
    """Decode an image and return a PNG thumbnail that fits in ``max_size``.

    Raises:
        ValueError: If the data is not an image in a supported format.
    """
    loader = GdkPixbuf.PixbufLoader()
    loader.connect(
        "size-prepared",
        lambda ldr, width, height: ldr.set_size(*scaled_size(width, height, max_size)),
    )
    try:
        loader.write(data)
        loader.close()
    except GLib.Error as exc:
        raise ValueError(f"cannot decode image: {exc.message}") from exc

    pixbuf = loader.get_pixbuf()
    if pixbuf is None:
        raise ValueError("cannot decode image")
    width, height = scaled_size(pixbuf.get_width(), pixbuf.get_height(), max_size)
    if (width, height) != (pixbuf.get_width(), pixbuf.get_height()):
        pixbuf = pixbuf.scale_simple(width, height, GdkPixbuf.InterpType.BILINEAR)
    try:
        ok, png = pixbuf.save_to_bufferv("png", [], [])
    except GLib.Error as exc:
        raise ValueError(f"cannot encode thumbnail: {exc.message}") from exc
    if not ok:
        raise ValueError("cannot encode thumbnail")
    return bytes(png)
