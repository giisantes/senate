from datetime import UTC, datetime
from pathlib import Path

import pytest

from senate.claude_code import index_sessions, parse_session
from senate.export import read_export
from senate.index import MARK_ON, Index, LookupFailed, safe_match
from senate.store import import_export
from tests.conftest import CHAT_A, CHAT_B, conversation, message


def test_safe_match_quotes_words_and_drops_operators():
    assert safe_match('C++ vs "rust" OR NEAR(') == '"C" "vs" "rust" "OR" "NEAR"'
    assert safe_match("!!!") == ""


@pytest.fixture
def filled(layout, index, make_export, claude_dir):
    chats = [
        conversation(),
        conversation(
            uuid=CHAT_B,
            name="Cover letter for a design job",
            updated="2026-06-01T00:00:00Z",
            messages=[
                message("x", "human", "Draft a cover letter about ranking", "2026-06-01T00:00:00Z")
            ],
        ),
    ]
    import_export(layout, index, read_export(make_export(chats)))
    index_sessions(layout, index, claude_dir)
    return index


def test_search_across_sources_with_highlight(filled: Index):
    hits = filled.search("ranking")
    assert {h.document.ext_id for h in hits} == {CHAT_A, CHAT_B}
    assert all(MARK_ON in h.snippet for h in hits)
    assert not any("## You" in h.snippet for h in hits)
    assert filled.search("keyring")[0].document.source == "code"


def test_search_filters(filled: Index):
    assert [
        h.document.ext_id
        for h in filled.search("ranking", source="app", since=datetime(2026, 12, 1, tzinfo=UTC))
    ] == [CHAT_A]
    assert [
        h.document.ext_id for h in filled.search("ranking", until=datetime(2026, 7, 1, tzinfo=UTC))
    ] == [CHAT_B]
    assert filled.search("keyring", project="senate")
    assert filled.search("keyring", project="100%_") == []


def test_title_matches_rank_above_body_matches(filled: Index):
    hits = filled.search("cover letter")
    assert hits[0].document.ext_id == CHAT_B


def test_search_without_words_is_an_error(filled: Index):
    with pytest.raises(LookupFailed):
        filled.search("??")


def test_find_by_prefix(filled: Index):
    assert filled.find("1111").ext_id == CHAT_A
    assert filled.find("AAAABBBB").source == "code"
    with pytest.raises(LookupFailed, match="at least 4"):
        filled.find("11")
    with pytest.raises(LookupFailed, match="Nothing matches"):
        filled.find("ffff")


def test_find_reports_ambiguity(layout, index, make_export):
    chats = [conversation(uuid="abcd0001-x"), conversation(uuid="abcd0002-y", name="Two")]
    import_export(layout, index, read_export(make_export(chats)))
    with pytest.raises(LookupFailed, match="ambiguous"):
        index.find("abcd")


def test_session_parsing_drops_noise(claude_dir):
    path = next((claude_dir / "projects").rglob("aaaabbbb-*.jsonl"))
    session = parse_session(path)
    texts = [turn.text for turn in session.turns]
    assert texts == ["Add a keyring backend please", "Using the keyring package."]
    assert session.title == "Keyring backend for tokens"
    assert session.cwd == "/home/me/code/senate"


def test_session_title_falls_back_to_first_prompt(tmp_path):
    from tests.conftest import transcript_line

    path = tmp_path / "s.jsonl"
    path.write_text(transcript_line("user", "x" * 100 + "\nmore", "2026-01-01T00:00:00Z"))
    assert parse_session(path).title == "x" * 80 + "…"


def test_session_indexing_is_incremental_and_survives_cleanup(layout, index, claude_dir):
    first = index_sessions(layout, index, claude_dir)
    assert (first.new, first.unchanged) == (1, 0)  # the agent- transcript is skipped
    again = index_sessions(layout, index, claude_dir)
    assert (again.new, again.unchanged) == (1 - 1, 1)

    transcript = next((claude_dir / "projects").rglob("aaaabbbb-*.jsonl"))
    transcript.unlink()  # Claude Code's 30-day cleanup
    index_sessions(layout, index, claude_dir)
    copy = index.find("aaaabbbb")
    assert "keyring" in Path(copy.path).read_text(encoding="utf-8")
    assert index.search("keyring")


