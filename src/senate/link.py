"""Add or remove senate's managed blocks in an agent's context file.

A block is two marker comments around a body: one `@import` line for agents
that support imports, or a copy of the content for agents that don't (see
`senate.agents`). Everything outside the markers is left exactly as it was.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

BEGIN = "<!-- senate:begin {key} (managed by senate; edits inside are overwritten) -->"
END = "<!-- senate:end {key} -->"


# Blocks written before the rename say "ctxport" instead of "senate". They are
# still found, replaced (as senate blocks) and removed like new ones.
NAMES = "(?:senate|ctxport)"
MARKER_TEXT = re.compile(rf"<!--\s*{NAMES}:(?:begin|end)\b.*?-->\n?", re.S)


class LinkRefused(Exception):
    """Writing the block would be unsafe without an explicit --force."""


@dataclass(frozen=True)
class LinkResult:
    target: Path
    changed: bool
    warnings: list[str]


def import_line(path: Path) -> str:
    """An `@` import Claude Code understands: `~` for home, spaces escaped."""
    resolved = path.expanduser().resolve()
    try:
        text = "~/" + resolved.relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        text = resolved.as_posix()
    return "@" + text.replace(" ", "\\ ")


def _block_pattern(key: str) -> re.Pattern[str]:
    begin = re.escape(BEGIN.format(key=key)).replace("senate", NAMES)
    end = re.escape(END.format(key=key)).replace("senate", NAMES)
    return re.compile(rf"{begin}\n.*?{end}\n?", re.S)


def _run_git(folder: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    """Run a read-only git query, or return None when git is unavailable or hangs."""
    git = shutil.which("git")
    if git is None:
        return None
    # A repository's own .git/config can make git run commands (core.fsmonitor),
    # so a repo unpacked from an untrusted archive could run code here. Turn it off.
    hardened = ["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]
    try:
        return subprocess.run(  # noqa: S603 - fixed argv, no shell, read-only queries
            [git, *hardened, "-C", str(folder), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _git(folder: Path, *args: str) -> int | None:
    """Exit code of a read-only git query, or None when git is unavailable."""
    result = _run_git(folder, *args)
    return None if result is None else result.returncode


def git_output(folder: Path, *args: str) -> str | None:
    """Stdout of a read-only git query that succeeded, else None."""
    result = _run_git(folder, *args)
    if result is None or result.returncode != 0:
        return None
    return result.stdout.rstrip()  # keep leading spaces: `git status` columns use them


def in_repo(path: Path) -> bool:
    return _git(path.parent, "rev-parse", "--is-inside-work-tree") == 0


def is_tracked(path: Path) -> bool:
    return _git(path.parent, "ls-files", "--error-unmatch", path.name) == 0


def is_ignored(path: Path) -> bool:
    return _git(path.parent, "check-ignore", "-q", path.name) == 0


def add_block(target: Path, key: str, context_file: Path, *, force: bool = False) -> LinkResult:
    """Import `context_file` into a Claude Code memory file."""
    return put_block(target, key, import_line(context_file), force=force)


def strip_markers(text: str) -> str:
    """Remove senate marker lines, so copied content cannot end its own block early."""
    # Anywhere, not just at a line start: the block pattern matches the end
    # marker mid-line too, so an indented or inline copy would still close it.
    return MARKER_TEXT.sub("", text)


def put_block(target: Path, key: str, body: str, *, force: bool = False) -> LinkResult:
    """Write `body` between this key's markers in `target`, adding the block if needed."""
    warnings: list[str] = []
    if target.is_dir():
        raise LinkRefused(f"{target} is a folder. Give the file to edit, such as AGENTS.md.")
    if target.exists() and is_tracked(target) and not force:
        raise LinkRefused(
            f"{target} is tracked by git. The block points at files on your machine and may "
            "hold personal context, so it would break for anyone else and could leak. Use a "
            "personal file (CLAUDE.local.md, or the agent's global file), or pass --force."
        )
    if target.name == "CLAUDE.local.md" and in_repo(target) and not is_ignored(target):
        warnings.append(f"{target.name} is not in .gitignore. Add it so it stays personal.")
    elif target.name != "CLAUDE.local.md" and in_repo(target) and not is_ignored(target):
        warnings.append(f"{target.name} is in a git repository: don't commit this block.")

    block = f"{BEGIN.format(key=key)}\n{strip_markers(body).strip()}\n{END.format(key=key)}\n"
    old = target.read_text(encoding="utf-8") if target.exists() else ""
    pattern = _block_pattern(key)
    if pattern.search(old):
        new = pattern.sub(lambda _: block, old, count=1)
    else:
        separator = (
            "" if not old or old.endswith("\n\n") else ("\n" if old.endswith("\n") else "\n\n")
        )
        new = old + separator + block
    if new == old:
        return LinkResult(target, False, warnings)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new, encoding="utf-8")
    return LinkResult(target, True, warnings)


def has_block(target: Path, key: str) -> bool:
    return target.exists() and bool(_block_pattern(key).search(target.read_text(encoding="utf-8")))


def remove_block(target: Path, key: str) -> bool:
    if not target.exists():
        return False
    old = target.read_text(encoding="utf-8")
    new = _block_pattern(key).sub("", old, count=1)
    if new == old:
        return False
    new = re.sub(r"\n{3,}", "\n\n", new).strip("\n")
    target.write_text(new + "\n" if new else "", encoding="utf-8")
    return True


def linked_keys(target: Path) -> list[str]:
    if not target.exists():
        return []
    return re.findall(rf"<!-- {NAMES}:begin (\S+) ", target.read_text(encoding="utf-8"))
