import json
from pathlib import Path

import pytest

from senate.export import ExportError, read_export
from tests.conftest import CHAT_A, conversation, project


def test_reads_zip_with_projects(make_export):
    data = read_export(make_export([conversation()], [project()]))
    assert [c.uuid for c in data.conversations] == [CHAT_A]
    assert data.has_projects_file
    assert data.projects[0].docs[0].filename == "brief.md"


def test_reads_folder_and_bare_json(tmp_path: Path):
    folder = tmp_path / "unzipped" / "nested"
    folder.mkdir(parents=True)
    (folder / "conversations.json").write_text(json.dumps([conversation()]))
    assert len(read_export(tmp_path / "unzipped").conversations) == 1
    assert not read_export(tmp_path / "unzipped").has_projects_file
    assert len(read_export(folder / "conversations.json").conversations) == 1


def test_nulls_become_defaults(make_export):
    raw = conversation()
    raw["name"] = None
    raw["chat_messages"][0]["text"] = None
    data = read_export(make_export([raw]))
    convo = data.conversations[0]
    assert convo.title == "Untitled"
    assert convo.chat_messages[0].text == ""
    assert convo.chat_messages[1].files == []


def test_entries_without_uuid_are_skipped_not_fatal(make_export):
    broken = conversation()
    del broken["uuid"]
    data = read_export(make_export([broken, conversation()]))
    assert len(data.conversations) == 1
    assert "uuid" in data.skipped[0]


def test_nested_project_reference(make_export):
    raw = conversation()
    raw["project"] = {"uuid": "p-1", "name": "x"}
    assert read_export(make_export([raw])).conversations[0].project_uuid == "p-1"


def test_bad_timestamps_do_not_crash(make_export):
    raw = conversation()
    raw["updated_at"] = "not a date"
    assert read_export(make_export([raw])).conversations[0].updated_at.year == 1970


@pytest.mark.parametrize("name", ["missing.zip", "notes.txt"])
def test_rejects_bad_input(tmp_path: Path, name: str):
    path = tmp_path / name
    if name.endswith(".txt"):
        path.write_text("hello")
    with pytest.raises(ExportError):
        read_export(path)


def test_rejects_zip_without_conversations(tmp_path: Path):
    import zipfile

    path = tmp_path / "x.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("users.json", "[]")
    with pytest.raises(ExportError, match=r"No conversations\.json"):
        read_export(path)


def test_invalid_json_is_reported(tmp_path: Path):
    path = tmp_path / "conversations.json"
    path.write_text("{oops")
    with pytest.raises(ExportError, match="Invalid JSON"):
        read_export(path)


def test_traversal_member_names_are_only_read_not_extracted(tmp_path: Path):
    import zipfile

    path = tmp_path / "evil.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("../../conversations.json", json.dumps([conversation()]))
    data = read_export(path)
    assert len(data.conversations) == 1
    assert not (tmp_path.parent / "conversations.json").exists()


def test_folder_search_is_shallow(tmp_path: Path):
    deep = tmp_path / "a" / "b"
    deep.mkdir(parents=True)
    (deep / "conversations.json").write_text(json.dumps([conversation()]))
    with pytest.raises(ExportError, match="No conversations"):
        read_export(tmp_path)
    assert len(read_export(tmp_path / "a").conversations) == 1
