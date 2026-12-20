"""Command line interface: builds the `ctxport` app from the command modules."""

from __future__ import annotations

from typing import Annotated

import typer

from ctxport import __version__, memory, skill
from ctxport.commands import archive, context
from ctxport.commands._shared import close_all, err, out, parse_date
from ctxport.commands.handoff import handoff
from ctxport.commands.skills import skill_app
from ctxport.export import ExportError
from ctxport.index import LookupFailed
from ctxport.link import LinkRefused

__all__ = ["app", "main", "parse_date"]

app = typer.Typer(
    help="Your claude.ai and ChatGPT history as local Markdown, searchable alongside your "
    "Claude Code sessions, and your context carried into Claude Code, Codex and Gemini CLI. "
    "Unofficial: not affiliated with Anthropic or OpenAI.",
    no_args_is_help=True,
    add_completion=False,
)

# Archive: fill it and read it.
app.command("import")(archive.import_cmd)
app.command("index")(archive.index_cmd)
app.command()(archive.search)
app.command()(archive.view)
app.command()(archive.artifacts)
app.command()(archive.projects)
app.command()(archive.status)
# Context: give it to coding agents and other models.
app.command()(context.link)
app.command()(context.unlink)
app.command()(handoff)
app.add_typer(context.memory_app, name="memory")
app.add_typer(skill_app, name="skill")


def _version(value: bool) -> None:
    if value:
        out.print(f"ctxport {__version__}")
        raise typer.Exit


@app.callback()
def _root(
    ctx: typer.Context,
    version: Annotated[
        bool, typer.Option("--version", callback=_version, is_eager=True, help="Show version.")
    ] = False,
) -> None:
    """Unofficial. Uses only official data exports and your local files; never the network."""
    ctx.call_on_close(close_all)


def main() -> None:
    try:
        app()
    except (
        ExportError,
        LookupFailed,
        LinkRefused,
        memory.MemoryImportError,
        skill.SkillRefused,
        OSError,  # Permission denied, disk full: a message, not a traceback.
    ) as exc:
        err.print(f"[red]Error:[/] {exc}")
        raise SystemExit(1) from None
