"""Read back the Markdown that ctxport writes for any chat or session.

Every source is rendered the same way: YAML frontmatter, a `# title`, then one
`## Speaker · YYYY-MM-DD HH:MM UTC` heading per turn. `view` and `handoff` both
read files through `parse`, so they agree on where turns start, including when
a message contains code fences or a pasted heading.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

TURN = re.compile(r"^## (?P<who>[^\n·]+?) · (?P<at>\d{4}-\d\d-\d\d \d\d:\d\d UTC)$", re.M)
FRONTMATTER = re.compile(r"\A---\n(?P<body>.*?)\n---\n", re.S)
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")


@dataclass(frozen=True)
class Turn:
    who: str
    at: str
    text: str


@dataclass(frozen=True)
class Transcript:
    meta: dict[str, object]
    turns: list[Turn]
    preamble: str = ""  # Text between the title and the first turn, if any.


def parse(markdown: str) -> Transcript:
    """Read back a Markdown file that ctxport wrote (any source)."""
    meta: dict[str, object] = {}
    head = FRONTMATTER.match(markdown)
    if head:
        for line in head["body"].splitlines():
            key, sep, value = line.partition(": ")
            if not sep:
                continue
            try:
                meta[key] = json.loads(value)
            except json.JSONDecodeError:
                meta[key] = value
    matches = _turn_starts(markdown)
    expected = meta.get("messages", meta.get("turns"))
    if isinstance(expected, int) and len(matches) != expected:
        # A message that opens a code fence and never closes it hides every turn
        # after it from the fence-aware scan. If ignoring fences gives exactly the
        # number of turns the file says it has, that reading is the right one.
        loose = [m for m in TURN.finditer(markdown)]
        if len(loose) == expected:
            matches = loose
    turns = []
    for number, match in enumerate(matches):
        end = matches[number + 1].start() if number + 1 < len(matches) else len(markdown)
        text = markdown[match.end() : end].strip()
        if text:
            turns.append(Turn(match["who"].strip(), match["at"], text))
    body = markdown[head.end() if head else 0 : matches[0].start() if matches else len(markdown)]
    preamble = re.sub(r"\A\s*# [^\n]*\n?", "", body).strip()
    return Transcript(meta, turns, preamble)


def _fence_after(fence: str | None, line: str) -> str | None:
    """The open fence marker after `line`, given the one open before it."""
    marker = FENCE.match(line)
    if not marker:
        return fence
    run = marker.group(1)
    if fence is None:
        return run
    closes = run[0] == fence[0] and len(run) >= len(fence) and not line.strip()[len(run) :]
    return None if closes else fence


def open_fence(text: str) -> str | None:
    """The fence marker still open at the end of `text`, if any."""
    fence: str | None = None
    for line in text.splitlines():
        fence = _fence_after(fence, line)
    return fence


def _turn_starts(markdown: str) -> list[re.Match[str]]:
    """Turn headings outside code fences, in one pass, so a heading pasted into
    a message is not mistaken for the start of a new turn."""
    starts: list[re.Match[str]] = []
    fence: str | None = None
    offset = 0
    for line in markdown.splitlines(keepends=True):
        before, fence = fence, _fence_after(fence, line)
        if before is None and fence is None and not FENCE.match(line):
            heading = TURN.match(markdown, offset, offset + len(line.rstrip("\n")))
            if heading:
                starts.append(heading)
        offset += len(line)
    return starts
