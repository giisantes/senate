"""`senate sync` and `senate auto`: keep the archive current, by hand or by itself."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from senate import background
from senate.commands import archive
from senate.commands._shared import open_archive, out
from senate.paths import claude_config_dir
from senate.setup import SERVICES, downloads_dir, find_exports

DownloadsOption = Annotated[
    Path | None, typer.Option(help="Where your browser saves files. Default: Downloads.")
]


def sync(downloads: DownloadsOption = None) -> None:
    """Save new Claude Code sessions and import any export not imported yet."""
    layout, _ = open_archive()
    if claude_config_dir().is_dir():
        archive.index_cmd(claude_dir=None)
    folder = (downloads or downloads_dir()).expanduser()
    for kind, path in find_exports(folder).items():
        if background.already_imported(layout, path):
            continue
        out.print(f"New {SERVICES[kind].label} export: {path}")
        archive.import_cmd(export=path, prune=False)
        background.mark_imported(layout, path)


auto_app = typer.Typer(
    help="Run `senate sync` by itself: once a day, and whenever a new export is downloaded.",
    no_args_is_help=True,
)


@auto_app.command("on")
def auto_on(downloads: DownloadsOption = None) -> None:
    """Turn background syncing on (Linux with systemd)."""
    folder = (downloads or downloads_dir()).expanduser()
    for path in background.turn_on(folder):
        out.print(f"Wrote {path}")
    out.print(f"On: syncing daily, and whenever a file lands in {folder}.")
    out.print("[dim]See what it did with `journalctl --user -u senate-sync`.[/]")


@auto_app.command("off")
def auto_off() -> None:
    """Turn background syncing off and remove its files."""
    out.print("Background syncing is off." if background.turn_off() else "It wasn't on.")


@auto_app.command("status")
def auto_status() -> None:
    """Say whether background syncing is on."""
    out.print("Background syncing is on." if background.is_on() else "Background syncing is off.")
