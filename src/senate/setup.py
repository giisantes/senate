"""Find the pieces a first run needs: export files the user has downloaded.

Senate cannot sign in to claude.ai or ChatGPT, so everything starts from the
official exports, which arrive by email as zip files. This module only looks;
`senate.commands.setup` does the asking and the importing.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal

from platformdirs import user_downloads_dir

from senate.chatgpt import is_chatgpt_export

Kind = Literal["claude", "chatgpt"]


@dataclass(frozen=True)
class Service:
    label: str
    where: str  # The clicks to request an export, in the service's own words.
    url: str
    wait: str


SERVICES: dict[Kind, Service] = {
    "claude": Service(
        label="claude.ai",
        where="Settings > Privacy > Export data",
        url="https://claude.ai/settings/data-privacy-controls",
        wait="usually a few minutes, sometimes longer",
    ),
    "chatgpt": Service(
        label="ChatGPT",
        where="Settings > Data controls > Export data",
        url="https://chatgpt.com/#settings/DataControls",
        wait="anything from minutes to a day",
    ),
}


def downloads_dir() -> Path:
    return Path(user_downloads_dir())


def export_kind(path: Path) -> Kind | None:
    """Which service a zip came from, or None if it isn't an export. Reads names only."""
    try:
        if not zipfile.is_zipfile(path):
            return None
        if is_chatgpt_export(path):
            return "chatgpt"
        with zipfile.ZipFile(path) as archive:
            names = {PurePosixPath(name).name for name in archive.namelist()}
    except (OSError, zipfile.BadZipFile):
        return None
    return "claude" if "conversations.json" in names else None


def find_exports(folder: Path) -> dict[Kind, Path]:
    """The newest export of each kind among the zip files directly in `folder`."""
    found: dict[Kind, Path] = {}
    try:
        zips = sorted(folder.glob("*.zip"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return found
    for path in zips:  # Oldest first, so the newest of each kind wins.
        kind = export_kind(path)
        if kind:
            found[kind] = path
    return found
