"""`senate debate`: put a question to several coding agents and combine their answers."""

from __future__ import annotations

import sys
from functools import partial
from typing import Annotated

import typer
from rich.markdown import Markdown

from senate import adapters, agents
from senate import debate as debates
from senate.agents import AGENTS, Agent
from senate.commands._shared import err, open_archive, out
from senate.view import strip_controls


def _participants(names: list[str] | None) -> list[Agent]:
    if not names:
        return agents.installed()
    chosen = []
    for name in ",".join(names).split(","):
        try:
            chosen.append(Agent(name.strip().lower()))
        except ValueError:
            known = ", ".join(agent.value for agent in Agent)
            raise typer.BadParameter(f"Unknown agent {name!r}. Choose from: {known}.") from None
    return chosen


def debate(
    question: Annotated[str, typer.Argument(help="What to ask. Use - to read it from a pipe.")],
    with_: Annotated[
        list[str] | None,
        typer.Option("--with", "-w", help="Who takes part, e.g. claude,gemini. Default: all."),
    ] = None,
    rounds: Annotated[
        int, typer.Option(min=1, max=debates.MAX_ROUNDS, help="1 = answers only, no rebuttals.")
    ] = 2,
    final: Annotated[
        Agent | None, typer.Option(help="Who writes the final answer. Default: the first agent.")
    ] = None,
    timeout: Annotated[
        int, typer.Option(min=10, max=3600, help="Seconds to wait for each answer.")
    ] = adapters.DEFAULT_TIMEOUT,
) -> None:
    """Ask several coding agents the same question, let them challenge each other, and combine.

    Every agent runs read-only, signed in as you, and counts against your own usage.

        senate debate "Should the monitor block or only flag on a first offence?"
        senate debate "Is this migration safe?" --with claude,codex --rounds 1
    """
    if question == "-":
        question = sys.stdin.read()
    participants = _participants(with_)
    total = debates.calls(len(participants), rounds)
    names = ", ".join(AGENTS[agent].label for agent in participants)
    err.print(f"[dim]{names}: up to {total} agent runs, {rounds} round(s). Ctrl-C stops it.[/]")

    def show(turn: debates.Turn) -> None:
        if turn.speaker == "You" or turn.note == "Final answer":
            return
        err.print(f"[dim]{turn.speaker} answered ({turn.note.lower()}).[/]")

    result = debates.run(
        question,
        participants,
        partial(adapters.ask, timeout=timeout),
        rounds=rounds,
        final_by=final,
        on_turn=show,
    )
    for problem in result.dropped:
        err.print(f"[yellow]Left out:[/] {problem}")
    layout, index = open_archive()
    debates.save(layout, index, result)
    answer = strip_controls(result.final)
    if sys.stdout.isatty():
        out.print(Markdown(answer))
    else:
        sys.stdout.write(answer + "\n")
    err.print(f"[dim]Full debate saved: `senate view {result.id[:8]}`[/]")
