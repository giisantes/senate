"""Which coding agents senate can link context into, and how each reads it.

Each agent reads Markdown context files, but they differ in two ways:

- **Where** the files live: a global file in the agent's home folder, and a file
  in the project.
- **How** a file can point at another. Claude Code expands `@path` imports from
  anywhere, so its block is one import line and always reads the latest content.
  Codex has no import syntax, and Gemini CLI only imports from directories it
  allows (normally the workspace, which senate's archive is not in), so their
  blocks hold a copy of the content. senate records each copy in `links.json` so
  `refresh_copies` can rewrite it whenever the content changes.

Adding an agent means adding one `AgentSpec` to `AGENTS`; nothing else changes.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Literal

from senate.link import (
    LinkRefused,
    LinkResult,
    has_block,
    import_line,
    put_block,
    remove_block,
)
from senate.paths import Layout, claude_config_dir
from senate.store import atomic_write

# Codex stops reading instruction files after this many bytes by default
# (`project_doc_max_bytes`), so larger copies are silently cut short.
CODEX_LIMIT_BYTES = 32 * 1024


class Agent(StrEnum):
    claude = "claude"
    codex = "codex"
    gemini = "gemini"


@dataclass(frozen=True)
class AgentSpec:
    label: str
    global_file: Callable[[], Path]
    project_file: str
    style: Literal["import", "copy"]
    approval_note: str = ""


def _codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()


def _gemini_home() -> Path:
    # Gemini CLI puts its .gemini folder under GEMINI_CLI_HOME when that is set.
    return Path(os.environ.get("GEMINI_CLI_HOME") or Path.home()).expanduser() / ".gemini"


AGENTS: dict[Agent, AgentSpec] = {
    Agent.claude: AgentSpec(
        label="Claude Code",
        global_file=lambda: claude_config_dir() / "CLAUDE.md",
        project_file="CLAUDE.local.md",
        style="import",
        approval_note="Claude Code asks once to approve imports from outside the project folder.",
    ),
    Agent.codex: AgentSpec(
        label="Codex",
        global_file=lambda: _codex_home() / "AGENTS.md",
        project_file="AGENTS.md",
        style="copy",
    ),
    Agent.gemini: AgentSpec(
        label="Gemini CLI",
        global_file=lambda: _gemini_home() / "GEMINI.md",
        project_file="GEMINI.md",
        style="copy",
    ),
}


def installed() -> list[Agent]:
    """Agents found on this machine: the command is on PATH, or its home folder exists."""
    return [
        agent
        for agent in Agent
        if shutil.which(agent.value) or AGENTS[agent].global_file().parent.is_dir()
    ]


def target_file(agent: Agent, into: Path | None, global_: bool) -> Path:
    """The file to edit: `--into` as given, the agent's global file, or its project file.

    Always absolute: copies are refreshed later from whatever folder senate runs in.
    """
    if into is not None:
        return into.expanduser().resolve()
    spec = AGENTS[agent]
    chosen = spec.global_file() if global_ else Path(spec.project_file)
    return chosen.expanduser().resolve()


def block_body(agent: Agent, context_file: Path) -> str:
    """What goes between the markers for this agent."""
    if AGENTS[agent].style == "import":
        return import_line(context_file)
    return context_file.read_text(encoding="utf-8")


def link(
    layout: Layout, agent: Agent, target: Path, key: str, context_file: Path, *, force: bool
) -> LinkResult:
    """Add or update a managed block, and remember copies so they can be refreshed."""
    result = put_block(target, key, block_body(agent, context_file), force=force)
    warnings = [*result.warnings, *_unread_warnings(agent, target)]
    if AGENTS[agent].style == "copy":
        _remember(layout, Copy(str(target), key, str(context_file.resolve()), forced=force))
        if agent is Agent.codex and target.stat().st_size > CODEX_LIMIT_BYTES:
            warnings.append(
                f"{target.name} is over 32 KiB; Codex reads only the first 32 KiB by default "
                "(raise project_doc_max_bytes in Codex's config.toml)."
            )
    return LinkResult(result.target, result.changed, warnings)


def _unread_warnings(agent: Agent, target: Path) -> list[str]:
    """Settings that would make the agent skip the file senate just wrote.

    Codex reads AGENTS.override.md instead of AGENTS.md in the same folder when
    the override has any text. (Gemini CLI always reads GEMINI.md, even when
    `context.fileName` names other files, so it needs no check.)
    """
    if agent is Agent.codex and target.name == "AGENTS.md":
        override = target.with_name("AGENTS.override.md")
        try:
            has_text = override.is_file() and bool(override.read_text(encoding="utf-8").strip())
        except (OSError, UnicodeDecodeError):
            has_text = False
        if has_text:
            return [f"{override} has text, so Codex reads it instead of {target.name}."]
    return []


def forget(layout: Layout, target: Path, key: str) -> None:
    """Stop refreshing a copy (called after its block is removed)."""
    kept = [c for c in _copies(layout) if (c.target, c.key) != (str(target), key)]
    _save(layout, kept)


# Copies -----------------------------------------------------------------------


@dataclass(frozen=True)
class Copy:
    target: str
    key: str
    source: str
    forced: bool = False  # Linked with --force into a file git tracks.


def _registry(layout: Layout) -> Path:
    return layout.root / "links.json"


def _copies(layout: Layout) -> list[Copy]:
    path = _registry(layout)
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [Copy(**item) for item in raw]
    except (json.JSONDecodeError, TypeError):
        return []  # A damaged registry only means copies are not refreshed.


def _save(layout: Layout, copies: list[Copy]) -> None:
    atomic_write(_registry(layout), json.dumps([asdict(c) for c in copies], indent=2) + "\n")


def _remember(layout: Layout, copy: Copy) -> None:
    others = [c for c in _copies(layout) if (c.target, c.key) != (copy.target, copy.key)]
    _save(layout, [*others, copy])


@dataclass(frozen=True)
class Refresh:
    changed: list[Path]
    refused: list[Path]  # Now tracked by git, and not linked with --force.


def refresh_copies(layout: Layout) -> Refresh:
    """Rewrite every recorded copy whose block still exists.

    A block the user deleted by hand, or whose source is gone, is dropped from
    the registry instead of being written back. A file git has started tracking
    since it was linked is left alone (and reported), unless it was linked with
    --force, so personal context is never written into a commit unasked.
    """
    report = Refresh([], [])
    kept: list[Copy] = []
    for copy in _copies(layout):
        target, source = Path(copy.target), Path(copy.source)
        if not source.exists() or not has_block(target, copy.key):
            continue
        kept.append(copy)
        body = source.read_text(encoding="utf-8")
        try:
            result = put_block(target, copy.key, body, force=copy.forced)
        except LinkRefused:
            report.refused.append(target)
            continue
        if result.changed:
            report.changed.append(target)
    if kept or _registry(layout).exists():
        _save(layout, kept)
    return report


def drop_copies(layout: Layout, key: str) -> list[Path]:
    """Remove every copy written under `key`, for when its source is deleted.

    An import line to a deleted file shows nothing, but a copy would keep the
    deleted text in the agent's file, so copies are taken out instead.
    """
    removed: list[Path] = []
    kept: list[Copy] = []
    for copy in _copies(layout):
        if copy.key != key:
            kept.append(copy)
        elif remove_block(Path(copy.target), key):
            removed.append(Path(copy.target))
    if removed or _registry(layout).exists():
        _save(layout, kept)
    return removed
