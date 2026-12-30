# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
from datetime import datetime

from encore.presentation import (
    details,
    file_paths,
    human_size,
    icon_name,
    relative_time,
    subtitle,
    title,
)

MINUTE = 60_000
HOUR = 60 * MINUTE


class TitleTests(unittest.TestCase):
    def test_first_non_blank_line_collapsed(self):
        self.assertEqual(title("text", "\n\n  hello    world \nsecond", "", 0), "hello world")

    def test_blank_text(self):
        self.assertEqual(title("text", " \n\t", "", 0), "(blank text)")

    def test_long_text_truncated(self):
        result = title("text", "x" * 500, "", 0)
        self.assertEqual(len(result), 200)
        self.assertTrue(result.endswith("…"))

    def test_image(self):
        self.assertEqual(title("image", "", "image/png", 2048), "Image (PNG, 2.0 KiB)")

    def test_single_file(self):
        self.assertEqual(
            title("files", "file:///home/user/My%20Notes.txt", "text/uri-list", 0),
            "My Notes.txt",
        )

    def test_several_files(self):
        self.assertEqual(
            title("files", "file:///a/one.txt\nfile:///b/two.png", "text/uri-list", 0),
            "2 files: one.txt, two.png",
        )


class PreviewTests(unittest.TestCase):
    def test_file_paths(self):
        text = "file:///home/user/My%20Notes.txt\n\nsftp://host/remote.txt\n"
        self.assertEqual(file_paths(text), ["/home/user/My Notes.txt", "sftp://host/remote.txt"])

    def test_text_details(self):
        self.assertEqual(details("text", "text/plain", 11, text="hello\nworld"),
                         "Text · 11 characters · 2 lines · 11 B")
        self.assertEqual(details("html", "text/html", 2048, text="one"),
                         "HTML · 3 characters · 1 line · 2.0 KiB")

    def test_image_details(self):
        self.assertEqual(details("image", "image/png", 2048, width=1920, height=1080),
                         "PNG image · 1920 × 1080 · 2.0 KiB")
        self.assertEqual(details("image", "image/jpeg", 10), "JPEG image · 10 B")

    def test_files_details(self):
        self.assertEqual(details("files", "text/uri-list", 20, text="file:///a"),
                         "1 file · 20 B")
        self.assertEqual(details("files", "text/uri-list", 20, text="file:///a\nfile:///b"),
                         "2 files · 20 B")


class FormattingTests(unittest.TestCase):
    def test_human_size(self):
        self.assertEqual(human_size(512), "512 B")
        self.assertEqual(human_size(1536), "1.5 KiB")
        self.assertEqual(human_size(5 * 1024 * 1024), "5.0 MiB")

    def test_icon_names(self):
        self.assertEqual(icon_name("image"), "image-x-generic-symbolic")
        self.assertEqual(icon_name("unknown"), "edit-paste-symbolic")

    def test_relative_time(self):
        now = int(datetime(2026, 12, 15, 12, 0).timestamp() * 1000)
        self.assertEqual(relative_time(now - 10_000, now), "just now")
        self.assertEqual(relative_time(now - 5 * MINUTE, now), "5 min ago")
        self.assertEqual(relative_time(now - 3 * HOUR, now), "3 h ago")
        yesterday = int(datetime(2026, 12, 14, 9, 30).timestamp() * 1000)
        self.assertEqual(relative_time(yesterday, now), "yesterday 09:30")
        older = int(datetime(2026, 11, 2, 8, 5).timestamp() * 1000)
        self.assertEqual(relative_time(older, now), "2026-11-02 08:05")

    def test_subtitle_with_note(self):
        now = 10 * HOUR
        self.assertEqual(subtitle(now, "  project\nnotes ", now), "just now · project notes")
        self.assertEqual(subtitle(now, "", now), "just now")


if __name__ == "__main__":
    unittest.main()
