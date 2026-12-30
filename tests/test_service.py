# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end tests: run `encore daemon` on a private D-Bus session bus."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from encore import DBUS_NAME  # noqa: E402
from encore.client import Client, ServiceError  # noqa: E402

SRC_DIR = Path(__file__).resolve().parent.parent / "src"


def png_size(data: bytes) -> tuple[int, int]:
    """Return the width and height recorded in the header of a PNG image."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG image")
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


@unittest.skipUnless(shutil.which("dbus-daemon"), "dbus-daemon not installed")
class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        Gio.TestDBus.unset()
        cls.bus = Gio.TestDBus.new(Gio.TestDBusFlags.NONE)
        cls.bus.up()
        cls.address = cls.bus.get_bus_address()

        cls.env = {
            **os.environ,
            "DBUS_SESSION_BUS_ADDRESS": cls.address,
            "PYTHONPATH": str(SRC_DIR),
            "XDG_CONFIG_HOME": cls.tmp.name,
            "XDG_DATA_HOME": cls.tmp.name,
        }
        cls.daemon = subprocess.Popen(
            [sys.executable, "-m", "encore", "daemon",
             "--db", str(Path(cls.tmp.name) / "history.db")],
            env=cls.env,
        )
        cls.conn = Gio.DBusConnection.new_for_address_sync(
            cls.address,
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
            | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
            None, None,
        )
        cls._wait_for_name()
        cls.client = Client(cls.conn)

    @classmethod
    def _wait_for_name(cls):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            reply = cls.conn.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus",
                "org.freedesktop.DBus", "NameHasOwner",
                GLib.Variant("(s)", (DBUS_NAME,)), GLib.VariantType("(b)"),
                Gio.DBusCallFlags.NONE, -1, None,
            )
            if reply.unpack()[0]:
                return
            if cls.daemon.poll() is not None:
                raise RuntimeError("encore daemon exited early")
            time.sleep(0.05)
        raise TimeoutError("encore daemon did not appear on the bus")

    @classmethod
    def tearDownClass(cls):
        cls.daemon.terminate()
        cls.daemon.wait(timeout=10)
        cls.conn.close_sync(None)
        cls.bus.down()
        cls.tmp.cleanup()

    def setUp(self):
        self.client.clear(keep_pinned=False)

    def cli(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "encore", *args],
            env=self.env, input=stdin, capture_output=True, text=True, timeout=10,
        )

    def test_version(self):
        from encore import VERSION
        self.assertEqual(self.client.version(), VERSION)

    def test_add_list_search(self):
        a = self.client.add_text("hola mundo")
        b = self.client.add_text("adiós")
        self.assertEqual([e.id for e in self.client.list()], [b, a])
        self.assertEqual([e.id for e in self.client.search("adios")], [b])
        entry = self.client.list()[0]
        self.assertEqual((entry.kind, entry.preview, entry.group_id), ("text", "adiós", None))

    def test_get_entry(self):
        item = self.client.add_text("single entry")
        entry = self.client.get(item)
        self.assertEqual((entry.id, entry.kind, entry.preview), (item, "text", "single entry"))
        with self.assertRaises(ServiceError):
            self.client.get(424242)

    def test_binary_content(self):
        data = b"\x89PNG\r\n\x1a\n\x00\xff" * 100
        item = self.client.add("image", "", data, "image/png")
        self.assertEqual(self.client.get_content(item), ("", data, "image/png"))

    def test_thumbnail(self):
        from encore.thumbnails import THUMBNAIL_SIZE
        from test_thumbnails import png_image

        item = self.client.add("image", "", png_image(400, 200), "image/png")
        received = []
        self.client.get_thumbnail_async(item, received.append)
        self.wait_for(received)
        texture = png_size(received[0])
        self.assertEqual(texture, (THUMBNAIL_SIZE, THUMBNAIL_SIZE // 2))

    def test_thumbnail_of_other_entries_is_empty(self):
        text = self.client.add_text("not an image")
        broken = self.client.add("image", "", b"not a picture", "image/png")
        received = []
        self.client.get_thumbnail_async(text, received.append)
        self.client.get_thumbnail_async(broken, received.append)
        self.client.get_thumbnail_async(424242, received.append)
        self.wait_for(received, count=3)
        self.assertEqual(received, [b"", b"", None])

    def test_get_content_async(self):
        item = self.client.add_text("asynchronous")
        received = []
        self.client.get_content_async(item, received.append)
        self.wait_for(received)
        self.assertEqual(received, [("asynchronous", b"", "text/plain")])

    def test_show_preview_setting(self):
        self.assertIs(self.client.get_settings()["show_preview"], False)
        try:
            self.client.set_settings(show_preview=True)
            self.assertIs(self.client.get_settings()["show_preview"], True)
        finally:
            self.client.set_settings(show_preview=False)

    def wait_for(self, received: list, count: int = 1) -> None:
        ctx = GLib.MainContext.default()
        deadline = time.monotonic() + 5
        while len(received) < count and time.monotonic() < deadline:
            ctx.iteration(False)
            time.sleep(0.01)
        self.assertEqual(len(received), count)

    def test_pin_and_clear(self):
        a = self.client.add_text("keep")
        self.client.add_text("drop")
        self.assertTrue(self.client.set_pinned(a, True))
        self.assertEqual(self.client.clear(), 1)
        self.assertEqual([e.id for e in self.client.list()], [a])

    def test_groups(self):
        g = self.client.create_group("Snippets")
        item = self.client.add_text("for the group")
        self.assertTrue(self.client.set_group(item, g))
        self.assertEqual([e.id for e in self.client.list(group_id=g)], [item])
        self.assertIn((g, "Snippets"), self.client.list_groups())
        self.assertTrue(self.client.delete_group(g))

    def test_settings_roundtrip_and_excluded_apps(self):
        original = self.client.get_settings()
        self.assertEqual(original["max_items"], 500)
        try:
            self.client.set_settings(excluded_apps=["org.example.Secret.desktop"], max_items=50)
            self.assertEqual(self.client.get_settings()["max_items"], 50)
            saved = json.loads((Path(self.tmp.name) / "encore" / "settings.json").read_text())
            self.assertEqual(saved["excluded_apps"], ["org.example.Secret.desktop"])

            self.assertEqual(
                self.client.add("text", "secret", b"", "text/plain", "org.example.Secret.desktop"),
                -1,
            )
            self.assertEqual(self.client.search("secret"), [])
            self.assertGreater(self.client.add("text", "public", b"", "text/plain", "other.desktop"), 0)
        finally:
            self.client.set_settings(excluded_apps=[], max_items=original["max_items"])

    def test_set_settings_rejects_invalid_values(self):
        with self.assertRaises(ServiceError):
            self.client.set_settings(unknown=1)
        with self.assertRaises(ServiceError):
            self.client.set_settings(max_items=-5)

    def test_lower_limit_prunes_immediately(self):
        for n in range(5):
            self.client.add_text(f"entry {n}")
        try:
            self.client.set_settings(max_items=2)
            self.assertEqual(len(self.client.list()), 2)
        finally:
            self.client.set_settings(max_items=500)

    def test_invalid_args_report_errors(self):
        with self.assertRaises(ServiceError):
            self.client.add_text("")
        with self.assertRaises(ServiceError):
            self.client.get_content(424242)

    def test_changed_signal(self):
        received = []
        sub = self.conn.signal_subscribe(
            DBUS_NAME, None, "Changed", None, None, Gio.DBusSignalFlags.NONE,
            lambda *args: received.append(args),
        )
        try:
            self.client.add_text("signal me")
            ctx = GLib.MainContext.default()
            deadline = time.monotonic() + 5
            while not received and time.monotonic() < deadline:
                ctx.iteration(False)
                time.sleep(0.01)
            self.assertTrue(received)
        finally:
            self.conn.signal_unsubscribe(sub)

    def test_cli_roundtrip(self):
        added = self.cli("add", stdin="desde la terminal\nlínea 2")
        self.assertEqual(added.returncode, 0, added.stderr)
        item_id = added.stdout.strip()

        listed = self.cli("list")
        self.assertIn("desde la terminal línea 2", listed.stdout)

        shown = self.cli("show", item_id)
        self.assertEqual(shown.stdout, "desde la terminal\nlínea 2")

        self.assertEqual(self.cli("pin", item_id).returncode, 0)
        self.assertRegex(self.cli("search", "terminal").stdout, r"^\s*\d+ \* ")
        self.assertEqual(self.cli("delete", "999999").returncode, 1)
        self.assertEqual(self.cli("delete", item_id).returncode, 0)

    def test_cli_without_service(self):
        env = {**self.env, "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent/bus"}
        result = subprocess.run(
            [sys.executable, "-m", "encore", "list"],
            env=env, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("encore daemon", result.stderr)


if __name__ == "__main__":
    unittest.main()
