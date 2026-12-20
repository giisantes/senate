"""Commands that give your context to coding agents: link, unlink and memory."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.markdown import Markdown

from ctxport import agents, memory
from ctxport.agents import AGENTS, Agent
from ctxport.commands._shared import (
    AgentOption,
    ForceOption,
    GlobalOption,
    IntoOption,
    err,
    open_archive,
    out,
    report_refresh,
)
from ctxport.index import Index, LookupFailed, ProjectRow
from ctxport.link import LinkResult, linked_keys, remove_block
from ctxport.paths import default_layout
from ctxport.store import stable_context
from ctxport.view import strip_controls

MEMORY_KEY = "memory"


def find_project(index: Index, query: str) -> ProjectRow:
    projects = index.projects()
    needle = query.strip().lower()
    exact = [p for p in projects if needle in (p.uuid.lower(), p.slug, p.name.lower())]
    matches = exact or [
        p for p in projects if needle in p.name.lower() or p.uuid.lower().startswith(needle)
    ]
    if not matches:
        raise LookupFailed(f"No project matches {query!r}. See `ctxport projects`.")
    if len(matches) > 1:
        names = ", ".join(p.name for p in matches[:6])
        raise LookupFailed(f"{query!r} matches several projects: {names}")
    return matches[0]


def project_key(row: ProjectRow) -> str:
    """Block marker key: the project ID, so a rename doesn't orphan the block."""
    return f"project={row.uuid[:8]}"


def _target(agent: Agent, into: Path | None, global_: bool) -> Path:
    if into and global_:
        raise typer.BadParameter("Use either --into or --global, not both.")
    return agents.target_file(agent, into, global_)


def _report(result: LinkResult, agent: Agent, what: str) -> None:
    for warning in result.warnings:
        err.print(f"[yellow]Warning:[/] {warning}")
    verb = "Linked" if result.changed else "Already linked"
    out.print(f"{verb} {what} for {AGENTS[agent].label} in {result.target}")
    spec = AGENTS[agent]
    if result.changed and spec.approval_note:
        out.print(f"[dim]{spec.approval_note}[/]")
    if result.changed and spec.style == "copy":
        out.print(f"[dim]{spec.label} gets a copy, not an import. ctxport updates it[/]")
        out.print("[dim]whenever you run `ctxport import` or `ctxport memory import`.[/]")


def _unlink(target: Path, key: str) -> bool:
    removed = remove_block(target, key)
    agents.forget(default_layout(), target, key)
    return removed


def link(
    project: Annotated[str, typer.Argument(help="Project name, folder name or ID.")],
    agent: AgentOption = Agent.claude,
    into: IntoOption = None,
    global_: GlobalOption = False,
    force: ForceOption = False,
) -> None:
    """Give a coding agent a claude.ai project's instructions and knowledge files."""
    layout, index = open_archive()
    row = find_project(index, project)
    target = _target(agent, into, global_)
    context = stable_context(layout, row.uuid)
    result = agents.link(layout, agent, target, project_key(row), context, force=force)
    _report(result, agent, f"[bold]{row.name}[/]")


def unlink(
    project: Annotated[str, typer.Argument(help="Project name, folder name or ID.")],
    agent: AgentOption = Agent.claude,
    into: IntoOption = None,
    global_: GlobalOption = False,
) -> None:
    """Remove a project's managed block. Nothing else in the file changes."""
    _, index = open_archive()
    row = find_project(index, project)
    target = _target(agent, into, global_)
    if _unlink(target, project_key(row)):
        out.print(f"Removed {row.name} from {target}")
    else:
        left = ", ".join(linked_keys(target)) or "none"
        out.print(f"{row.name} was not linked in {target} (linked: {left}).")


memory_app = typer.Typer(
    help="claude.ai memory and preferences, copied in by you, for any coding agent.",
    no_args_is_help=True,
)


def _source(path: str) -> tuple[Path | None, str | None]:
    """`-` reads pasted text from standard input."""
    if path == "-":
        if sys.stdin.isatty():
            err.print("Paste the text, then press Ctrl-D (Ctrl-Z then Enter on Windows).")
        return None, sys.stdin.read()
    return Path(path).expanduser(), None


@memory_app.command("import")
def memory_import(
    source: Annotated[
        str, typer.Argument(help="A text or Markdown file, a folder of them, or - to paste.")
    ],
    preferences: Annotated[
        bool, typer.Option(help="This is your preferences text, not your memory.")
    ] = False,
) -> None:
    """Store memory (or preferences) copied from claude.ai, replacing the last copy."""
    layout = default_layout()
    path, text = _source(source)
    if preferences:
        memory.import_preferences(layout, path, text)
        out.print("Preferences saved.")
    else:
        count = memory.import_memory(layout, path, text)
        out.print(f"Memory saved: {count} file{'s' if count != 1 else ''}.")
    context = memory.context_file(layout)
    if memory.is_large(context):
        err.print(
            "[yellow]Warning:[/] this is over 40,000 characters. Agents load it in every "
            "session it is linked to, which uses up context."
        )
    report_refresh(agents.refresh_copies(layout))
    out.print(f"[dim]{context}. Run `ctxport memory link` to give it to a coding agent.[/]")


@memory_app.command("show")
def memory_show() -> None:
    """Print what the agent would see."""
    current = memory.state(default_layout())
    if current.context is None:
        out.print("No memory yet. Copy it from claude.ai and run `ctxport memory import -`.")
        return
    text = current.context.read_text(encoding="utf-8")
    if sys.stdout.isatty():
        out.print(Markdown(strip_controls(text)))
    else:
        sys.stdout.write(text)


@memory_app.command("link")
def memory_link(
    agent: AgentOption = Agent.claude,
    into: Annotated[
        Path | None, typer.Option(help="One project's file instead of the agent's global file.")
    ] = None,
    force: ForceOption = False,
) -> None:
    """Give your memory to a coding agent, in every project (or one, with --into)."""
    layout = default_layout()
    current = memory.state(layout)
    if current.context is None:
        raise LookupFailed("No memory yet: run `ctxport memory import` first.")
    target = _target(agent, into, global_=into is None)
    result = agents.link(layout, agent, target, MEMORY_KEY, current.context, force=force)
    _report(result, agent, "memory")


@memory_app.command("unlink")
def memory_unlink(
    agent: AgentOption = Agent.claude,
    into: Annotated[Path | None, typer.Option(help="Default: the agent's global file.")] = None,
) -> None:
    """Remove the memory block. Nothing else in the file changes."""
    target = _target(agent, into, global_=into is None)
    removed = _unlink(target, MEMORY_KEY)
    out.print(f"Removed memory from {target}" if removed else f"Memory was not linked in {target}.")


@memory_app.command("clear")
def memory_clear() -> None:
    """Move stored memory and preferences to the trash."""
    layout = default_layout()
    if memory.clear(layout):
        out.print("Memory moved to the trash.")
        for path in agents.drop_copies(layout, MEMORY_KEY):
            out.print(f"Removed the copy from {path}")
        if MEMORY_KEY in linked_keys(AGENTS[Agent.claude].global_file()):
            out.print("[dim]Claude Code's import line stays until `ctxport memory unlink`.[/]")
    else:
        out.print("No memory stored.")
