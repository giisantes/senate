"""Where senate keeps its data, and where Claude Code keeps its own.

senate never writes inside Claude Code's directory. It only reads session
transcripts from it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_data_dir


def data_home() -> Path:
    """Root of Senate's data.

    `SENATE_HOME` overrides the platform default. `CTXPORT_HOME`, from before the
    rename, still works when `SENATE_HOME` is not set.
    """
    override = os.environ.get("SENATE_HOME") or os.environ.get("CTXPORT_HOME")
    if override:
        return Path(override).expanduser()
    return adopt_legacy_home(
        Path(user_data_dir("senate", appauthor=False)),
        Path(user_data_dir("ctxport", appauthor=False)),
    )


def adopt_legacy_home(new: Path, old: Path) -> Path:
    """Move a pre-rename data folder to its new place, and leave a link behind.

    Agent files and the index hold absolute paths into the old folder, so the
    old path must keep working: a symlink from old to new does that. Where a
    symlink can't be made (some Windows setups), the folder stays where it is
    and Senate uses it there.
    """
    if new.exists() or old.is_symlink() or not old.is_dir():
        return new
    try:
        new.parent.mkdir(parents=True, exist_ok=True)
        old.rename(new)
    except OSError:
        return old
    try:
        old.symlink_to(new, target_is_directory=True)
    except OSError:
        new.rename(old)  # Put it back: the old paths must keep working.
        return old
    return new


def claude_config_dir() -> Path:
    """Claude Code's config directory, honouring `CLAUDE_CONFIG_DIR`."""
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".claude"


@dataclass(frozen=True)
class Layout:
    """Paths inside senate's data folder."""

    root: Path

    @property
    def index_db(self) -> Path:
        return self.root / "index.sqlite"

    @property
    def chats(self) -> Path:
        return self.root / "chats"

    @property
    def projects(self) -> Path:
        return self.root / "projects"

    @property
    def chatgpt(self) -> Path:
        return self.root / "chatgpt"

    @property
    def council(self) -> Path:
        return self.root / "council"

    @property
    def trash(self) -> Path:
        return self.root / ".trash"

    def ensure(self) -> None:
        for path in (self.root, self.chats, self.projects):
            path.mkdir(parents=True, exist_ok=True)
        # Chats are personal: keep the folder private to the user on POSIX.
        if os.name == "posix":
            self.root.chmod(0o700)


def default_layout() -> Layout:
    return Layout(data_home())
