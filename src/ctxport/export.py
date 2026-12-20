"""Read the official claude.ai data export (Settings > Privacy > Export data).

Accepts the downloaded .zip, an unzipped folder, or a bare conversations.json.
Nothing is extracted to disk: zip members are read in memory by name, so a
malicious archive cannot write files anywhere ("zip slip").
"""

from __future__ import annotations

import json
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import ValidationError

from ctxport.models import Conversation, Project

CONVERSATIONS = "conversations.json"
PROJECTS = "projects.json"

# Refuse absurd members: a guard against zip bombs, far above any real export.
MAX_MEMBER_BYTES = 4 * 1024**3


class ExportError(Exception):
    """The input is not a readable claude.ai export."""


@dataclass
class ExportData:
    conversations: list[Conversation] = field(default_factory=list)
    projects: list[Project] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    # IDs of records that failed to parse: still in the export, so never pruned.
    skipped_ids: set[str] = field(default_factory=set)
    has_projects_file: bool = False


def _load_zip(path: Path) -> dict[str, Any]:
    found: dict[str, Any] = {}
    try:
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                name = PurePosixPath(info.filename).name
                if name not in (CONVERSATIONS, PROJECTS) or info.is_dir():
                    continue
                if info.file_size > MAX_MEMBER_BYTES:
                    raise ExportError(f"{info.filename} is too large to be a real export.")
                with archive.open(info) as handle:
                    found[name] = json.load(handle)
    except zipfile.BadZipFile as exc:
        raise ExportError(f"{path} is not a valid zip file.") from exc
    return found


def _load_dir(path: Path) -> dict[str, Any]:
    """The folder itself, or one level down (an unzipped export's own folder)."""
    found: dict[str, Any] = {}
    for name in (CONVERSATIONS, PROJECTS):
        matches = sorted([*path.glob(name), *path.glob(f"*/{name}")])
        if matches:
            with matches[0].open(encoding="utf-8") as handle:
                found[name] = json.load(handle)
    return found


def _as_list(value: Any, what: str) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    raise ExportError(f"{what} should hold a list, found {type(value).__name__}.")


def _parse_all[T: (Conversation, Project)](
    model: type[T], raw: Iterable[Any], skipped: list[str], skipped_ids: set[str]
) -> list[T]:
    parsed: list[T] = []
    for item in raw:
        try:
            parsed.append(model.model_validate(item))
        except ValidationError as exc:
            ident = item.get("uuid", "?") if isinstance(item, dict) else "?"
            first = exc.errors()[0]
            where = ".".join(str(part) for part in first["loc"])
            skipped.append(f"{model.__name__} {ident}: {where}: {first['msg']}")
            if isinstance(ident, str) and ident != "?":
                skipped_ids.add(ident)
    return parsed


def read_export(path: Path) -> ExportData:
    """Load conversations (and projects, when present) from an export."""
    path = path.expanduser()
    if not path.exists():
        raise ExportError(f"{path} does not exist.")
    try:
        if path.is_dir():
            files = _load_dir(path)
        elif zipfile.is_zipfile(path):
            files = _load_zip(path)
        elif path.name.endswith(".json"):
            with path.open(encoding="utf-8") as handle:
                files = {CONVERSATIONS: json.load(handle)}
        else:
            raise ExportError(f"{path} is not a .zip, a folder or a conversations.json.")
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ExportError(f"Invalid JSON in {path}: {exc}") from exc

    if CONVERSATIONS not in files:
        raise ExportError(f"No {CONVERSATIONS} found in {path}.")

    data = ExportData(has_projects_file=PROJECTS in files)
    data.conversations = _parse_all(
        Conversation, _as_list(files[CONVERSATIONS], CONVERSATIONS), data.skipped, data.skipped_ids
    )
    if PROJECTS in files:
        project_ids: set[str] = set()  # Projects are never pruned, so these aren't needed.
        data.projects = _parse_all(
            Project, _as_list(files[PROJECTS], PROJECTS), data.skipped, project_ids
        )
    return data
