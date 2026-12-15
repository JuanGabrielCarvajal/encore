# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs the GJS unit tests of the GNOME Shell extension."""

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(shutil.which("gjs"), "gjs not installed")
class ExtensionLogicTests(unittest.TestCase):
    def test_clipboard_module(self):
        result = subprocess.run(
            ["gjs", "-m", str(ROOT / "tests" / "extension" / "test_clipboard.js")],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
