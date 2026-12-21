"""SQLite index: sync state plus FTS5 full-text search.

Everything here can be rebuilt from the Markdown files and Claude Code's
transcripts, so the index is a cache, not the source of truth.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

Source = Literal["app", "code", "chatgpt", "council"]

SCHEMA_VERSION = 3

DOCUMENTS_TABLE = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL CHECK (source IN ('app', 'code', 'chatgpt', 'council')),
    ext_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    project TEXT NOT NULL DEFAULT '',
    created TEXT NOT NULL DEFAULT '',
    updated TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    UNIQUE (source, ext_id)
)
"""
DOCUMENTS_INDEX = "CREATE INDEX IF NOT EXISTS documents_updated ON documents (updated)"

SCHEMA = (
    DOCUMENTS_TABLE
    + ";\n"
    + DOCUMENTS_INDEX
    + """;
CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5 (
    title, body, tokenize = 'porter unicode61 remove_diacritics 2'
);
CREATE TABLE IF NOT EXISTS projects (
    uuid TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT NOT NULL,
    path TEXT NOT NULL,
    fingerprint TEXT NOT NULL
);
"""
)

# Match highlighting in snippets: control characters cannot clash with chat text
# or with terminal markup.
MARK_ON, MARK_OFF = "\x02", "\x03"

TOKEN = re.compile(r"[\w'-]+", re.UNICODE)


class LookupFailed(Exception):
    """A lookup in the index failed in a way the user should hear about."""


@dataclass(frozen=True)
class Document:
    source: Source
    ext_id: str
    title: str
    project: str
    created: str
    updated: str
    path: str
    fingerprint: str


@dataclass(frozen=True)
class Hit:
    document: Document
    snippet: str


@dataclass(frozen=True)
class ProjectRow:
    uuid: str
    name: str
    slug: str
    path: str
    fingerprint: str


def safe_match(query: str) -> str:
    """Turn free text into an FTS5 query: every word must appear, no operators.

    Typing `C++ vs rust?` or `"unbalanced` would otherwise be an FTS5 syntax
    error. Each word is quoted, so it is matched literally.
    """
    words = TOKEN.findall(query)
    return " ".join('"' + word.replace('"', '""') + '"' for word in words)


