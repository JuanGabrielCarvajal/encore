# SPDX-License-Identifier: GPL-3.0-or-later
"""Persistent clipboard history backed by SQLite with FTS5 search.

This module has no GTK/GLib dependency so it can be tested and reused on its own.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

SCHEMA_VERSION = 2

_MIN_FTS_TERM = 3


class Kind(StrEnum):
    """Type of clipboard content. FILES holds newline-separated file URIs."""

    TEXT = "text"
    HTML = "html"
    IMAGE = "image"
    FILES = "files"


@dataclass(frozen=True, slots=True)
class Item:
    """Metadata of a history entry. Timestamps are milliseconds since the epoch."""

    id: int
    kind: Kind
    text: str
    mime: str
    size: int
    pinned: bool
    group_id: int | None
    note: str
    source_app: str
    created_at: int
    last_used_at: int
    use_count: int


@dataclass(frozen=True, slots=True)
class Content:
    """Full content of a history entry."""

    text: str
    data: bytes
    mime: str


@dataclass(frozen=True, slots=True)
class Group:
    """A user-defined group of history entries."""

    id: int
    name: str


_ITEM_COLUMNS = (
    "id, kind, text, mime, size, pinned, group_id, note, source_app,"
    " created_at, last_used_at, use_count"
)
_ORDER = "ORDER BY pinned DESC, last_used_at DESC, id DESC"


def _fts_tokenizer() -> str:
    """Return the FTS5 tokenizer, accent-insensitive when SQLite supports it (3.45+)."""
    if sqlite3.sqlite_version_info >= (3, 45, 0):
        return "trigram remove_diacritics 1"
    return "trigram"


def _schema_v1() -> str:
    return f"""
CREATE TABLE groups (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    created_at  INTEGER NOT NULL
);

