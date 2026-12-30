# SPDX-License-Identifier: GPL-3.0-or-later
import sqlite3
import stat
import tempfile
import unittest
from pathlib import Path

from encore.storage import SCHEMA_VERSION, Kind, Storage, _schema_v1

DAY_MS = 86_400_000


class FakeClock:
    def __init__(self, start: int = 1_700_000_000_000) -> None:
        self.now = start

    def __call__(self) -> int:
        return self.now


class StorageTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        self.db = Storage(":memory:", clock=self.clock)

    def tearDown(self) -> None:
        self.db.close()

    def ids(self, items) -> list[int]:
        return [i.id for i in items]


class AddAndListTests(StorageTestCase):
    def test_newest_first(self):
        a = self.db.add(Kind.TEXT, "first")
        b = self.db.add(Kind.TEXT, "second")
        self.assertEqual(self.ids(self.db.list()), [b, a])

    def test_duplicate_moves_to_top_without_new_row(self):
        a = self.db.add(Kind.TEXT, "hello")
        b = self.db.add(Kind.TEXT, "world")
        again = self.db.add(Kind.TEXT, "hello", source_app="gedit")
        self.assertEqual(again, a)
        self.assertEqual(self.db.count(), 2)
        self.assertEqual(self.ids(self.db.list()), [a, b])
        item = self.db.get(a)
        self.assertEqual(item.use_count, 2)
        self.assertEqual(item.source_app, "gedit")

    def test_duplicate_without_source_keeps_previous_source(self):
        a = self.db.add(Kind.TEXT, "hello", source_app="gedit")
        self.db.add(Kind.TEXT, "hello")
        self.assertEqual(self.db.get(a).source_app, "gedit")

    def test_same_text_different_kind_is_distinct(self):
        a = self.db.add(Kind.TEXT, "<b>x</b>")
        b = self.db.add(Kind.HTML, "<b>x</b>")
        self.assertNotEqual(a, b)

    def test_rejects_empty_content(self):
        with self.assertRaises(ValueError):
            self.db.add(Kind.TEXT, "")

    def test_rejects_unknown_kind(self):
        with self.assertRaises(ValueError):
            self.db.add("video", "x")

    def test_rejects_oversized_content(self):
        db = Storage(":memory:", max_item_bytes=10)
        with self.assertRaises(ValueError):
            db.add(Kind.TEXT, "x" * 11)
        db.close()

    def test_binary_roundtrip(self):
        png = bytes(range(256)) * 4
        item_id = self.db.add(Kind.IMAGE, data=png, mime="image/png")
        content = self.db.get_content(item_id)
        self.assertEqual(content.data, png)
        self.assertEqual(content.mime, "image/png")
        self.assertEqual(self.db.get(item_id).size, len(png))

    def test_touch_moves_to_top(self):
        a = self.db.add(Kind.TEXT, "a")
        b = self.db.add(Kind.TEXT, "b")
        self.assertTrue(self.db.touch(a))
        self.assertEqual(self.ids(self.db.list()), [a, b])
        self.assertFalse(self.db.touch(999))

    def test_pinned_first(self):
        a = self.db.add(Kind.TEXT, "a")
        b = self.db.add(Kind.TEXT, "b")
        self.db.set_pinned(a, True)
        self.assertEqual(self.ids(self.db.list()), [a, b])
        self.assertTrue(self.db.get(a).pinned)

    def test_pagination(self):
        ids = [self.db.add(Kind.TEXT, f"item {n}") for n in range(5)]
        page = self.db.list(offset=1, limit=2)
        self.assertEqual(self.ids(page), [ids[3], ids[2]])


class SearchTests(StorageTestCase):
    def setUp(self):
        super().setUp()
        self.song = self.db.add(Kind.TEXT, "Mi canción favorita")
        self.sql = self.db.add(Kind.TEXT, "SELECT * FROM users WHERE id = 42")
        self.url = self.db.add(Kind.TEXT, "https://example.com/path?q=1")

    def test_substring_case_insensitive(self):
        self.assertEqual(self.ids(self.db.search("EXAMPLE")), [self.url])
        self.assertEqual(self.ids(self.db.search("ampl")), [self.url])

    def test_accent_insensitive(self):
        self.assertEqual(self.ids(self.db.search("cancion")), [self.song])

    def test_all_words_must_match(self):
        self.assertEqual(self.ids(self.db.search("select users")), [self.sql])
        self.assertEqual(self.db.search("select canción"), [])

    def test_short_terms_use_substring_match(self):
        self.assertEqual(self.ids(self.db.search("42")), [self.sql])
        self.assertEqual(self.ids(self.db.search("Mi")), [self.song])

    def test_special_characters_are_literal(self):
        self.assertEqual(self.ids(self.db.search('"*')), [])
        self.assertEqual(self.ids(self.db.search("q=1")), [self.url])
        self.assertEqual(self.db.search("%"), [])
        self.assertEqual(self.db.search("_"), [])

    def test_searches_notes(self):
        self.db.set_note(self.url, "documentación del proyecto")
        self.assertEqual(self.ids(self.db.search("documentacion")), [self.url])

    def test_empty_query_lists_all(self):
        self.assertEqual(len(self.db.search("   ")), 3)

    def test_deleted_items_disappear_from_index(self):
        self.db.delete(self.url)
        self.assertEqual(self.db.search("example"), [])

    def test_group_filter(self):
        work = self.db.create_group("Work")
        self.db.set_group(self.sql, work)
        self.assertEqual(self.ids(self.db.search("e", group_id=work)), [self.sql])


