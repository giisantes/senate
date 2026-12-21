import json

import pytest
from typer.testing import CliRunner

from senate.cli import app, parse_date
from senate.export import ExportError
from tests.conftest import CHAT_A, conversation, project

runner = CliRunner()


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path, claude_dir):
    monkeypatch.setenv("SENATE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_dir))
    monkeypatch.chdir(tmp_path)


def invoke(*args: str):
    result = runner.invoke(app, list(args))
    assert result.exit_code == 0, result.output + repr(result.exception)
    return result


def test_end_to_end(make_export, tmp_path):
    export = make_export(
        [conversation(project_uuid="33333333-cccc-4ccc-8ccc-000000000003")], [project()]
    )
    out = invoke("import", str(export)).output
    assert "1 new" in out

    results = json.loads(invoke("search", "ranking", "--json").output)
    assert results[0]["id"] == CHAT_A
    assert "\x02" not in results[0]["snippet"]

    code = json.loads(invoke("search", "keyring", "--source", "code", "--json").output)
    assert code[0]["source"] == "code"

    assert "No matches" in invoke("search", "zebra").output
    assert "Planning the sqlite index" in invoke("search", "ranking").output

    raw = invoke("view", CHAT_A[:8], "--raw").output
    assert raw.startswith("---\nuuid:")

    assert "Coursework helper" in invoke("projects").output
    linked = invoke("link", "coursework").output
    assert "Linked" in linked
    assert "senate:begin project=33333333" in (tmp_path / "CLAUDE.local.md").read_text()
    assert "Already linked" in invoke("link", "coursework").output
    assert "Removed" in invoke("unlink", "coursework").output

    status = invoke("status").output
    assert "claude.ai chats:      1" in status and "Claude Code sessions: 1" in status


def test_global_link_goes_to_claude_dir(make_export, claude_dir):
    invoke("import", str(make_export([], [project()])))
    invoke("link", "Coursework helper", "--global")
    assert "senate:begin" in (claude_dir / "CLAUDE.md").read_text()


def test_errors_are_exceptions_for_main_to_report(tmp_path):
    result = runner.invoke(app, ["import", str(tmp_path / "missing.zip")])
    assert isinstance(result.exception, ExportError)


def test_main_prints_clean_error(monkeypatch, tmp_path, capsys):
    from senate import cli

    monkeypatch.setattr("sys.argv", ["senate", "import", str(tmp_path / "missing.zip")])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert exit_info.value.code == 1


def test_no_projects_file_is_reported(make_export):
    assert "no projects.json" in invoke("import", str(make_export([conversation()]))).output


def test_version():
    assert "senate 0.3.1" in invoke("--version").output


@pytest.mark.parametrize("value", ["2026-12-01", "7d", "2w", "3m", "1y"])
def test_parse_date_accepts(value):
    assert parse_date(value) is not None


def test_parse_date_end_includes_the_day():
    start, end = parse_date("2026-12-01"), parse_date("2026-12-01", end=True)
    assert start is not None and end is not None
    assert (end - start).days == 1


def test_memory_commands(tmp_path, claude_dir, monkeypatch):
    prefs = tmp_path / "prefs.txt"
    prefs.write_text("No emoji.")
    assert (
        "Memory saved: 1 file."
        in runner.invoke(
            app, ["memory", "import", "-"], input="Studies history at university\n"
        ).output
    )
    assert "Preferences saved." in invoke("memory", "import", str(prefs), "--preferences").output
    shown = invoke("memory", "show").output
    assert "Studies history at university" in shown and "No emoji." in shown
    assert "Linked memory" in invoke("memory", "link").output
    assert "senate:begin memory" in (claude_dir / "CLAUDE.md").read_text()
    assert "preferences, copied" in invoke("status").output
    assert "Removed memory" in invoke("memory", "unlink").output
    assert "moved to the trash" in invoke("memory", "clear").output
    assert "No memory yet" in invoke("memory", "show").output
    result = runner.invoke(app, ["memory", "link"])
    assert "No memory yet" in str(result.exception)


def test_large_memory_warns(tmp_path):
    big = tmp_path / "big.md"
    big.write_text("fact\n" * 9000)
    result = runner.invoke(app, ["memory", "import", str(big)])
    assert result.exit_code == 0 and "40,000" in result.output


def test_artifacts_command(make_export):
    from tests.test_artifacts import with_artifact

    invoke("import", str(make_export([with_artifact()])))
    assert "index-script.py" in invoke("artifacts", CHAT_A[:8]).output
    invoke("index")
    result = runner.invoke(app, ["artifacts", "aaaabbbb"])
    assert "claude.ai chats only" in str(result.exception)


def test_skill_commands(claude_dir, tmp_path):
    assert "not installed" in invoke("status").output
    assert "Installed" in invoke("skill", "install").output
    assert (claude_dir / "skills" / "senate" / "SKILL.md").exists()
    assert "skill:    installed" in invoke("status").output
    assert "Already up to date" in invoke("skill", "install").output
    assert "Removed" in invoke("skill", "uninstall").output
    assert "not installed there" in invoke("skill", "uninstall").output
    invoke("skill", "install", "--project", str(tmp_path / "repo"))
    assert (tmp_path / "repo" / ".claude" / "skills" / "senate" / "SKILL.md").exists()


def test_link_survives_project_rename(make_export, tmp_path):
    invoke("import", str(make_export([], [project()])))
    invoke("link", "coursework")
    invoke("import", str(make_export([], [project(name="Renamed project")], name="v2.zip")))
    block = (tmp_path / "CLAUDE.local.md").read_text()
    imported = block.split("\n")[1][1:].replace("\\ ", " ")
    from pathlib import Path

    target = (
        Path(imported.replace("~", str(Path.home()), 1))
        if imported.startswith("~")
        else Path(imported)
    )
    assert "Renamed project" in target.read_text()
    assert "Already linked" in invoke("link", "renamed").output


def test_chatgpt_import_search_and_handoff(make_gpt_export, tmp_path):
    from tests.conftest import GPT_CHAT

    out = invoke("import", str(make_gpt_export())).output
    assert "ChatGPT chats: 1 new" in out
    found = json.loads(invoke("search", "borrow", "--source", "chatgpt", "--json").output)
    assert found[0]["id"] == GPT_CHAT and found[0]["source"] == "chatgpt"
    assert "ChatGPT" in invoke("search", "borrow").output
    assert "ChatGPT chats:        1" in invoke("status").output

    brief = invoke("handoff", GPT_CHAT[:8], "--task", "Explain lifetimes").output
    assert "from ChatGPT to you" in brief and brief.rstrip().endswith("Explain lifetimes")
    written = tmp_path / "brief.md"
    assert "Wrote the brief" in invoke("handoff", GPT_CHAT[:8], "-o", str(written)).output
    assert written.read_text().startswith("# Handoff:")


def test_handoff_with_memory(tmp_path):
    assert "no 'About me'" in runner.invoke(app, ["handoff", "aaaabbbb", "--with-memory"]).output
    runner.invoke(app, ["memory", "import", "-"], input="Studies history\n")
    brief = invoke("handoff", "aaaabbbb", "--with-memory").output
    assert "## About me" in brief and "Studies history" in brief
    assert "from Claude Code" in brief


def test_link_for_codex_and_gemini(monkeypatch, make_export, tmp_path):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    invoke("import", str(make_export([conversation()], [project()])))
    runner.invoke(app, ["memory", "import", "-"], input="Likes Rust\n")

    out = invoke("memory", "link", "--agent", "codex").output
    assert "for Codex" in out and "gets a copy" in out
    codex = tmp_path / "codex" / "AGENTS.md"
    assert "Likes Rust" in codex.read_text()

    runner.invoke(app, ["memory", "import", "-"], input="Likes Go\n")
    assert "Likes Go" in codex.read_text()
    assert "Removed memory" in invoke("memory", "unlink", "--agent", "codex").output

    out = invoke("link", "Coursework", "--agent", "gemini").output
    assert "for Gemini CLI" in out
    gemini = (tmp_path / "GEMINI.md").read_text()
    assert "senate:begin project=33333333" in gemini and "Project instructions" in gemini
    assert "Removed" in invoke("unlink", "Coursework", "-a", "gemini").output

    result = runner.invoke(app, ["link", "Coursework", "--into", "x.md", "--global"])
    assert result.exit_code != 0


def test_memory_clear_removes_copies(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    runner.invoke(app, ["memory", "import", "-"], input="Secret detail\n")
    invoke("memory", "link", "-a", "codex")
    out = invoke("memory", "clear").output
    assert "Removed the copy" in out
    assert "Secret detail" not in (tmp_path / "codex" / "AGENTS.md").read_text()


def test_handoff_refuses_a_folder_as_output(tmp_path):
    result = runner.invoke(app, ["handoff", "aaaabbbb", "-o", str(tmp_path)])
    assert result.exit_code != 0 and "folder" in result.output


def test_main_reports_os_errors_cleanly(monkeypatch, tmp_path):
    from senate import cli

    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "AGENTS.md").write_text("x")

    def deny(*args, **kwargs):
        raise PermissionError(13, "Permission denied", str(locked / "AGENTS.md"))

    monkeypatch.setattr("senate.agents.put_block", deny)
    runner.invoke(app, ["memory", "import", "-"], input="x\n")
    monkeypatch.setattr(
        "sys.argv",
        ["senate", "memory", "link", "-a", "codex", "--into", str(locked / "AGENTS.md")],
    )
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert exit_info.value.code == 1


def test_handoff_for_app(monkeypatch):
    seen = []

    def fake_state(folder):
        seen.append(folder)
        return ["- Branch: `feat/keyring`"]

    monkeypatch.setattr("senate.commands.handoff.repo_state", fake_state)
    brief = invoke("handoff", "aaaabbbb", "--for", "app").output
    assert seen == ["/home/me/code/senate"]
    assert "## Where the work stands" in brief and "feat/keyring" in brief
    assert "short summary of what was done" in brief
    assert "secret tool output" not in brief

    custom = invoke("handoff", "aaaabbbb", "--for", "app", "--task", "Plan the tests").output
    assert custom.rstrip().endswith("Plan the tests")

    plain = invoke("handoff", "aaaabbbb").output
    assert "Where the work stands" not in plain and "Pick up where this left off" in plain


def test_handoff_for_app_skips_repo_for_app_chats(monkeypatch, make_export):
    monkeypatch.setattr(
        "senate.commands.handoff.repo_state", lambda folder: pytest.fail("not for app chats")
    )
    invoke("import", str(make_export([conversation()], [project()])))
    brief = invoke("handoff", CHAT_A[:8], "--for", "app").output
    assert "from claude.ai to you" in brief and "Where the work stands" not in brief