CREATE TABLE items (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL,
    text          TEXT NOT NULL DEFAULT '',
    data          BLOB,
    mime          TEXT NOT NULL DEFAULT '',
    hash          TEXT NOT NULL UNIQUE,
    size          INTEGER NOT NULL,
    pinned        INTEGER NOT NULL DEFAULT 0,
    group_id      INTEGER REFERENCES groups(id) ON DELETE SET NULL,
    note          TEXT NOT NULL DEFAULT '',
    source_app    TEXT NOT NULL DEFAULT '',
    created_at    INTEGER NOT NULL,
    last_used_at  INTEGER NOT NULL,
    use_count     INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX items_order ON items (pinned DESC, last_used_at DESC, id DESC);
CREATE INDEX items_group ON items (group_id);

CREATE VIRTUAL TABLE items_fts USING fts5 (
    text, note,
    content='items', content_rowid='id',
    tokenize='{_fts_tokenizer()}'
);

CREATE TRIGGER items_ai AFTER INSERT ON items BEGIN
    INSERT INTO items_fts (rowid, text, note) VALUES (new.id, new.text, new.note);
END;

CREATE TRIGGER items_ad AFTER DELETE ON items BEGIN
    INSERT INTO items_fts (items_fts, rowid, text, note)
    VALUES ('delete', old.id, old.text, old.note);
END;

CREATE TRIGGER items_au AFTER UPDATE OF text, note ON items BEGIN
    INSERT INTO items_fts (items_fts, rowid, text, note)
    VALUES ('delete', old.id, old.text, old.note);
    INSERT INTO items_fts (rowid, text, note) VALUES (new.id, new.text, new.note);
END;
"""


_SCHEMA_V2 = """
ALTER TABLE items ADD COLUMN thumbnail BLOB;
"""


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


class Storage:
    """Clipboard history database.

    Items are ordered pinned first, then by most recent use. Adding content that
    already exists moves the existing item to the top instead of duplicating it.
    The database file is created with mode 0600 because the history may contain
    sensitive data.
    """

    def __init__(
        self,
        path: Path | str,
        *,
        max_item_bytes: int = 20 * 1024 * 1024,
        clock: Callable[[], int] = _now_ms,
    ) -> None:
        self.max_item_bytes = max_item_bytes
        self._clock = clock
        in_memory = str(path) == ":memory:"
        if not in_memory:
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            path.touch(mode=0o600, exist_ok=True)
            os.chmod(path, 0o600)

        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        if not in_memory:
            self._db.execute("PRAGMA journal_mode = WAL")
            self._db.execute("PRAGMA synchronous = NORMAL")
        self._migrate()
        row = self._db.execute("SELECT MAX(last_used_at) FROM items").fetchone()
        self._last_ts = row[0] or 0

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Storage:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _migrate(self) -> None:
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(
                f"History database schema v{version} is newer than this version "
                f"of Encore supports (v{SCHEMA_VERSION})."
            )
        steps = ((1, _schema_v1()), (2, _SCHEMA_V2))
        for target, script in steps:
            if version < target:
                with self._db:
                    self._db.executescript(script)
                    self._db.execute(f"PRAGMA user_version = {target}")

    def _tick(self) -> int:
        """Return a timestamp strictly greater than any previously issued one,
        so ordering stays stable even for several operations in one millisecond."""
        self._last_ts = max(self._clock(), self._last_ts + 1)
        return self._last_ts

    def add(
        self,
        kind: Kind | str,
        text: str = "",
        data: bytes | None = None,
        mime: str = "",
        source_app: str = "",
    ) -> int:
        """Store clipboard content and return its item id.

        If identical content already exists, that item is moved to the top and
        its id is returned. Its source application is updated unless
        ``source_app`` is empty.
        """
        kind = Kind(kind)
        data = data or None
        if not text and data is None:
            raise ValueError("empty clipboard content")
        size = len(text.encode("utf-8")) + (len(data) if data else 0)
        if size > self.max_item_bytes:
            raise ValueError(f"content too large ({size} bytes)")

        digest = hashlib.sha256()
        for part in (kind.encode(), text.encode("utf-8"), data or b""):
            digest.update(len(part).to_bytes(8, "little"))
            digest.update(part)
        content_hash = digest.hexdigest()

        now = self._tick()
        with self._db:
            row = self._db.execute(
                "SELECT id FROM items WHERE hash = ?", (content_hash,)
            ).fetchone()
            if row is not None:
                self._db.execute(
                    "UPDATE items SET last_used_at = ?, use_count = use_count + 1,"
                    " source_app = COALESCE(NULLIF(?, ''), source_app) WHERE id = ?",
                    (now, source_app, row["id"]),
                )
                return row["id"]
            cursor = self._db.execute(
                "INSERT INTO items (kind, text, data, mime, hash, size, source_app,"
                " created_at, last_used_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (str(kind), text, data, mime, content_hash, size, source_app, now, now),
            )
            return cursor.lastrowid

    def get(self, item_id: int) -> Item | None:
        row = self._db.execute(
            f"SELECT {_ITEM_COLUMNS} FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        return self._to_item(row) if row else None

    def get_content(self, item_id: int) -> Content | None:
        row = self._db.execute(
            "SELECT text, data, mime FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        if row is None:
            return None
        return Content(row["text"], bytes(row["data"] or b""), row["mime"])

    def get_thumbnail(self, item_id: int) -> bytes | None:
        """Return the stored thumbnail of an item.

        The result is None when no thumbnail has been stored yet and empty when
        one could not be generated.
        """
        row = self._db.execute(
            "SELECT thumbnail FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        if row is None or row["thumbnail"] is None:
            return None
        return bytes(row["thumbnail"])

    def set_thumbnail(self, item_id: int, thumbnail: bytes) -> bool:
        """Store the thumbnail of an item; an empty value records a failed attempt."""
        return self._update(
            "UPDATE items SET thumbnail = ? WHERE id = ?", (thumbnail, item_id)
        )

    def list(
        self, *, group_id: int | None = None, offset: int = 0, limit: int = 100
    ) -> list[Item]:
        """List items in display order, optionally restricted to one group."""
        where, params = self._group_filter(group_id)
        sql = f"SELECT {_ITEM_COLUMNS} FROM items {where} {_ORDER} LIMIT ? OFFSET ?"
        rows = self._db.execute(sql, (*params, limit, offset)).fetchall()
        return [self._to_item(r) for r in rows]

    def search(
        self, query: str, *, group_id: int | None = None, limit: int = 100
    ) -> list[Item]:
        """Find items whose text or note contains every word of ``query``.

        Matching is substring-based and case-insensitive. Words of three or more
        characters use the trigram full-text index and are also accent-insensitive;
        shorter words fall back to LIKE, which the trigram index cannot serve.
        """
        terms = query.split()
        if not terms:
            return self.list(group_id=group_id, limit=limit)

        conditions: list[str] = []
        params: list[object] = []
        long_terms = [t for t in terms if len(t) >= _MIN_FTS_TERM]
        if long_terms:
            match = " AND ".join('"' + t.replace('"', '""') + '"' for t in long_terms)
            conditions.append(
                "id IN (SELECT rowid FROM items_fts WHERE items_fts MATCH ?)"
            )
            params.append(match)
        for term in terms:
            if len(term) < _MIN_FTS_TERM:
                pattern = f"%{_escape_like(term)}%"
                conditions.append(
                    "(text LIKE ? ESCAPE '\\' OR note LIKE ? ESCAPE '\\')"
                )
                params += [pattern, pattern]

        group_where, group_params = self._group_filter(group_id)
        if group_where:
            conditions.append(group_where.removeprefix("WHERE "))
            params += group_params

        sql = (
            f"SELECT {_ITEM_COLUMNS} FROM items WHERE {' AND '.join(conditions)}"
            f" {_ORDER} LIMIT ?"
        )
        rows = self._db.execute(sql, (*params, limit)).fetchall()
        return [self._to_item(r) for r in rows]

    def count(self) -> int:
        return self._db.execute("SELECT COUNT(*) FROM items").fetchone()[0]

    def touch(self, item_id: int) -> bool:
        """Mark an item as just used (pasted), moving it to the top."""
        return self._update(
            "UPDATE items SET last_used_at = ?, use_count = use_count + 1 WHERE id = ?",
            (self._tick(), item_id),
        )

    def set_pinned(self, item_id: int, pinned: bool) -> bool:
        return self._update(
            "UPDATE items SET pinned = ? WHERE id = ?", (int(pinned), item_id)
        )

    def set_note(self, item_id: int, note: str) -> bool:
        return self._update("UPDATE items SET note = ? WHERE id = ?", (note, item_id))

    def set_group(self, item_id: int, group_id: int | None) -> bool:
        if group_id is not None and self._group_name(group_id) is None:
            raise ValueError(f"no group with id {group_id}")
        return self._update(
            "UPDATE items SET group_id = ? WHERE id = ?", (group_id, item_id)
        )

    def delete(self, item_id: int) -> bool:
        return self._update("DELETE FROM items WHERE id = ?", (item_id,))

    def clear(self, *, keep_pinned: bool = True) -> int:
        """Delete all items (by default sparing pinned ones); return the count."""
        sql = "DELETE FROM items"
        if keep_pinned:
            sql += " WHERE pinned = 0"
        with self._db:
            return self._db.execute(sql).rowcount

    def prune(self, *, max_items: int = 0, max_age_days: int = 0) -> int:
        """Apply history limits to unpinned items; return how many were deleted.

        A limit of 0 disables it.
        """
        deleted = 0
        with self._db:
            if max_age_days > 0:
                cutoff = self._clock() - max_age_days * 86_400_000
                deleted += self._db.execute(
                    "DELETE FROM items WHERE pinned = 0 AND last_used_at < ?",
                    (cutoff,),
                ).rowcount
            if max_items > 0:
                deleted += self._db.execute(
                    "DELETE FROM items WHERE pinned = 0 AND id NOT IN ("
                    " SELECT id FROM items WHERE pinned = 0"
                    " ORDER BY last_used_at DESC, id DESC LIMIT ?)",
                    (max_items,),
                ).rowcount
        return deleted

    def create_group(self, name: str) -> int:
        name = name.strip()
        if not name:
            raise ValueError("group name cannot be empty")
        try:
            with self._db:
                return self._db.execute(
                    "INSERT INTO groups (name, created_at) VALUES (?, ?)",
                    (name, self._clock()),
                ).lastrowid
        except sqlite3.IntegrityError:
            raise ValueError(f"a group named {name!r} already exists") from None

    def rename_group(self, group_id: int, name: str) -> bool:
        name = name.strip()
        if not name:
            raise ValueError("group name cannot be empty")
        try:
            return self._update(
                "UPDATE groups SET name = ? WHERE id = ?", (name, group_id)
            )
        except sqlite3.IntegrityError:
            raise ValueError(f"a group named {name!r} already exists") from None

    def delete_group(self, group_id: int) -> bool:
        """Delete a group; its items stay in the history, ungrouped."""
        return self._update("DELETE FROM groups WHERE id = ?", (group_id,))

    def list_groups(self) -> list[Group]:
        rows = self._db.execute(
            "SELECT id, name FROM groups ORDER BY name COLLATE NOCASE"
        ).fetchall()
        return [Group(r["id"], r["name"]) for r in rows]

    def _update(self, sql: str, params: tuple) -> bool:
        with self._db:
            return self._db.execute(sql, params).rowcount > 0

    def _group_name(self, group_id: int) -> str | None:
        row = self._db.execute(
            "SELECT name FROM groups WHERE id = ?", (group_id,)
        ).fetchone()
        return row["name"] if row else None

    @staticmethod
    def _group_filter(group_id: int | None) -> tuple[str, tuple]:
        if group_id is None:
            return "", ()
        return "WHERE group_id = ?", (group_id,)

    @staticmethod
    def _to_item(row: sqlite3.Row) -> Item:
        return Item(
            id=row["id"],
            kind=Kind(row["kind"]),
            text=row["text"],
            mime=row["mime"],
            size=row["size"],
            pinned=bool(row["pinned"]),
            group_id=row["group_id"],
            note=row["note"],
            source_app=row["source_app"],
            created_at=row["created_at"],
            last_used_at=row["last_used_at"],
            use_count=row["use_count"],
        )
