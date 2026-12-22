from pathlib import Path

import pytest
from typer.testing import CliRunner

from senate import background
from senate.cli import app
from tests.conftest import conversation

runner = CliRunner()


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path, claude_dir):
    monkeypatch.setenv("SENATE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_dir))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def systemctl(monkeypatch):
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(background, "supported", lambda: True)
    monkeypatch.setattr(background, "_systemctl", lambda *args: calls.append(args))
    return calls


def test_units_run_sync_daily_and_on_download(tmp_path):
    senate, downloads = Path("/usr/bin/senate"), tmp_path / "Downloads"
    units = background.unit_files(senate, downloads)
    service = units["senate-sync.service"]
    assert f'ExecStart="{senate}" sync --downloads "{downloads}"' in service
    assert 'Environment="SENATE_HOME=' in service
    assert "OnCalendar=daily" in units["senate-sync.timer"]
    assert "Persistent=true" in units["senate-sync.timer"]
    assert f"PathChanged={downloads}" in units["senate-sync.path"]


def test_auto_on_off_and_status(systemctl, tmp_path):
    assert "is off" in runner.invoke(app, ["auto", "status"]).output
    result = runner.invoke(app, ["auto", "on", "--downloads", str(tmp_path)])
    assert result.exit_code == 0, result.output
    units = tmp_path / "config" / "systemd" / "user"
    assert sorted(p.name for p in units.iterdir()) == [
        "senate-sync.path",
        "senate-sync.service",
        "senate-sync.timer",
    ]
    assert ("enable", "--now", "senate-sync.timer", "senate-sync.path") in systemctl
    assert "is on" in runner.invoke(app, ["auto", "status"]).output

    assert "is off" in runner.invoke(app, ["auto", "off"]).output
    assert not any(units.iterdir())
    assert "wasn't on" in runner.invoke(app, ["auto", "off"]).output


def test_auto_on_needs_systemd(monkeypatch):
    monkeypatch.setattr(background, "supported", lambda: False)
    with pytest.raises(background.BackgroundError):
        background.turn_on(Path("/tmp"))


def test_sync_imports_each_export_once(make_export, tmp_path):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    make_export([conversation()]).replace(downloads / "data.zip")
    first = runner.invoke(app, ["sync", "--downloads", str(downloads)])
    assert first.exit_code == 0, first.output + repr(first.exception)
    assert "New claude.ai export" in first.output and "Chats: 1 new" in first.output
    assert "Claude Code sessions:" in first.output

    again = runner.invoke(app, ["sync", "--downloads", str(downloads)])
    assert "New claude.ai export" not in again.output

    make_export([conversation(name="Renamed")], name="newer.zip").replace(downloads / "data.zip")
    third = runner.invoke(app, ["sync", "--downloads", str(downloads)])
    assert "New claude.ai export" in third.output
