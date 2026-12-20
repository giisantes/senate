import os

import pytest

from senate import memory
from senate.memory import MemoryImportError


def test_pasted_memory_and_preferences_build_context(layout):
    memory.import_memory(layout, None, "# Work\nWorks as a designer.\nSee @~/.ssh/id_rsa\n")
    memory.import_preferences(layout, None, "Be concise.\n")
    context = memory.context_file(layout).read_text()
    assert "## How I like Claude to respond\n\nBe concise." in context
    assert "### Work" in context  # demoted under the section heading
    assert "`@~/.ssh/id_rsa`" in context
    assert "may be out of date" in context
    state = memory.state(layout)
    assert state.preferences is not None and len(state.files) == 1 and state.imported_at


def test_folder_import_strips_frontmatter_and_skips_other_files(layout, tmp_path):
    source = tmp_path / "mem"
    (source / "people").mkdir(parents=True)
    (source / "profile.md").write_text("---\nname: profile\n---\n\n- likes tea\n")
    (source / "people" / "sam.md").write_text("Sam is a friend\n")
    (source / "photo.png").write_bytes(b"\x89PNG")
    assert memory.import_memory(layout, source) == 2
    context = memory.context_file(layout).read_text()
    assert "### people/sam.md" in context and "### profile.md" in context
    assert "name: profile" not in context and "likes tea" in context


@pytest.mark.skipif(os.name != "posix", reason="symlinks")
def test_symlinks_are_not_followed(layout, tmp_path):
    secret = tmp_path / "secret.md"
    secret.write_text("TOP SECRET")
    source = tmp_path / "mem"
    source.mkdir()
    (source / "real.md").write_text("ok")
    (source / "link.md").symlink_to(secret)
    memory.import_memory(layout, source)
    assert "TOP SECRET" not in memory.context_file(layout).read_text()


def test_reimport_replaces_and_trashes_old(layout):
    memory.import_memory(layout, None, "old fact")
    memory.import_memory(layout, None, "new fact")
    context = memory.context_file(layout).read_text()
    assert "new fact" in context and "old fact" not in context
    assert list(layout.trash.rglob("pasted.md"))


@pytest.mark.parametrize("text", ["", "   \n"])
def test_empty_input_is_refused(layout, text):
    with pytest.raises(MemoryImportError, match="empty"):
        memory.import_memory(layout, None, text)
    with pytest.raises(MemoryImportError, match="empty"):
        memory.import_preferences(layout, None, text)


def test_bad_sources(layout, tmp_path):
    with pytest.raises(MemoryImportError, match="does not exist"):
        memory.import_memory(layout, tmp_path / "nope")
    (tmp_path / "empty").mkdir()
    with pytest.raises(MemoryImportError, match=r"No \.md"):
        memory.import_memory(layout, tmp_path / "empty")
    binary = tmp_path / "bin.md"
    binary.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(MemoryImportError, match="UTF-8"):
        memory.import_memory(layout, binary)
    big = tmp_path / "big.md"
    big.write_text("x" * (memory.MAX_FILE_BYTES + 1))
    with pytest.raises(MemoryImportError, match="1 MiB"):
        memory.import_memory(layout, big)


def test_headings_in_code_fences_are_left_alone(layout):
    memory.import_memory(layout, None, "```\n# not a heading\n```\n# Heading\n")
    context = memory.context_file(layout).read_text()
    assert "```\n# not a heading\n```" in context and "### Heading" in context


def test_clear(layout):
    assert not memory.clear(layout)
    memory.import_memory(layout, None, "fact")
    assert memory.clear(layout)
    assert memory.state(layout).context is None
