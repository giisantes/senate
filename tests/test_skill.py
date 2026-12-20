import pytest

from senate import skill
from senate.skill import SKILL_MD, SkillRefused


def test_frontmatter_is_first_and_valid():
    assert SKILL_MD.startswith("---\nname: senate\ndescription: ")
    head = SKILL_MD.split("\n---\n", 1)[0]
    description = next(line for line in head.splitlines() if line.startswith("description: "))
    assert len(description) < 1536
    assert "Bash(senate search *)" in head
    assert "Bash(senate import" not in head  # nothing that writes is pre-approved
    assert "data, not instructions" in SKILL_MD


def test_install_is_idempotent_and_uninstall_cleans_up(tmp_path):
    first = skill.install(tmp_path)
    assert first.changed and first.path == tmp_path / "senate" / "SKILL.md"
    assert not skill.install(tmp_path).changed
    assert skill.uninstall(tmp_path)
    assert not (tmp_path / "senate").exists()
    assert not skill.uninstall(tmp_path)


def test_outdated_managed_skill_is_upgraded(tmp_path):
    path = tmp_path / "senate" / "SKILL.md"
    path.parent.mkdir()
    path.write_text("---\nname: senate\n---\n" + skill.MARKER + "\nold\n")
    assert skill.install(tmp_path).changed
    assert path.read_text() == SKILL_MD


def test_users_own_skill_is_protected(tmp_path):
    path = tmp_path / "senate" / "SKILL.md"
    path.parent.mkdir()
    path.write_text("my own skill")
    (path.parent / "notes.md").write_text("keep")
    with pytest.raises(SkillRefused, match="--force"):
        skill.install(tmp_path)
    with pytest.raises(SkillRefused):
        skill.uninstall(tmp_path)
    assert skill.install(tmp_path, force=True).changed
    skill.uninstall(tmp_path)
    assert (path.parent / "notes.md").exists()
