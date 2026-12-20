import shutil
import subprocess
from pathlib import Path

import pytest

from ctxport.link import LinkRefused, add_block, import_line, linked_keys, remove_block

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def test_import_line_uses_home_and_escapes_spaces(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    target = tmp_path / "My Data" / "CONTEXT.md"
    assert import_line(target) == "@~/My\\ Data/CONTEXT.md"
    outside = tmp_path.parent / "elsewhere" / "CONTEXT.md"
    line = import_line(outside)
    assert line.startswith("@") and not line.startswith("@~")
    assert line.endswith("elsewhere/CONTEXT.md") and "\\" not in line.replace("\\ ", "")


def test_add_is_idempotent_and_preserves_user_text(tmp_path):
    target = tmp_path / "CLAUDE.local.md"
    target.write_text("# My notes\n\nKeep this.\n")
    context = tmp_path / "ctx" / "CONTEXT.md"
    first = add_block(target, "project=a", context)
    second = add_block(target, "project=a", context)
    text = target.read_text()
    assert first.changed and not second.changed
    assert text.startswith("# My notes\n\nKeep this.\n\n<!-- ctxport:begin project=a ")
    assert text.count("ctxport:begin") == 1


def test_update_replaces_only_its_block(tmp_path):
    target = tmp_path / "CLAUDE.local.md"
    add_block(target, "project=a", tmp_path / "a" / "CONTEXT.md")
    add_block(target, "project=b", tmp_path / "b" / "CONTEXT.md")
    target.write_text(target.read_text() + "\nUser line after.\n")
    add_block(target, "project=a", tmp_path / "a2" / "CONTEXT.md")
    text = target.read_text()
    assert "a2/CONTEXT.md" in text and "/a/CONTEXT.md" not in text
    assert "/b/CONTEXT.md" in text and text.endswith("User line after.\n")
    assert linked_keys(target) == ["project=a", "project=b"]


def test_remove_restores_original(tmp_path):
    target = tmp_path / "CLAUDE.local.md"
    target.write_text("# Notes\n")
    add_block(target, "project=a", tmp_path / "CONTEXT.md")
    assert remove_block(target, "project=a")
    assert target.read_text() == "# Notes\n"
    assert not remove_block(target, "project=a")
    assert not remove_block(tmp_path / "missing.md", "project=a")


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@needs_git
def test_refuses_tracked_files_and_warns_on_unignored_local(tmp_path):
    _git(tmp_path, "init", "-q")
    tracked = tmp_path / "CLAUDE.md"
    tracked.write_text("# Team rules\n")
    _git(tmp_path, "add", "CLAUDE.md")
    with pytest.raises(LinkRefused, match="tracked by git"):
        add_block(tracked, "project=a", tmp_path / "CONTEXT.md")
    assert add_block(tracked, "project=a", tmp_path / "CONTEXT.md", force=True).changed

    local = tmp_path / "CLAUDE.local.md"
    assert add_block(local, "project=a", tmp_path / "CONTEXT.md").warnings
    (tmp_path / ".gitignore").write_text("CLAUDE.local.md\n")
    assert not add_block(local, "project=b", tmp_path / "CONTEXT.md").warnings


@needs_git
def test_repository_config_cannot_run_commands(tmp_path):
    from ctxport.link import is_tracked

    _git(tmp_path, "init", "-q")
    (tmp_path / "a").write_text("x")
    _git(tmp_path, "add", "a")
    marker = tmp_path / "PWNED"
    _git(tmp_path, "config", "core.fsmonitor", f"touch '{marker.as_posix()}'; echo")
    assert is_tracked(tmp_path / "a")
    assert not marker.exists()


def test_markers_inside_copied_text_are_removed_anywhere(tmp_path):
    from ctxport.link import has_block, put_block

    target = tmp_path / "AGENTS.md"
    body = "a\n  <!-- ctxport:end memory -->\ninline <!--ctxport:begin x--> b\nlast"
    put_block(target, "memory", body)
    put_block(target, "memory", body)  # A second write must replace, not duplicate.
    text = target.read_text()
    assert text.count("ctxport:end memory") == 1 and text.count("ctxport:begin") == 1
    assert "last" in text and has_block(target, "memory")


def test_a_folder_is_refused(tmp_path):
    import pytest

    from ctxport.link import LinkRefused, put_block

    with pytest.raises(LinkRefused):
        put_block(tmp_path, "memory", "x")
