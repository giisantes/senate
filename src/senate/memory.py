"""claude.ai memory and preferences, copied in by the user, for Claude Code.

The official export does not include memory, and v0.x never contacts claude.ai,
so the user copies the text out of claude.ai (Settings) and imports it here: a
pasted file, standard input, or a folder of Markdown files. senate writes a
CONTEXT.md that a CLAUDE.md can import.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from senate.paths import Layout
from senate.store import atomic_write, move_to_trash, neutralize_imports, safe_filename

MAX_FILE_BYTES = 1024 * 1024
MAX_FILES = 500
# Claude Code loads imported files into every session: warn past this size.
LARGE_CONTEXT_CHARS = 40_000
TEXT_SUFFIXES = {".md", ".markdown", ".txt"}
HEADING = re.compile(r"^(#{1,4}) ", re.M)
FRONTMATTER = re.compile(r"\A---\n.*?\n---\n", re.S)


class MemoryImportError(Exception):
    """The memory input could not be used."""


@dataclass(frozen=True)
class MemoryState:
    files: list[Path]
    preferences: Path | None
    imported_at: str | None
    context: Path | None


def memory_root(layout: Layout) -> Path:
    return layout.root / "memory"


def _files_dir(layout: Layout) -> Path:
    return memory_root(layout) / "files"


def _preferences_file(layout: Layout) -> Path:
    return memory_root(layout) / "preferences.md"


def context_file(layout: Layout) -> Path:
    return memory_root(layout) / "CONTEXT.md"


def _meta_file(layout: Layout) -> Path:
    return memory_root(layout) / "meta.json"


def _read_text(path: Path) -> str:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise MemoryImportError(f"{path} is over 1 MiB; that is not a memory file.")
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise MemoryImportError(f"{path} is not UTF-8 text.") from exc


def _collect(source: Path) -> dict[str, str]:
    """Relative name -> text, for one file or every text file under a folder."""
    if source.is_file():
        return {safe_filename(source.name, "memory.md"): _read_text(source)}
    if not source.is_dir():
        raise MemoryImportError(f"{source} does not exist.")
    found: dict[str, str] = {}
    for path in sorted(source.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES or path.is_symlink():
            continue
        parts = [safe_filename(part, "_") for part in path.relative_to(source).parts]
        found["/".join(parts)] = _read_text(path)
        if len(found) > MAX_FILES:
            raise MemoryImportError(f"{source} holds over {MAX_FILES} text files.")
    if not found:
        raise MemoryImportError(f"No .md or .txt files in {source}.")
    return found


def import_memory(layout: Layout, source: Path | None, text: str | None = None) -> int:
    """Replace the stored memory with a file, a folder, or pasted text."""
    files = {"pasted.md": text} if text is not None else _collect(source or Path())
    if not any(body.strip() for body in files.values()):
        raise MemoryImportError("The memory text is empty.")
    layout.ensure()
    if _files_dir(layout).exists():
        move_to_trash(layout, _files_dir(layout))
    for name, body in files.items():
        atomic_write(_files_dir(layout) / name, body)
    _touch_meta(layout)
    rebuild_context(layout)
    return len(files)


def import_preferences(layout: Layout, source: Path | None, text: str | None = None) -> None:
    body = text if text is not None else _read_text(source or Path())
    if not body.strip():
        raise MemoryImportError("The preferences text is empty.")
    layout.ensure()
    if _preferences_file(layout).exists():
        move_to_trash(layout, _preferences_file(layout))
    atomic_write(_preferences_file(layout), body)
    _touch_meta(layout)
    rebuild_context(layout)


def clear(layout: Layout) -> bool:
    root = memory_root(layout)
    if not root.exists():
        return False
    move_to_trash(layout, root)
    return True


def _touch_meta(layout: Layout) -> None:
    stamp = datetime.now(UTC).replace(microsecond=0).isoformat()
    atomic_write(_meta_file(layout), json.dumps({"imported_at": stamp}) + "\n")


def state(layout: Layout) -> MemoryState:
    files_dir = _files_dir(layout)
    files = sorted(p for p in files_dir.rglob("*") if p.is_file()) if files_dir.exists() else []
    preferences = _preferences_file(layout)
    imported_at = None
    if _meta_file(layout).exists():
        imported_at = json.loads(_meta_file(layout).read_text(encoding="utf-8")).get("imported_at")
    context = context_file(layout)
    return MemoryState(
        files=files,
        preferences=preferences if preferences.exists() else None,
        imported_at=imported_at,
        context=context if context.exists() else None,
    )


def _demote(text: str, levels: int = 2) -> str:
    """Push headings down so a memory file nests under this file's own headings."""
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        if not in_fence:
            line = HEADING.sub(lambda m: "#" * min(6, len(m.group(1)) + levels) + " ", line)
        out.append(line)
    return "\n".join(out)


def _clean(text: str) -> str:
    return neutralize_imports(_demote(FRONTMATTER.sub("", text.strip() + "\n"))).strip()


def rebuild_context(layout: Layout) -> Path:
    current = state(layout)
    date = (current.imported_at or "")[:10] or "an unknown date"
    lines = [
        "<!-- Generated by senate from text copied out of claude.ai."
        " Rewritten on every `senate memory import`. -->",
        "",
        "# About me, from claude.ai",
        "",
        f"Copied from claude.ai on {date}; it may be out of date. "
        "What I say in this session takes priority.",
    ]
    if current.preferences:
        lines += [
            "",
            "## How I like Claude to respond",
            "",
            _clean(current.preferences.read_text(encoding="utf-8")),
        ]
    if current.files:
        lines += ["", "## What claude.ai remembers about me"]
        files_dir = _files_dir(layout)
        for path in current.files:
            body = _clean(path.read_text(encoding="utf-8"))
            if not body:
                continue
            if len(current.files) > 1:
                lines += ["", f"### {path.relative_to(files_dir).as_posix()}"]
            lines += ["", body]
    target = context_file(layout)
    atomic_write(target, "\n".join(lines).rstrip() + "\n")
    return target


def is_large(path: Path) -> bool:
    return len(path.read_text(encoding="utf-8")) > LARGE_CONTEXT_CHARS