class Index:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        try:
            self._migrate()
        except sqlite3.DatabaseError as exc:
            self.db.close()
            raise LookupFailed(
                f"The search index {path} is damaged ({exc}). It is only a cache: delete it, "
                "then run `senate import` and `senate index` again to rebuild it."
            ) from exc
        except BaseException:
            self.db.close()
            raise

    def _migrate(self) -> None:
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise LookupFailed(
                f"{self.path} was written by a newer senate. Upgrade, or delete it to rebuild."
            )
        if version in (1, 2):
            self._widen_sources()
        self.db.executescript(SCHEMA)
        self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        self.db.commit()

    def _widen_sources(self) -> None:
        """Older versions allowed fewer sources (v2 added `chatgpt`, v3 `council`).

        SQLite cannot change a CHECK constraint in place, so the table is copied.
        Row IDs are kept, so the full-text index (keyed by rowid) stays valid.
        """
        # Python's sqlite3 does not open a transaction before DDL, so open one
        # explicitly: a crash mid-copy then leaves the old table untouched.
        self.db.execute("BEGIN")
        with self.db:
            self.db.execute("ALTER TABLE documents RENAME TO documents_v1")
            self.db.execute("DROP INDEX IF EXISTS documents_updated")
            self.db.execute(DOCUMENTS_TABLE)
            self.db.execute(DOCUMENTS_INDEX)
            self.db.execute(
                "INSERT INTO documents (id, source, ext_id, title, project, created, updated,"
                " path, fingerprint) SELECT id, source, ext_id, title, project, created, updated,"
                " path, fingerprint FROM documents_v1"
            )
            self.db.execute("DROP TABLE documents_v1")

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        with self.db:
            yield

    # Documents -----------------------------------------------------------

    def get(self, source: Source, ext_id: str) -> Document | None:
        row = self.db.execute(
            "SELECT * FROM documents WHERE source = ? AND ext_id = ?", (source, ext_id)
        ).fetchone()
        return _document(row) if row else None

    def upsert(self, document: Document, body: str) -> None:
        existing = self.db.execute(
            "SELECT id FROM documents WHERE source = ? AND ext_id = ?",
            (document.source, document.ext_id),
        ).fetchone()
        values = (
            document.title,
            document.project,
            document.created,
            document.updated,
            document.path,
            document.fingerprint,
        )
        if existing:
            rowid = existing["id"]
            self.db.execute(
                "UPDATE documents SET title = ?, project = ?, created = ?, updated = ?,"
                " path = ?, fingerprint = ? WHERE id = ?",
                (*values, rowid),
            )
            self.db.execute("DELETE FROM documents_fts WHERE rowid = ?", (rowid,))
        else:
            cursor = self.db.execute(
                "INSERT INTO documents (title, project, created, updated, path, fingerprint,"
                " source, ext_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, document.source, document.ext_id),
            )
            rowid = cursor.lastrowid
        self.db.execute(
            "INSERT INTO documents_fts (rowid, title, body) VALUES (?, ?, ?)",
            (rowid, document.title, body),
        )

    def remove(self, source: Source, ext_id: str) -> None:
        row = self.db.execute(
            "SELECT id FROM documents WHERE source = ? AND ext_id = ?", (source, ext_id)
        ).fetchone()
        if row:
            self.db.execute("DELETE FROM documents_fts WHERE rowid = ?", (row["id"],))
            self.db.execute("DELETE FROM documents WHERE id = ?", (row["id"],))

    def ids(self, source: Source) -> set[str]:
        rows = self.db.execute("SELECT ext_id FROM documents WHERE source = ?", (source,))
        return {row["ext_id"] for row in rows}

    def counts(self) -> dict[str, int]:
        rows = self.db.execute("SELECT source, COUNT(*) AS n FROM documents GROUP BY source")
        return {row["source"]: row["n"] for row in rows}

    def find(self, prefix: str) -> Document:
        """Resolve a full or partial ID (at least 4 characters) to one document."""
        prefix = prefix.strip().lower()
        if len(prefix) < 4:
            raise LookupFailed("Give at least 4 characters of the ID.")
        rows = self.db.execute(
            "SELECT * FROM documents WHERE lower(ext_id) LIKE ? ESCAPE '\\' LIMIT 6",
            (_like_prefix(prefix),),
        ).fetchall()
        if not rows:
            raise LookupFailed(f"Nothing matches ID {prefix!r}. Try `senate search`.")
        if len(rows) > 1:
            options = ", ".join(f"{row['ext_id'][:12]} ({row['title'][:30]})" for row in rows)
            raise LookupFailed(f"ID {prefix!r} is ambiguous: {options}")
        return _document(rows[0])

    def search(
        self,
        query: str,
        *,
        source: Source | None = None,
        project: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int = 20,
    ) -> list[Hit]:
        match = safe_match(query)
        if not match:
            raise LookupFailed("The search needs at least one word.")
        clauses = ["documents_fts MATCH ?"]
        params: list[object] = [match]
        if source:
            clauses.append("d.source = ?")
            params.append(source)
        if project:
            clauses.append("lower(d.project) LIKE ? ESCAPE '\\'")
            params.append("%" + _escape_like(project.lower()) + "%")
        if since:
            clauses.append("d.updated >= ?")
            params.append(since.isoformat())
        if until:
            clauses.append("d.updated < ?")
            params.append(until.isoformat())
        params.append(limit)
        # Only fixed clause strings are joined; every value is a bound parameter.
        where = " AND ".join(clauses)
        sql = (
            "SELECT d.*, snippet(documents_fts, 1, char(2), char(3), ' … ', 16) AS snippet"  # noqa: S608
            " FROM documents_fts JOIN documents d ON d.id = documents_fts.rowid"
            " WHERE " + where + " ORDER BY bm25(documents_fts, 5.0, 1.0), d.updated DESC LIMIT ?"
        )
        rows = self.db.execute(sql, params).fetchall()
        return [Hit(_document(row), " ".join(row["snippet"].split())) for row in rows]

    # Projects ------------------------------------------------------------

    def get_project(self, uuid: str) -> ProjectRow | None:
        row = self.db.execute("SELECT * FROM projects WHERE uuid = ?", (uuid,)).fetchone()
        return ProjectRow(**dict(row)) if row else None

    def upsert_project(self, project: ProjectRow) -> None:
        self.db.execute(
            "INSERT INTO projects (uuid, name, slug, path, fingerprint) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (uuid) DO UPDATE SET name = excluded.name, slug = excluded.slug,"
            " path = excluded.path, fingerprint = excluded.fingerprint",
            (project.uuid, project.name, project.slug, project.path, project.fingerprint),
        )

    def projects(self) -> list[ProjectRow]:
        rows = self.db.execute("SELECT * FROM projects ORDER BY lower(name)")
        return [ProjectRow(**dict(row)) for row in rows]

    def project_name(self, uuid: str | None) -> str | None:
        if not uuid:
            return None
        project = self.get_project(uuid)
        return project.name if project else None


def _document(row: sqlite3.Row) -> Document:
    return Document(
        source=row["source"],
        ext_id=row["ext_id"],
        title=row["title"],
        project=row["project"],
        created=row["created"],
        updated=row["updated"],
        path=row["path"],
        fingerprint=row["fingerprint"],
    )


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like_prefix(prefix: str) -> str:
    return _escape_like(prefix) + "%"
