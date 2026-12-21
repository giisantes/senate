"""What every command module shares: the consoles, the archive, option types."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from senate.agents import Agent, Refresh
from senate.handoff import SOURCES
from senate.index import Index, Source
from senate.paths import Layout, default_layout

# soft_wrap: never break lines ourselves, so paths stay whole when output is piped
# to another program (coding agents read it that way).
out = Console(soft_wrap=True)
err = Console(stderr=True, soft_wrap=True)

RELATIVE = re.compile(r"^(\d+)([dwmy])$")


class SourceChoice(StrEnum):
    all = "all"
    app = "app"
    code = "code"
    chatgpt = "chatgpt"
    council = "council"

    def as_source(self) -> Source | None:
        return None if self is SourceChoice.all else self.value  # type: ignore[return-value]


SOURCE_LABELS = SOURCES

AgentOption = Annotated[
    Agent,
    typer.Option("--agent", "-a", help="Which coding agent reads it: claude, codex or gemini."),
]
IntoOption = Annotated[
    Path | None,
    typer.Option(help="The file to edit. Default: the agent's personal project file."),
]
GlobalOption = Annotated[
    bool, typer.Option("--global", help="The agent's global file (every project).")
]
ForceOption = Annotated[bool, typer.Option(help="Allow a file that git tracks.")]

_opened: list[Index] = []


def open_archive() -> tuple[Layout, Index]:
    layout = default_layout()
    layout.ensure()
    index = Index(layout.index_db)
    _opened.append(index)
    return layout, index


def close_all() -> None:
    while _opened:
        _opened.pop().close()


def parse_date(value: str | None, *, end: bool = False) -> datetime | None:
    """`2026-12-01`, or relative: `7d`, `2w`, `3m`, `1y`. An end date includes its day."""
    if not value:
        return None
    relative = RELATIVE.match(value.strip().lower())
    if relative:
        amount, unit = int(relative[1]), relative[2]
        days = amount * {"d": 1, "w": 7, "m": 30, "y": 365}[unit]
        return datetime.now(UTC) - timedelta(days=days)
    try:
        day = datetime.strptime(value.strip(), "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError as exc:
        raise typer.BadParameter("Use YYYY-MM-DD, or 7d / 2w / 3m / 1y.") from exc
    return day + timedelta(days=1) if end else day


def report_refresh(result: Refresh) -> None:
    for path in result.changed:
        out.print(f"[dim]Updated the copy in {path}[/]")
    for path in result.refused:
        err.print(
            f"[yellow]Warning:[/] git now tracks {path}, so its copy was not updated. "
            "Run `senate unlink` (or `memory unlink`) for it, or link again with --force."
        )
