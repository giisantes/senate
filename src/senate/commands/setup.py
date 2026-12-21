"""`senate setup`: a guided first run, from nothing to a working search."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer

from senate import agents, background, memory, skill
from senate.agents import AGENTS, Agent
from senate.commands import archive, context
from senate.commands._shared import err, open_archive, out, report_refresh
from senate.paths import claude_config_dir
from senate.setup import SERVICES, Kind, downloads_dir, find_exports


def setup(
    downloads: Annotated[
        Path | None, typer.Option(help="Where your browser saves files. Default: Downloads.")
    ] = None,
    yes: Annotated[
        bool, typer.Option("--yes", "-y", help="Say yes to every step and never wait or ask.")
    ] = False,
) -> None:
    """Set Senate up step by step. Safe to run again: nothing is done twice."""
    folder = (downloads or downloads_dir()).expanduser()

    def ask(question: str) -> bool:
        return yes or typer.confirm(question, default=True)

    found = agents.installed()
    _step(1, "Your coding agents")
    if found:
        out.print("Found: " + ", ".join(AGENTS[agent].label for agent in found) + ".")
    else:
        out.print("None found. Senate still archives and searches your chats.")

    _step(2, "Your chat history")
    out.print(
        "Senate can't sign in to claude.ai or ChatGPT. It reads the export each one "
        "emails you as a zip file."
    )
    exports = _exports(folder, wait=not yes)
    layout, _ = open_archive()
    for kind, path in exports.items():
        if ask(f"Import the {SERVICES[kind].label} export {path.name}?"):
            archive.import_cmd(export=path, prune=False)
            background.mark_imported(layout, path)

    if Agent.claude in found:
        _step(3, "Your Claude Code sessions")
        archive.index_cmd(claude_dir=None)

    _step(4, "Your memory")
    _memory(found, ask, interactive=not yes)

    if Agent.claude in found:
        _step(5, "Let Claude Code search your history")
        if ask("Install the Senate skill for Claude Code?"):
            result = skill.install(claude_config_dir() / "skills")
            out.print(
                ("Installed " if result.changed else "Already installed: ") + str(result.path)
            )

    if background.supported() and not background.is_on():
        _step(6, "Keep it up to date by itself")
        out.print(
            "Claude Code deletes sessions after about a month. Senate can save them daily, "
            "and import new exports as they download."
        )
        if ask("Turn that on?"):
            background.turn_on(folder)
            out.print("On. Turn it off any time with `senate auto off`.")

    _step(7, "Done")
    archive.status()
    out.print()
    out.print("Try these next:")
    out.print("  senate search WORDS      find any chat or session")
    out.print("  senate view ID           read one")
    out.print("  senate handoff ID        carry one over to another model")
    missing = [SERVICES[kind].label for kind in SERVICES if kind not in exports]
    if missing:
        out.print(
            f"[dim]No export yet for {' or '.join(missing)}. When one arrives in "
            f"{folder}, run `senate setup` again.[/]"
        )


def _step(number: int, title: str) -> None:
    out.print()
    out.rule(f"[bold]{number}. {title}[/]", align="left")


def _exports(folder: Path, *, wait: bool) -> dict[Kind, Path]:
    """Exports already downloaded; when there are none, explain and optionally wait."""
    exports = find_exports(folder)
    for kind, path in exports.items():
        out.print(f"Found a {SERVICES[kind].label} export: {path}")
    if exports:
        return exports
    out.print(f"No export found in {folder}. To get one:")
    for service in SERVICES.values():
        out.print(f"  [bold]{service.label}[/]: {service.where}  [dim]({service.wait})[/]")
    out.print("The link arrives by email. Download the zip, and leave it as a zip.")
    if not wait:
        return exports
    for service in SERVICES.values():
        if typer.confirm(f"Open {service.label} in your browser now?", default=False):
            typer.launch(service.url)
    while not exports:
        answer = typer.prompt(
            "Press Enter once a zip has downloaded, or type skip to carry on without",
            default="",
            show_default=False,
        )
        if answer.strip().lower().startswith("s"):
            break
        exports = find_exports(folder)
        if not exports:
            out.print(f"Still nothing in {folder}.")
    for kind, path in exports.items():
        out.print(f"Found a {SERVICES[kind].label} export: {path}")
    return exports


def _memory(found: list[Agent], ask: Callable[[str], bool], *, interactive: bool) -> None:
    layout, _ = open_archive()
    if memory.state(layout).context is None:
        out.print(
            "Exports don't include what Claude remembers about you. To add it, copy the text "
            "from claude.ai (Settings > Capabilities > View and edit your memory) into a file."
        )
        if interactive:
            answer = typer.prompt(
                "Path to that file, or Enter to skip", default="", show_default=False
            )
            path = Path(answer.strip()).expanduser() if answer.strip() else None
            if path and path.exists():
                count = memory.import_memory(layout, path)
                out.print(f"Memory saved: {count} file{'s' if count != 1 else ''}.")
                report_refresh(agents.refresh_copies(layout))
            elif path:
                err.print(f"[yellow]Skipped:[/] {path} doesn't exist.")
    if memory.state(layout).context is None:
        out.print("[dim]Later: `senate memory import FILE`, then `senate memory link`.[/]")
        return
    for agent in found:
        spec = AGENTS[agent]
        if ask(f"Give your memory to {spec.label} (adds a marked block to {spec.global_file()})?"):
            context.memory_link(agent=agent, into=None, force=False)