def test_missing_claude_dir_is_fine(layout, index, tmp_path):
    report = index_sessions(layout, index, tmp_path / "nope")
    assert report.new == 0


def test_newer_schema_is_refused(layout):
    import sqlite3

    db = sqlite3.connect(layout.root / "future.sqlite")
    db.execute("PRAGMA user_version = 99")
    db.commit()
    db.close()
    with pytest.raises(LookupFailed, match="newer senate"):
        Index(layout.root / "future.sqlite")


def test_v1_index_is_migrated_in_place(tmp_path):
    import sqlite3

    from senate.index import SCHEMA_VERSION, Document, Index

    path = tmp_path / "old.sqlite"
    db = sqlite3.connect(path)
    db.executescript(
        """
        CREATE TABLE documents (
            id INTEGER PRIMARY KEY,
            source TEXT NOT NULL CHECK (source IN ('app', 'code')),
            ext_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
            project TEXT NOT NULL DEFAULT '', created TEXT NOT NULL DEFAULT '',
            updated TEXT NOT NULL DEFAULT '', path TEXT NOT NULL, fingerprint TEXT NOT NULL,
            UNIQUE (source, ext_id));
        CREATE INDEX documents_updated ON documents (updated);
        CREATE VIRTUAL TABLE documents_fts USING fts5 (
            title, body, tokenize = 'porter unicode61 remove_diacritics 2');
        INSERT INTO documents VALUES (7, 'app', 'old-chat', 'Old', '', '', '2026-01-01', 'p', 'f');
        INSERT INTO documents_fts (rowid, title, body) VALUES (7, 'Old', 'zebra crossing');
        PRAGMA user_version = 1;
        """
    )
    db.commit()
    db.close()

    index = Index(path)
    try:
        assert index.db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert [hit.document.ext_id for hit in index.search("zebra")] == ["old-chat"]
        index.upsert(Document("chatgpt", "new", "New", "", "", "2026-02-01", "p2", "f2"), "giraffe")
        assert index.counts() == {"app": 1, "chatgpt": 1}
    finally:
        index.close()


def test_a_damaged_index_gives_a_rebuild_hint(tmp_path):
    import pytest

    from senate.index import Index, LookupFailed

    path = tmp_path / "index.sqlite"
    path.write_bytes(b"this is not a database" * 100)
    with pytest.raises(LookupFailed, match="delete it"):
        Index(path)


def test_v2_index_gains_the_council_source(tmp_path):
    import sqlite3

    from senate.index import SCHEMA_VERSION, Document, Index

    path = tmp_path / "v2.sqlite"
    db = sqlite3.connect(path)
    db.executescript(
        """
        CREATE TABLE documents (
            id INTEGER PRIMARY KEY,
            source TEXT NOT NULL CHECK (source IN ('app', 'code', 'chatgpt')),
            ext_id TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
            project TEXT NOT NULL DEFAULT '', created TEXT NOT NULL DEFAULT '',
            updated TEXT NOT NULL DEFAULT '', path TEXT NOT NULL, fingerprint TEXT NOT NULL,
            UNIQUE (source, ext_id));
        CREATE INDEX documents_updated ON documents (updated);
        CREATE VIRTUAL TABLE documents_fts USING fts5 (
            title, body, tokenize = 'porter unicode61 remove_diacritics 2');
        INSERT INTO documents VALUES (3, 'chatgpt', 'gpt', 'Old', '', '', '2026-01-01', 'p', 'f');
        INSERT INTO documents_fts (rowid, title, body) VALUES (3, 'Old', 'zebra crossing');
        PRAGMA user_version = 2;
        """
    )
    db.commit()
    db.close()

    index = Index(path)
    try:
        assert index.db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 3
        assert [hit.document.ext_id for hit in index.search("zebra")] == ["gpt"]
        index.upsert(Document("council", "d1", "Debate", "", "", "2026-02-01", "p2", "f2"), "owl")
        assert index.counts() == {"chatgpt": 1, "council": 1}
    finally:
        index.close()
