from pathlib import Path

import pytest

from ctxport.export import read_export
from ctxport.store import import_export, neutralize_imports, safe_filename, slugify
from tests.conftest import CHAT_A, CHAT_B, PROJECT, conversation, project


def run(layout, index, path, prune=False):
    return import_export(layout, index, read_export(path), prune=prune)


def test_first_import_writes_markdown_and_index(layout, index, make_export):
    report = run(layout, index, make_export([conversation()], [project()]))
    assert (report.chats_new, report.projects_new) == (1, 1)
    files = list(layout.chats.rglob("*.md"))
    assert [f.name for f in files] == ["2026-12-10-planning-the-sqlite-index-11111111.md"]
    assert index.get("app", CHAT_A) is not None


def test_reimport_is_incremental(layout, index, make_export):
    run(layout, index, make_export([conversation()], [project()]))
    report = run(layout, index, make_export([conversation()], [project()], name="again.zip"))
    assert (report.chats_unchanged, report.projects_unchanged) == (1, 1)
    assert report.chats_new == report.chats_updated == 0


def test_changed_and_renamed_chat_replaces_old_file(layout, index, make_export):
    run(layout, index, make_export([conversation()]))
    renamed = conversation(name="Renamed chat", updated="2026-12-11T00:00:00Z")
    report = run(layout, index, make_export([renamed], name="v2.zip"))
    assert report.chats_updated == 1
    names = [f.name for f in layout.chats.rglob("*.md")]
    assert names == ["2026-12-10-renamed-chat-11111111.md"]


def test_missing_chats_are_kept_unless_pruned(layout, index, make_export):
    run(layout, index, make_export([conversation(), conversation(uuid=CHAT_B, name="Other")]))
    report = run(layout, index, make_export([conversation()], name="v2.zip"))
    assert report.chats_missing == [CHAT_B]
    assert len(list(layout.chats.rglob("*.md"))) == 2

    report = run(layout, index, make_export([conversation()], name="v3.zip"), prune=True)
    assert report.chats_trashed == 1
    assert len(list(layout.chats.rglob("*.md"))) == 1
    assert len(list(layout.trash.rglob("*.md"))) == 1
    assert index.get("app", CHAT_B) is None


def test_project_folder_is_safe_and_context_is_neutralized(layout, index, make_export):
    run(layout, index, make_export([conversation(project_uuid=PROJECT)], [project()]))
    folder = layout.projects / "coursework-helper-33333333"
    docs = sorted(p.name for p in (folder / "docs").iterdir())
    assert docs == ["brief.md", "escape.txt"]
    assert not any(
        p.name == "escape.txt"
        for p in layout.root.parent.rglob("escape.txt")
        if "docs" not in p.parts
    )
    assert "@~/.ssh" in (folder / "instructions.md").read_text()  # original kept verbatim
    context = (folder / "CONTEXT.md").read_text()
    assert "`@~/.ssh/id_ed25519`" in context
    assert "me@example.com" in context and "`me@example.com`" not in context
    assert f"`{folder / 'docs' / 'brief.md'}`" in context
    chat = index.get("app", CHAT_A)
    assert chat is not None and chat.project == "Coursework helper"


def test_changed_project_moves_old_folder_to_trash(layout, index, make_export):
    run(layout, index, make_export([], [project()]))
    report = run(layout, index, make_export([], [project(prompt_template="New")], name="v2.zip"))
    assert report.projects_updated == 1
    folder = layout.projects / "coursework-helper-33333333"
    assert (folder / "instructions.md").read_text() == "New\n"
    assert list(layout.trash.rglob("instructions.md"))
    assert not list(layout.projects.glob(".staging-*"))


def test_duplicate_doc_names_get_suffixes(layout, index, make_export):
    docs = [{"filename": "a.md", "content": "1"}, {"filename": "A.md", "content": "2"}]
    run(layout, index, make_export([], [project(docs=docs)]))
    names = sorted(
        p.name for p in (layout.projects / "coursework-helper-33333333" / "docs").iterdir()
    )
    assert names == ["A-2.md", "a.md"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd", "passwd"),
        ("..\\..\\win.ini", "win.ini"),
        ("C:\\Users\\x\\notes.md", "notes.md"),
        (".bashrc", "bashrc"),
        ("CON.txt", "fallback.md"),
        ("", "fallback.md"),
        ("a\x00b<c>.md", "a_b_c_.md"),
    ],
)
def test_safe_filename(raw, expected):
    assert safe_filename(raw, "fallback.md") == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("read @README.md", "read `@README.md`"),
        ("@~/.ssh/key at start", "`@~/.ssh/key` at start"),
        ("mail a@b.com", "mail a@b.com"),
        ("already `@safe.md` here", "already `@safe.md` here"),
        ("```\n@inside/fence\n```\n@outside", "```\n@inside/fence\n```\n`@outside`"),
        ("twitter @ handle", "twitter @ handle"),
    ],
)
def test_neutralize_imports(text, expected):
    assert neutralize_imports(text) == expected


def test_slugify():
    assert slugify("Café: Résumé tips!!") == "cafe-resume-tips"
    assert slugify("日本語") == "untitled"


def test_archive_folder_is_private(layout):
    import os

    if os.name == "posix":
        assert (layout.root.stat().st_mode & 0o777) == 0o700


def test_atomic_write_leaves_no_temp_files(layout, index, make_export):
    run(layout, index, make_export([conversation()]))
    assert not [p for p in layout.root.rglob(".tmp-*")]
    assert isinstance(layout.root, Path)


def test_project_link_target_survives_rename(layout, index, make_export):
    from ctxport.store import stable_context

    run(layout, index, make_export([], [project()]))
    stable = stable_context(layout, PROJECT)
    assert "Coursework helper" in stable.read_text()
    run(layout, index, make_export([], [project(name="Renamed project")], name="v2.zip"))
    text = stable.read_text()
    expected = str(Path("renamed-project-33333333") / "docs" / "brief.md")  # native separators
    assert "Renamed project" in text and expected in text


def test_index_text_drops_scaffolding():
    from ctxport.store import index_text

    text = index_text(
        "<details>\n<summary>Thinking</summary>\n\nhmm\n\n</details>\n```python\nx = 1\n```"
    )
    assert "summary" not in text and "```" not in text and "hmm" in text and "x = 1" in text


def test_prune_keeps_claude_chats_that_failed_to_parse(layout, index, make_export):
    from ctxport.export import read_export
    from ctxport.store import import_export
    from tests.conftest import CHAT_A, conversation

    import_export(layout, index, read_export(make_export([conversation()])))
    broken = conversation()
    broken["chat_messages"] = "not a list"
    data = read_export(make_export([broken]))
    report = import_export(layout, index, data, prune=True)
    assert report.chats_trashed == 0 and data.skipped
    assert index.get("app", CHAT_A) is not None
