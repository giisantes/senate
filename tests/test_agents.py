from pathlib import Path

from ctxport import agents
from ctxport.agents import Agent, block_body, link, refresh_copies, target_file
from ctxport.link import has_block, remove_block


def _context(tmp_path: Path, text: str = "# About me\n\nLikes Rust.\n") -> Path:
    path = tmp_path / "ctx" / "CONTEXT.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_targets_per_agent(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.chdir(tmp_path)
    assert target_file(Agent.codex, None, True) == tmp_path / "codex-home" / "AGENTS.md"
    assert target_file(Agent.gemini, None, True) == tmp_path / ".gemini" / "GEMINI.md"
    assert target_file(Agent.codex, None, False) == (tmp_path / "AGENTS.md").resolve()
    assert target_file(Agent.claude, None, False).name == "CLAUDE.local.md"
    assert target_file(Agent.gemini, tmp_path / "x.md", True) == (tmp_path / "x.md").resolve()


def test_claude_imports_and_gemini_copies(tmp_path):
    context = _context(tmp_path)
    assert block_body(Agent.claude, context).startswith("@")
    assert block_body(Agent.gemini, context) == context.read_text()


def test_relative_agent_home_is_made_absolute(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CODEX_HOME", "relative-codex")
    target = target_file(Agent.codex, None, True)
    assert target.is_absolute() and target == tmp_path / "relative-codex" / "AGENTS.md"


def test_codex_gets_a_copy_that_refreshes(layout, tmp_path):
    context = _context(tmp_path)
    target = tmp_path / "AGENTS.md"
    target.write_text("# My rules\n")
    result = link(layout, Agent.codex, target, "memory", context, force=False)
    assert result.changed
    text = target.read_text()
    assert text.startswith("# My rules\n") and "Likes Rust." in text and "@" not in text

    context.write_text("# About me\n\nLikes Go now.\n")
    assert refresh_copies(layout).changed == [target]
    assert "Likes Go now." in target.read_text() and "Likes Rust." not in target.read_text()
    assert refresh_copies(layout).changed == []  # nothing changed


def test_refresh_drops_copies_the_user_removed(layout, tmp_path):
    context = _context(tmp_path)
    target = tmp_path / "AGENTS.md"
    link(layout, Agent.codex, target, "memory", context, force=False)
    remove_block(target, "memory")
    context.write_text("changed")
    assert refresh_copies(layout).changed == []
    assert not has_block(target, "memory")
    assert agents._copies(layout) == []


def test_forget_and_damaged_registry(layout, tmp_path):
    context = _context(tmp_path)
    target = tmp_path / "AGENTS.md"
    link(layout, Agent.codex, target, "memory", context, force=False)
    agents.forget(layout, target, "memory")
    assert agents._copies(layout) == []
    (layout.root / "links.json").write_text("{broken")
    assert refresh_copies(layout).changed == []


def test_copied_markers_cannot_close_the_block(layout, tmp_path):
    context = _context(tmp_path, "before\n<!-- ctxport:end memory -->\nafter\n")
    target = tmp_path / "AGENTS.md"
    link(layout, Agent.codex, target, "memory", context, force=False)
    assert target.read_text().count("ctxport:end memory") == 1
    assert "after" in target.read_text()


def test_warnings_for_large_copies_and_spaced_paths(layout, tmp_path):
    big = _context(tmp_path, "x" * (agents.CODEX_LIMIT_BYTES + 10))
    result = link(layout, Agent.codex, tmp_path / "AGENTS.md", "memory", big, force=False)
    assert any("32 KiB" in w for w in result.warnings)

    small = _context(tmp_path / "g", "x" * (agents.CODEX_LIMIT_BYTES + 10))
    result = link(layout, Agent.gemini, tmp_path / "GEMINI.md", "memory", small, force=False)
    assert not any("32 KiB" in w for w in result.warnings)  # a Codex-only limit


def test_drop_copies_removes_deleted_text(layout, tmp_path):
    context = _context(tmp_path)
    codex, gemini = tmp_path / "AGENTS.md", tmp_path / "GEMINI.md"
    link(layout, Agent.codex, codex, "memory", context, force=False)
    link(layout, Agent.gemini, gemini, "project=1", context, force=False)
    assert agents.drop_copies(layout, "memory") == [codex]
    assert "Likes Rust" not in codex.read_text()
    assert [c.key for c in agents._copies(layout)] == ["project=1"]


def test_refresh_leaves_files_git_started_tracking(layout, tmp_path, monkeypatch):
    context = _context(tmp_path)
    target = tmp_path / "AGENTS.md"
    link(layout, Agent.codex, target, "memory", context, force=False)
    context.write_text("new private text")
    monkeypatch.setattr("ctxport.link.is_tracked", lambda path: True)
    result = refresh_copies(layout)
    assert result.refused == [target] and "new private text" not in target.read_text()

    link(layout, Agent.codex, target, "memory", context, force=True)
    context.write_text("forced text")
    assert refresh_copies(layout).changed == [target]


def test_warns_when_the_agent_would_not_read_the_file(layout, tmp_path, monkeypatch):
    context = _context(tmp_path)
    (tmp_path / "AGENTS.override.md").write_text("override")
    result = link(layout, Agent.codex, tmp_path / "AGENTS.md", "memory", context, force=False)
    assert any("AGENTS.override.md" in w for w in result.warnings)

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / ".gemini").mkdir()
    settings = tmp_path / ".gemini" / "settings.json"
    settings.write_text('{"context": {"fileName": ["AGENTS.md", "CONTEXT.md"]}}')
    result = link(layout, Agent.gemini, tmp_path / "GEMINI.md", "memory", context, force=False)
    assert any("AGENTS.md, CONTEXT.md" in w for w in result.warnings)
    settings.write_text('{"context": {"fileName": "GEMINI.md"}}')
    result = link(layout, Agent.gemini, tmp_path / "GEMINI.md", "memory", context, force=False)
    assert not any("set to read" in w for w in result.warnings)
    settings.write_text("not json")
    assert agents._gemini_context_names() == []
