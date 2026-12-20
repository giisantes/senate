"""Index Claude Code's local session transcripts, read-only.

Transcripts live in `~/.claude/projects/<folder>/<session-id>.jsonl`, one JSON
object per line. ctxport never writes there. It keeps a Markdown copy of the
conversation text (no tool output) under its own data folder, so sessions stay
searchable after Claude Code's transcript cleanup removes the originals.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ctxport.index import Document, Index
from ctxport.models import EPOCH, one_line, parse_time
from ctxport.paths import Layout
from ctxport.render import frontmatter, utc_stamp
from ctxport.store import atomic_write, slugify

NOISE = re.compile(
    r"<(system-reminder|command-name|command-message|command-args|local-command-stdout"
    r"|local-command-stderr|local-command-caveat)>.*?</\1>",
    re.S,
)


@dataclass
class Turn:
    role: str
    at: datetime
    text: str


@dataclass
class Session:
    session_id: str
    cwd: str = ""
    summary: str = ""
    turns: list[Turn] = field(default_factory=list)

    @property
    def created(self) -> datetime:
        return min((turn.at for turn in self.turns), default=EPOCH)

    @property
    def updated(self) -> datetime:
        return max((turn.at for turn in self.turns), default=EPOCH)

    @property
    def project(self) -> str:
        return self.cwd

    @property
    def title(self) -> str:
        if self.summary:
            return one_line(self.summary)
        for turn in self.turns:
            if turn.role == "user":
                first = turn.text.strip().splitlines()[0]
                return first[:80] + ("…" if len(first) > 80 else "")
        return "Claude Code session"


def _text_of(content: Any) -> str:
    """Conversation text only: tool calls, tool results and images are dropped."""
    if isinstance(content, str):
        parts = [content]
    elif isinstance(content, list):
        parts = [
            str(block.get("text", ""))
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        ]
    else:
        return ""
    return NOISE.sub("", "\n\n".join(parts)).strip()


def parse_session(path: Path) -> Session:
    session = Session(session_id=path.stem)
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue  # A transcript being written can end mid-line.
            if not isinstance(entry, dict):
                continue
            kind = entry.get("type")
            if kind == "summary" and isinstance(entry.get("summary"), str):
                session.summary = entry["summary"].strip()
                continue
            if kind not in ("user", "assistant") or entry.get("isMeta"):
                continue
            if entry.get("isSidechain"):
                continue
            if not session.cwd and isinstance(entry.get("cwd"), str):
                session.cwd = entry["cwd"]
            message = entry.get("message")
            text = _text_of(message.get("content") if isinstance(message, dict) else None)
            if text:
                session.turns.append(Turn(kind, parse_time(entry.get("timestamp")), text))
    return session


def render_session(session: Session) -> str:
    head = frontmatter(
        {
            "session_id": session.session_id,
            "title": session.title,
            "created": session.created,
            "updated": session.updated,
            "project": session.cwd,
            "turns": len(session.turns),
            "source": "Claude Code",
            "resume": f"claude --resume {session.session_id}",
        }
    )
    lines = [head, "", f"# {session.title}"]
    for turn in session.turns:
        who = "You" if turn.role == "user" else "Claude"
        lines += ["", f"## {who} · {utc_stamp(turn.at)}", "", turn.text]
    return "\n".join(lines).rstrip() + "\n"


def transcripts(claude_dir: Path) -> Iterator[Path]:
    """Top-level session files only: subagent transcripts are covered by their parent."""
    projects = claude_dir / "projects"
    if not projects.is_dir():
        return
    for folder in sorted(p for p in projects.iterdir() if p.is_dir()):
        for path in sorted(folder.glob("*.jsonl")):
            if not path.name.startswith("agent-"):
                yield path


@dataclass
class CodeReport:
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    empty: int = 0


def copy_path(layout: Layout, session: Session) -> Path:
    project = slugify(Path(session.cwd).name if session.cwd else "", "no-project")
    day = session.created.astimezone(UTC)
    return layout.root / "code" / project / f"{day:%Y-%m-%d}-{session.session_id[:8]}.md"


def index_sessions(layout: Layout, index: Index, claude_dir: Path) -> CodeReport:
    """Refresh changed transcripts. Fast when nothing changed: it only stats files."""
    report = CodeReport()
    layout.ensure()
    with index.transaction():
        for path in transcripts(claude_dir):
            stat = path.stat()
            fingerprint = f"{stat.st_size}:{stat.st_mtime_ns}"
            known = index.get("code", path.stem)
            if known and known.fingerprint == fingerprint:
                report.unchanged += 1
                continue
            session = parse_session(path)
            if not session.turns:
                report.empty += 1
                continue
            markdown = render_session(session)
            target = copy_path(layout, session)
            if known and Path(known.path) != target:
                Path(known.path).unlink(missing_ok=True)
            atomic_write(target, markdown)
            index.upsert(
                Document(
                    source="code",
                    ext_id=session.session_id,
                    title=session.title,
                    project=session.project,
                    created=session.created.astimezone(UTC).isoformat(),
                    updated=session.updated.astimezone(UTC).isoformat(),
                    path=str(target),
                    fingerprint=fingerprint,
                ),
                "\n\n".join(turn.text for turn in session.turns),
            )
            if known:
                report.updated += 1
            else:
                report.new += 1
    return report
