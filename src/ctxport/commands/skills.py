"""Commands for the Claude Code skill that lets Claude search the archive itself."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from ctxport import skill
from ctxport.commands._shared import out
from ctxport.paths import claude_config_dir

skill_app = typer.Typer(
    help="A Claude Code skill so Claude can search your history itself.",
    no_args_is_help=True,
)


def _skills_root(project: Path | None) -> Path:
    if project is not None:
        return project.expanduser().resolve() / ".claude" / "skills"
    return claude_config_dir() / "skills"


@skill_app.command("install")
def skill_install(
    project: Annotated[
        Path | None,
        typer.Option(help="Install into this project folder instead of for all projects."),
    ] = None,
    force: Annotated[bool, typer.Option(help="Replace a SKILL.md ctxport did not write.")] = False,
) -> None:
    """Install the skill: Claude Code then searches your archive when you mention past chats."""
    result = skill.install(_skills_root(project), force=force)
    verb = "Installed" if result.changed else "Already up to date:"
    out.print(f"{verb} {result.path}")
    if result.changed:
        out.print(
            "[dim]Start a new Claude Code session to pick it up, or type /ctxport to use it.[/]"
        )


@skill_app.command("uninstall")
def skill_uninstall(
    project: Annotated[
        Path | None, typer.Option(help="The project folder it was installed in.")
    ] = None,
) -> None:
    """Remove the skill."""
    root = _skills_root(project)
    if skill.uninstall(root):
        out.print(f"Removed {skill.skill_path(root)}")
    else:
        out.print("The skill was not installed there.")
