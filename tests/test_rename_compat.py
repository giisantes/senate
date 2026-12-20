"""Everything set up under the old name (ctxport) keeps working under Senate."""

import os

import pytest

from senate import skill
from senate.agents import Agent, link, refresh_copies
from senate.link import has_block, linked_keys, put_block, remove_block
from senate.paths import adopt_legacy_home, data_home

OLD_BLOCK = (
    "# Mine\n\n"
    "<!-- ctxport:begin memory (managed by ctxport; edits inside are overwritten) -->\n"
    "@~/.local/share/ctxport/memory/CONTEXT.md\n"
    "<!-- ctxport:end memory -->\n"
)


def test_old_blocks_are_found_upgraded_and_removed(tmp_path):
    target = tmp_path / "CLAUDE.md"
    target.write_text(OLD_BLOCK)
    assert linked_keys(target) == ["memory"] and has_block(target, "memory")
    put_block(target, "memory", "@~/new/CONTEXT.md")
    text = target.read_text()
    assert "ctxport" not in text and text.count("senate:begin memory") == 1
    assert text.startswith("# Mine")

    target.write_text(OLD_BLOCK)
    assert remove_block(target, "memory") and target.read_text() == "# Mine\n"


def test_old_copies_still_refresh(layout, tmp_path):
    context = tmp_path / "CONTEXT.md"
    context.write_text("first")
    target = tmp_path / "AGENTS.md"
    link(layout, Agent.codex, target, "memory", context, force=False)
    target.write_text(target.read_text().replace("senate:", "ctxport:"))  # as 0.4 wrote it
    context.write_text("second")
    assert refresh_copies(layout).changed == [target]
    assert "second" in target.read_text() and "ctxport:" not in target.read_text()


def test_old_skill_is_replaced_and_removed(tmp_path):
    old = skill.legacy_path(tmp_path)
    old.parent.mkdir(parents=True)
    old.write_text(f"---\nname: ctxport\n---\n\n{skill.LEGACY_MARKER}\n")
    assert skill.install(tmp_path).changed
    assert not old.exists() and skill.skill_path(tmp_path).exists()

    old.parent.mkdir()
    old.write_text(f"{skill.LEGACY_MARKER}\n")
    assert skill.uninstall(tmp_path) and not old.exists()
    assert not skill.skill_path(tmp_path).exists()


def test_a_hand_written_ctxport_skill_is_left_alone(tmp_path):
    old = skill.legacy_path(tmp_path)
    old.parent.mkdir(parents=True)
    old.write_text("my own skill")
    skill.install(tmp_path)
    assert old.read_text() == "my own skill"


def test_old_env_var_still_works(monkeypatch, tmp_path):
    monkeypatch.delenv("SENATE_HOME", raising=False)
    monkeypatch.setenv("CTXPORT_HOME", str(tmp_path / "old"))
    assert data_home() == tmp_path / "old"
    monkeypatch.setenv("SENATE_HOME", str(tmp_path / "new"))
    assert data_home() == tmp_path / "new"


@pytest.mark.skipif(os.name != "posix", reason="symlinks")
def test_old_data_folder_moves_and_old_paths_still_resolve(tmp_path):
    old, new = tmp_path / "ctxport", tmp_path / "senate"
    (old / "memory").mkdir(parents=True)
    (old / "memory" / "CONTEXT.md").write_text("me")
    assert adopt_legacy_home(new, old) == new
    assert (new / "memory" / "CONTEXT.md").read_text() == "me"
    assert old.is_symlink() and (old / "memory" / "CONTEXT.md").read_text() == "me"
    assert adopt_legacy_home(new, old) == new  # Second run changes nothing.


def test_no_old_folder_means_the_new_one(tmp_path):
    assert adopt_legacy_home(tmp_path / "senate", tmp_path / "ctxport") == tmp_path / "senate"


def test_without_symlinks_the_old_folder_is_used_in_place(tmp_path, monkeypatch):
    old, new = tmp_path / "ctxport", tmp_path / "senate"
    old.mkdir()

    def refuse(*args, **kwargs):
        raise OSError("no symlinks here")

    monkeypatch.setattr("pathlib.Path.symlink_to", refuse)
    assert adopt_legacy_home(new, old) == old
    assert old.is_dir() and not new.exists()
