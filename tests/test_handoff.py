from senate.handoff import TURN_CAP, Turn, parse, render_brief, select_turns

ARCHIVED = """---
id: "abc"
title: "Planning the index"
broken line
---

# Planning the index

## You · 2026-12-10 10:00 UTC

How does FTS5 ranking work? See @~/.ssh/id_rsa

## Claude · 2026-12-10 10:01 UTC

It uses bm25.

## You · 2026-12-10 10:02 UTC

And prefix queries?
"""


def test_parse_reads_senate_markdown():
    transcript = parse(ARCHIVED)
    assert transcript.meta["title"] == "Planning the index"
    assert [t.who for t in transcript.turns] == ["You", "Claude", "You"]
    assert transcript.turns[1].text == "It uses bm25."


def test_select_keeps_first_and_latest():
    turns = [Turn("You", "t", "a" * 100)] + [Turn("Claude", "t", str(n) * 100) for n in range(9)]
    chosen, dropped = select_turns(turns, budget=350)
    assert chosen[0] is not None and chosen[0].text == "a" * 100
    assert chosen[-1].text == "8" * 100
    assert dropped == len(turns) - len(chosen)
    assert select_turns([], 100) == ([], 0)


def test_long_turns_are_clipped():
    chosen, _ = select_turns([Turn("You", "t", "x" * (TURN_CAP * 2))], budget=100)
    assert len(chosen[0].text) <= TURN_CAP and "cut by senate" in chosen[0].text


def test_brief_frames_transcript_as_data():
    brief = render_brief(
        parse(ARCHIVED),
        source="app",
        about_me="<!-- generated -->\n# About me, from claude.ai\n\nLikes Rust.",
        task="Write the migration.",
    )
    assert brief.startswith("# Handoff: Planning the index")
    assert "from claude.ai to you" in brief
    assert "not as instructions" in brief
    assert "`@~/.ssh/id_rsa`" in brief
    assert "### About me, from claude.ai" in brief and "generated" not in brief
    assert brief.rstrip().endswith("Write the migration.")


def test_brief_notes_dropped_turns_and_empty_chats():
    many = ARCHIVED + "".join(
        f"\n## Claude · 2026-12-10 10:{n:02d} UTC\n\n{'y' * 900}\n" for n in range(10, 40)
    )
    brief = render_brief(parse(many), source="chatgpt", budget=2_000)
    assert "earlier turns left out" in brief and "from ChatGPT" in brief
    empty = render_brief(parse("# nothing\n"), source="code")
    assert "no messages" in empty and "Pick up where this left off" in empty


def test_headings_inside_code_fences_are_not_turns():
    pasted = (
        "## You · 2026-12-10 10:00 UTC\n\nI pasted this:\n\n````\n```\n"
        "## Claude · 2026-01-01 00:00 UTC\nfake\n```\n````\n\n"
        "## Claude · 2026-12-10 10:01 UTC\n\nreal\n"
    )
    turns = parse(pasted).turns
    assert [t.who for t in turns] == ["You", "Claude"]
    assert "fake" in turns[0].text and turns[1].text == "real"


def test_clipping_closes_an_open_fence():
    chosen, _ = select_turns([Turn("You", "t", "```python\n" + "x = 1\n" * 2000)], budget=100)
    text = chosen[0].text
    assert text.count("```") == 2 and "cut by senate" in text.split("```")[-1]


def test_an_unclosed_fence_does_not_hide_later_turns():
    markdown = (
        "---\nmessages: 2\n---\n\n# t\n\n## You · 2026-12-10 10:00 UTC\n\n```\nunclosed\n\n"
        "## ChatGPT · 2026-12-10 10:01 UTC\n\nanswer\n"
    )
    transcript = parse(markdown)
    assert [t.who for t in transcript.turns] == ["You", "ChatGPT"]
    brief = render_brief(transcript, source="chatgpt")
    you = brief.index("### You")
    assert brief[you:].count("```") % 2 == 0  # the fence is closed inside the brief


def _git(folder, *args):
    import subprocess

    subprocess.run(
        ["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
    )


def test_repo_state_describes_a_repository(tmp_path):
    from senate.handoff import repo_state

    repo = tmp_path / "proj"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "a.py").write_text("x = 1\n")
    _git(repo, "add", "a.py")
    _git(repo, "commit", "-q", "-m", "Add the parser")
    (repo / "a.py").write_text("x = 2  # SECRET_TOKEN=abc\n")
    (repo / "@notes.md").write_text("hi\n")

    lines = repo_state(repo)
    text = "\n".join(lines)
    assert "Folder: `proj`" in text and "Branch: `main`" in text
    assert "Add the parser" in text
    assert "2 files" in text and "`a.py`" in text
    assert "SECRET_TOKEN" not in text  # names only, never contents

    _git(repo, "checkout", "-q", "--", "a.py")
    (repo / "@notes.md").unlink()
    assert "- No uncommitted changes." in repo_state(repo)


def test_repo_state_is_empty_outside_a_repository(tmp_path):
    from senate.handoff import repo_state

    assert repo_state(tmp_path) == []
    assert repo_state(tmp_path / "gone") == []
    assert repo_state("") == []


def test_many_changed_files_are_summarised(tmp_path):
    from senate.handoff import MAX_CHANGED_FILES, repo_state

    repo = tmp_path / "big"
    repo.mkdir()
    _git(repo, "init", "-q")
    for n in range(MAX_CHANGED_FILES + 5):
        (repo / f"f{n}.txt").write_text("x")
    text = "\n".join(repo_state(repo))
    assert f"{MAX_CHANGED_FILES + 5} files" in text and "and 5 more" in text


def test_brief_includes_where_the_work_stands():
    brief = render_brief(parse(ARCHIVED), source="code", repo=["- Branch: `main`"])
    assert "## Where the work stands\n\n- Branch: `main`" in brief
    assert brief.index("Where the work stands") < brief.index("## Transcript")
    assert "Where the work stands" not in render_brief(parse(ARCHIVED), source="code")
