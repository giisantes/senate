"""`ctxport handoff`: carry a conversation over to another model."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated

import typer

from ctxport import memory
from ctxport.claude_code import index_sessions
from ctxport.commands._shared import err, open_archive, out
from ctxport.handoff import DEFAULT_BUDGET, parse, render_brief
from ctxport.paths import claude_config_dir
from ctxport.store import atomic_write


def handoff(
    ident: Annotated[str, typer.Argument(metavar="ID", help="A chat or session ID, or its start.")],
    task: Annotated[
        str | None, typer.Option("--task", "-t", help="What you want the next model to do.")
    ] = None,
    with_memory: Annotated[
        bool, typer.Option("--with-memory", help="Add your imported memory as 'About me'.")
    ] = False,
    budget: Annotated[
        int,
        typer.Option(
            min=1_000, max=200_000, help="Rough size limit for the transcript, in characters."
        ),
    ] = DEFAULT_BUDGET,
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Write the brief to a file.")
    ] = None,
) -> None:
    """Print a brief that lets another model pick up a chat or session where it left off.

    Pipe it into any CLI agent, or paste it into a chat:

        ctxport handoff 1a2b | codex exec -
        ctxport handoff 1a2b -o brief.md
    """
    layout, index = open_archive()
    # Cheap (it only stats transcripts), and lets you hand off the session you're in.
    index_sessions(layout, index, claude_config_dir())
    document = index.find(ident)
    transcript = parse(Path(document.path).read_text(encoding="utf-8"))
    about_me = None
    if with_memory:
        context = memory.state(layout).context
        if context is None:
            err.print("[yellow]Warning:[/] no memory imported, so the brief has no 'About me'.")
        else:
            about_me = context.read_text(encoding="utf-8")
    brief = render_brief(
        transcript, source=document.source, budget=budget, about_me=about_me, task=task
    )
    if output is not None:
        if output.expanduser().is_dir():
            raise typer.BadParameter(f"{output} is a folder: give a file name.", param_hint="-o")
        atomic_write(output.expanduser().resolve(), brief)
        out.print(f"Wrote the brief to {output} ({len(brief):,} characters).")
        return
    sys.stdout.write(brief)
