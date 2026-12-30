# SPDX-License-Identifier: GPL-3.0-or-later
import json
import tempfile
import unittest
from pathlib import Path

from encore.config import Settings


class SettingsTests(unittest.TestCase):
    def test_update_normalizes_excluded_apps(self):
        settings = Settings()
        settings.update({"max_items": 10, "excluded_apps": [" a.desktop ", "a.desktop", "", "b"]})
        self.assertEqual(settings.max_items, 10)
        self.assertEqual(settings.excluded_apps, ["a.desktop", "b"])

    def test_invalid_update_applies_nothing(self):
        settings = Settings()
        for values in (
            {"unknown": 1},
            {"max_items": -1},
            {"max_items": True},
            {"max_items": "5"},
            {"excluded_apps": "a.desktop"},
            {"excluded_apps": [1]},
            {"max_age_days": 3, "max_items": -1},
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                settings.update(values)
        self.assertEqual(settings, Settings())

    def test_show_preview_must_be_boolean(self):
        settings = Settings()
        settings.update({"show_preview": True})
        self.assertIs(settings.show_preview, True)
        with self.assertRaises(ValueError):
            settings.update({"show_preview": 1})
        with self.assertRaises(ValueError):
            settings.update({"max_items": True})

    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            saved = Settings(max_items=42, excluded_apps=["x.desktop"])
            saved.save(path)
            self.assertEqual(Settings.load(path), saved)

    def test_load_ignores_invalid_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"max_items": -3, "max_age_days": 7, "excluded_apps": 5}))
            settings = Settings.load(path)
            self.assertEqual((settings.max_items, settings.max_age_days, settings.excluded_apps),
                             (500, 7, []))

    def test_load_missing_or_corrupt_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            self.assertEqual(Settings.load(path), Settings())
            path.write_text("{not json")
            self.assertEqual(Settings.load(path), Settings())


if __name__ == "__main__":
    unittest.main()
