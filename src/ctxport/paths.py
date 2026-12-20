"""Where ctxport keeps its data, and where Claude Code keeps its own.

ctxport never writes inside Claude Code's directory. It only reads session
transcripts from it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_data_dir


def data_home() -> Path:
    """Root of ctxport's data. `CTXPORT_HOME` overrides the platform default."""
    override = os.environ.get("CTXPORT_HOME")
    if override:
        return Path(override).expanduser()
    return Path(user_data_dir("ctxport", appauthor=False))


def claude_config_dir() -> Path:
    """Claude Code's config directory, honouring `CLAUDE_CONFIG_DIR`."""
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".claude"


@dataclass(frozen=True)
class Layout:
    """Paths inside ctxport's data folder."""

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
