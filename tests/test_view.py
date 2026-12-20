from rich.console import Console

from ctxport.view import render, split_frontmatter, strip_controls

SAMPLE = """---
title: "A chat"
source: "claude.ai export"
messages: 2
---

# A chat

## You · 2026-12-10 10:00 UTC

Hello \x1b[2Jthere

## Claude · 2026-12-10 10:01 UTC

<details>
<summary>Thinking</summary>

hmm

</details>

Answer with `code`.
"""


def test_render_shows_speakers_and_folds_details():
    console = Console(record=True, width=80, color_system=None)
    console.print(render(SAMPLE))
    text = console.export_text()
    assert "A chat" in text and "claude.ai export" in text
    assert "You · 2026-12-10 10:00 UTC" in text
    assert "▸ Thinking" in text
    assert "<details>" not in text and "</details>" not in text
    assert "\x1b" not in text


def test_strip_controls_keeps_newlines_and_tabs():
    assert strip_controls("a\tb\nc\x1b[31m\x07\x9b") == "a\tb\nc[31m"


def test_frontmatter_without_header():
    assert split_frontmatter("# Just text") == ({}, "# Just text")
    fields, _ = split_frontmatter("---\nbad line\nk: not-json\n---\nbody")
    assert fields == {"k": "not-json"}


def test_chatgpt_turns_get_their_own_rule():
    markdown = (
        '---\ntitle: "g"\nmessages: 2\n---\n\n# g\n\n## You · 2026-12-10 10:00 UTC\n\nq\n\n'
        "## ChatGPT · 2026-12-10 10:01 UTC\n\n```\nunclosed\n"
    )
    console = Console(record=True, width=80)
    console.print(render(markdown))
    text = console.export_text()
    assert "ChatGPT · 2026-12-10 10:01 UTC" in text and "## ChatGPT" not in text
