import json
import zipfile

import pytest
from typer.testing import CliRunner

from senate.cli import app
from senate.setup import export_kind, find_exports
from tests.conftest import conversation, gpt_conversation

runner = CliRunner()


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path, claude_dir):
    monkeypatch.setenv("SENATE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_dir))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("GEMINI_CLI_HOME", str(tmp_path / "no-gemini"))
    monkeypatch.setattr("senate.agents.shutil.which", lambda name: None)
    monkeypatch.setattr("senate.background.supported", lambda: False)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def downloads(tmp_path, make_export, make_gpt_export):
    folder = tmp_path / "Downloads"
    folder.mkdir()
    make_export([conversation()]).rename(folder / "data-2026-12-20.zip")
    make_gpt_export([gpt_conversation()]).rename(folder / "chatgpt-export.zip")
    with zipfile.ZipFile(folder / "holiday-photos.zip", "w") as other:
        other.writestr("beach.txt", "not an export")
    (folder / "broken.zip").write_text("not a zip")
    return folder


def test_finds_only_real_exports(downloads, tmp_path):
    assert export_kind(downloads / "data-2026-12-20.zip") == "claude"
    assert export_kind(downloads / "chatgpt-export.zip") == "chatgpt"
    assert export_kind(downloads / "holiday-photos.zip") is None
    assert export_kind(downloads / "broken.zip") is None
    assert set(find_exports(downloads)) == {"claude", "chatgpt"}
    assert find_exports(tmp_path / "missing") == {}


def test_yes_runs_every_step_and_is_repeatable(downloads, tmp_path):
    (tmp_path / "codex").mkdir()
    args = ["setup", "--yes", "--downloads", str(downloads)]
    first = runner.invoke(app, args)
    assert first.exit_code == 0, first.output + repr(first.exception)
    assert "Found: Claude Code, Codex." in first.output
    assert "Chats: 1 new" in first.output and "ChatGPT chats: 1 new" in first.output
    assert "Installed" in first.output and "senate search WORDS" in first.output
    found = json.loads(runner.invoke(app, ["search", "borrow", "--json"]).output)
    assert found[0]["source"] == "chatgpt"

    again = runner.invoke(app, args)
    assert again.exit_code == 0
    assert "1 unchanged" in again.output and "Already installed" in again.output


def test_memory_is_imported_and_linked_on_request(downloads, tmp_path):
    (tmp_path / "codex").mkdir()
    notes = tmp_path / "memory.txt"
    notes.write_text("Likes Rust")
    answers = "y\ny\n" + f"{notes}\n" + "n\ny\n" + "n\n"
    result = runner.invoke(app, ["setup", "--downloads", str(downloads)], input=answers)
    assert result.exit_code == 0, result.output + repr(result.exception)
    assert "Memory saved: 1 file." in result.output
    assert "Likes Rust" in (tmp_path / "codex" / "AGENTS.md").read_text()
    assert "memory for Claude Code" not in result.output  # declined


def test_nothing_downloaded_yet_ends_with_next_steps(tmp_path, monkeypatch):
    empty = tmp_path / "Downloads"
    empty.mkdir()
    opened = []
    monkeypatch.setattr("typer.launch", opened.append)
    answers = "y\nn\n" + "\n" + "skip\n" + "\n" + "n\nn\n"
    result = runner.invoke(app, ["setup", "--downloads", str(empty)], input=answers)
    assert result.exit_code == 0, result.output + repr(result.exception)
    assert opened == ["https://claude.ai/settings/data-privacy-controls"]
    assert "Still nothing" in result.output
    assert "run `senate setup` again" in result.output

    quiet = runner.invoke(app, ["setup", "--yes", "--downloads", str(empty)])
    assert quiet.exit_code == 0 and "To get one:" in quiet.output
