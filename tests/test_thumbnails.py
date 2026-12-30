# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

from encore.thumbnails import THUMBNAIL_SIZE, make_thumbnail, scaled_size  # noqa: E402


def png_image(width: int, height: int) -> bytes:
    """Return a PNG image of the given dimensions filled with one color."""
    pixbuf = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, width, height)
    pixbuf.fill(0x3366CCFF)
    ok, data = pixbuf.save_to_bufferv("png", [], [])
    assert ok
    return bytes(data)


def image_size(data: bytes) -> tuple[int, int]:
    loader = GdkPixbuf.PixbufLoader()
    loader.write(data)
    loader.close()
    pixbuf = loader.get_pixbuf()
    return pixbuf.get_width(), pixbuf.get_height()


class ScaledSizeTests(unittest.TestCase):
    def test_small_images_keep_their_size(self):
        self.assertEqual(scaled_size(100, 50, 128), (100, 50))

    def test_landscape_and_portrait(self):
        self.assertEqual(scaled_size(1920, 1080, 128), (128, 72))
        self.assertEqual(scaled_size(1080, 1920, 128), (72, 128))

    def test_minimum_one_pixel(self):
        self.assertEqual(scaled_size(10_000, 1, 128), (128, 1))


class MakeThumbnailTests(unittest.TestCase):
    def test_large_image_is_reduced(self):
        self.assertEqual(image_size(make_thumbnail(png_image(640, 320))),
                         (THUMBNAIL_SIZE, THUMBNAIL_SIZE // 2))

    def test_small_image_keeps_its_size(self):
        self.assertEqual(image_size(make_thumbnail(png_image(20, 10))), (20, 10))

    def test_invalid_data(self):
        with self.assertRaises(ValueError):
            make_thumbnail(b"not an image")


if __name__ == "__main__":
    unittest.main()