class CleanupTests(StorageTestCase):
    def test_clear_keeps_pinned_by_default(self):
        a = self.db.add(Kind.TEXT, "a")
        self.db.add(Kind.TEXT, "b")
        self.db.set_pinned(a, True)
        self.assertEqual(self.db.clear(), 1)
        self.assertEqual(self.ids(self.db.list()), [a])
        self.assertEqual(self.db.clear(keep_pinned=False), 1)
        self.assertEqual(self.db.count(), 0)

    def test_prune_by_count_spares_pinned(self):
        ids = [self.db.add(Kind.TEXT, f"item {n}") for n in range(5)]
        self.db.set_pinned(ids[0], True)
        self.assertEqual(self.db.prune(max_items=2), 2)
        self.assertEqual(self.ids(self.db.list()), [ids[0], ids[4], ids[3]])

    def test_prune_by_age(self):
        old = self.db.add(Kind.TEXT, "old")
        self.clock.now += 10 * DAY_MS
        new = self.db.add(Kind.TEXT, "new")
        self.assertEqual(self.db.prune(max_age_days=5), 1)
        self.assertIsNone(self.db.get(old))
        self.assertIsNotNone(self.db.get(new))

    def test_zero_limits_disable_pruning(self):
        self.db.add(Kind.TEXT, "a")
        self.assertEqual(self.db.prune(max_items=0, max_age_days=0), 0)


class GroupTests(StorageTestCase):
    def test_create_list_rename(self):
        b = self.db.create_group("beta")
        a = self.db.create_group("  Alpha ")
        self.assertEqual([(g.id, g.name) for g in self.db.list_groups()],
                         [(a, "Alpha"), (b, "beta")])
        self.assertTrue(self.db.rename_group(b, "Gamma"))
        with self.assertRaises(ValueError):
            self.db.rename_group(b, "Alpha")

    def test_duplicate_or_empty_names_rejected(self):
        self.db.create_group("x")
        with self.assertRaises(ValueError):
            self.db.create_group("x")
        with self.assertRaises(ValueError):
            self.db.create_group("  ")

    def test_deleting_group_keeps_items(self):
        g = self.db.create_group("tmp")
        item = self.db.add(Kind.TEXT, "keep me")
        self.db.set_group(item, g)
        self.assertEqual(self.ids(self.db.list(group_id=g)), [item])
        self.assertTrue(self.db.delete_group(g))
        self.assertIsNone(self.db.get(item).group_id)

    def test_set_unknown_group_rejected(self):
        item = self.db.add(Kind.TEXT, "x")
        with self.assertRaises(ValueError):
            self.db.set_group(item, 123)


class ThumbnailTests(StorageTestCase):
    def test_thumbnail_roundtrip(self):
        item = self.db.add(Kind.IMAGE, data=b"image", mime="image/png")
        self.assertIsNone(self.db.get_thumbnail(item))
        self.assertTrue(self.db.set_thumbnail(item, b"thumb"))
        self.assertEqual(self.db.get_thumbnail(item), b"thumb")
        self.assertTrue(self.db.set_thumbnail(item, b""))
        self.assertEqual(self.db.get_thumbnail(item), b"")

    def test_unknown_item(self):
        self.assertIsNone(self.db.get_thumbnail(999))
        self.assertFalse(self.db.set_thumbnail(999, b"thumb"))

    def test_thumbnail_does_not_affect_deduplication(self):
        item = self.db.add(Kind.IMAGE, data=b"image", mime="image/png")
        self.db.set_thumbnail(item, b"thumb")
        self.assertEqual(self.db.add(Kind.IMAGE, data=b"image", mime="image/png"), item)


class FileDatabaseTests(unittest.TestCase):
    def test_persists_and_is_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "history.db"
            with Storage(path) as db:
                item = db.add(Kind.TEXT, "persisted")
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            with Storage(path) as db:
                self.assertEqual(db.get(item).text, "persisted")
                newer = db.add(Kind.TEXT, "newer")
                self.assertEqual(db.list()[0].id, newer)

    def test_migrates_version_1_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.db"
            conn = sqlite3.connect(path)
            conn.executescript(_schema_v1())
            conn.execute(
                "INSERT INTO items (kind, text, hash, size, created_at, last_used_at)"
                " VALUES ('text', 'old entry', 'abc', 9, 1, 1)"
            )
            conn.execute("PRAGMA user_version = 1")
            conn.commit()
            conn.close()

            with Storage(path) as db:
                (item,) = db.list()
                self.assertEqual(item.text, "old entry")
                self.assertIsNone(db.get_thumbnail(item.id))
                self.assertEqual(db.search("old")[0].id, item.id)

            conn = sqlite3.connect(path)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)
            conn.close()


if __name__ == "__main__":
    unittest.main()
