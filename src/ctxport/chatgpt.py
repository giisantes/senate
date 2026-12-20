"""Read ChatGPT's official data export (Settings > Data controls > Export data).

Like the claude.ai export, the format is undocumented, so the models are lenient
and a bad record is skipped and reported rather than failing the import.

A ChatGPT conversation is a tree, not a list: `mapping` holds every message
node (edits and regenerations make branches) and `current_node` points at the
leaf the user last saw. ctxport keeps that branch only.

Recent exports split conversations across `conversations-000.json`,
`conversations-001.json` and so on; older ones have one `conversations.json`.
Both are read. As with the claude.ai export, zip members are read in memory, so
nothing is extracted to disk.
"""

from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from pydantic import Field, ValidationError, field_validator

from ctxport.export import MAX_MEMBER_BYTES, ExportError
from ctxport.index import Document, Index
from ctxport.models import EPOCH, _Lenient, one_line
from ctxport.paths import Layout
from ctxport.render import details, fence, frontmatter, utc_stamp
from ctxport.store import atomic_write, index_text, move_to_trash, sha256, slugify

CONVERSATION_FILE = re.compile(r"^conversations(-\d+)?\.json$")
# Peek this much of a conversations file to tell the two exports apart.
SNIFF_BYTES = 256 * 1024
SPEAKERS = {"user": "You", "assistant": "ChatGPT"}
MAPPING_KEY = re.compile(r'"mapping"\s*:')
CLAUDE_KEY = re.compile(r'"chat_messages"\s*:')


def epoch_time(value: object) -> datetime:
    """ChatGPT stores Unix seconds as floats; missing or bad values become the epoch."""
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        try:
            return datetime.fromtimestamp(value, UTC)
        except (OverflowError, OSError, ValueError):
            return EPOCH
    return EPOCH


class GPTMessage(_Lenient):
    id: str = ""
    author: dict[str, Any] = Field(default_factory=dict)
    create_time: datetime = EPOCH
    content: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)

    _time = field_validator("create_time", mode="before")(epoch_time)

    @property
    def role(self) -> str:
        return str(self.author.get("role") or "unknown")

    @property
    def hidden(self) -> bool:
        return bool(self.metadata.get("is_visually_hidden_from_conversation"))


class GPTNode(_Lenient):
    id: str = ""
    message: GPTMessage | None = None
    parent: str | None = None
    children: list[str] = Field(default_factory=list)


class GPTConversation(_Lenient):
    id: str = Field(alias="conversation_id")
    title: str = ""
    create_time: datetime = EPOCH
    update_time: datetime = EPOCH
    mapping: dict[str, GPTNode] = Field(default_factory=dict)
    current_node: str | None = None
    default_model_slug: str | None = None

    _times = field_validator("create_time", "update_time", mode="before")(epoch_time)

    @field_validator("id", mode="before")
    @classmethod
    def _required(cls, value: object) -> object:
        # An empty ID cannot name a file or be found again: fail this record.
        if value is None or value == "":
            raise ValueError("conversation has no ID")
        return str(value) if isinstance(value, int) else value

    @field_validator("mapping", mode="before")
    @classmethod
    def _usable_nodes(cls, value: object) -> object:
        """Drop malformed nodes instead of failing the whole conversation."""
        if not isinstance(value, dict):
            return value
        return {key: node for key, node in value.items() if isinstance(node, dict)}

    @classmethod
    def from_raw(cls, data: Any) -> GPTConversation:
        """Older exports call the ID `id`, newer ones `conversation_id`; take either."""
        if isinstance(data, dict) and not data.get("conversation_id") and data.get("id"):
            data = {**data, "conversation_id": data["id"]}
        return cls.model_validate(data)

    @property
    def name(self) -> str:
        return one_line(self.title) or "Untitled"


@dataclass
class ChatGPTExport:
    conversations: list[GPTConversation] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    # IDs of records that failed to parse: still in the export, so never pruned.
    skipped_ids: set[str] = field(default_factory=set)


@dataclass
class ChatGPTReport:
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    missing: list[str] = field(default_factory=list)
    trashed: int = 0
    skipped: list[str] = field(default_factory=list)


# Reading ----------------------------------------------------------------------


def _conversation_files(folder: Path) -> list[Path]:
    """The folder itself, or one level down (an unzipped export's own folder)."""
    found = [*folder.glob("conversations*.json"), *folder.glob("*/conversations*.json")]
    return sorted(path for path in found if CONVERSATION_FILE.match(path.name))


def _sniff(text: str) -> bool:
    """True when the start of a conversations file looks like ChatGPT's format."""
    # Match keys (followed by a colon), not string values: a claude.ai chat
    # can be called "mapping".
    mapping, claude = MAPPING_KEY.search(text), CLAUDE_KEY.search(text)
    return mapping is not None and (claude is None or mapping.start() < claude.start())


def is_chatgpt_export(path: Path) -> bool:
    """Cheap format check: reads at most the first 256 KiB of one file."""
    path = path.expanduser()
    try:
        if path.is_dir():
            files = _conversation_files(path)
            if not files:
                return False
            with files[0].open(encoding="utf-8", errors="replace") as handle:
                return _sniff(handle.read(SNIFF_BYTES))
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                for info in archive.infolist():
                    if CONVERSATION_FILE.match(PurePosixPath(info.filename).name):
                        with archive.open(info) as handle:
                            return _sniff(handle.read(SNIFF_BYTES).decode("utf-8", "replace"))
            return False
        if path.is_file() and path.suffix == ".json":
            with path.open(encoding="utf-8", errors="replace") as handle:
                return _sniff(handle.read(SNIFF_BYTES))
    except (OSError, zipfile.BadZipFile):
        return False
    return False


def _raw_items(path: Path) -> tuple[list[Any], int]:
    """Every conversation object across all the conversations files, and the file count."""
    chunks: list[Any] = []
    if path.is_dir():
        for file in _conversation_files(path):
            with file.open(encoding="utf-8") as handle:
                chunks.append(json.load(handle))
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            members = sorted(
                (info for info in archive.infolist() if not info.is_dir()),
                key=lambda info: info.filename,
            )
            for info in members:
                if not CONVERSATION_FILE.match(PurePosixPath(info.filename).name):
                    continue
                if info.file_size > MAX_MEMBER_BYTES:
                    raise ExportError(f"{info.filename} is too large to be a real export.")
                with archive.open(info) as handle:
                    chunks.append(json.load(handle))
    else:
        with path.open(encoding="utf-8") as handle:
            chunks.append(json.load(handle))
    items: list[Any] = []
    for chunk in chunks:
        if isinstance(chunk, list):
            items.extend(chunk)
        elif isinstance(chunk, dict):
            items.append(chunk)
        else:
            raise ExportError(f"A conversations file holds {type(chunk).__name__}, not a list.")
    return items, len(chunks)


def read_chatgpt_export(path: Path) -> ChatGPTExport:
    """Load every conversation from a ChatGPT export (.zip, folder or .json)."""
    path = path.expanduser()
    if not path.exists():
        raise ExportError(f"{path} does not exist.")
    try:
        raw, files = _raw_items(path)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ExportError(f"Invalid JSON in {path}: {exc}") from exc
    except zipfile.BadZipFile as exc:
        raise ExportError(f"{path} is not a valid zip file.") from exc
    if not files:
        raise ExportError(f"No conversations file found in {path}.")
    data = ChatGPTExport()
    for item in raw:
        try:
            data.conversations.append(GPTConversation.from_raw(item))
        except ValidationError as exc:
            ident = (
                (item.get("conversation_id") or item.get("id") or "?")
                if isinstance(item, dict)
                else "?"
            )
            first = exc.errors()[0]
            where = ".".join(str(part) for part in first["loc"]) or "record"
            data.skipped.append(f"ChatGPT conversation {ident}: {where}: {first['msg']}")
            if ident != "?":
                data.skipped_ids.add(str(ident))
    return data


# Rendering --------------------------------------------------------------------


def visible_branch(conversation: GPTConversation) -> list[GPTMessage]:
    """User and assistant messages on the branch the user last saw, oldest first."""
    nodes = conversation.mapping
    leaf = conversation.current_node if conversation.current_node in nodes else None
    if leaf is None:
        # No usable pointer: take the newest leaf; on a tie, the one listed last.
        leaves = [
            (node.message.create_time, order, node.id)
            for order, node in enumerate(nodes.values())
            if node.message is not None and not node.children
        ]
        if not leaves:
            return []
        leaf = max(leaves)[2]
    path: list[GPTMessage] = []
    seen: set[str] = set()
    current = nodes.get(leaf or "")
    while current is not None and current.id not in seen:
        seen.add(current.id)
        message = current.message
        if message and message.role in SPEAKERS and not message.hidden:
            path.append(message)
        current = nodes.get(current.parent or "")
    path.reverse()
    return path


def _part_text(part: Any) -> str:
    if isinstance(part, str):
        return part
    if isinstance(part, dict):
        kind = str(part.get("content_type", ""))
        if "image" in kind:
            return "> Image"
        if isinstance(part.get("text"), str):
            return str(part["text"])
    return ""


def render_body(message: GPTMessage) -> str:
    """Readable text for one message. Tool output and browsing internals are dropped."""
    content = message.content
    kind = content.get("content_type")
    if kind in ("text", "multimodal_text"):
        parts = content.get("parts")
        texts = [_part_text(part) for part in parts] if isinstance(parts, list) else []
        return "\n\n".join(text.strip() for text in texts if text.strip())
    if kind == "code" and isinstance(content.get("text"), str):
        return fence(content["text"], str(content.get("language") or ""))
    if kind == "thoughts" and isinstance(content.get("thoughts"), list):
        notes = [
            str(item.get("content") or item.get("summary") or "")
            for item in content["thoughts"]
            if isinstance(item, dict)
        ]
        joined = "\n\n".join(note.strip() for note in notes if note.strip())
        return details("Thinking", joined) if joined else ""
    return ""


def render_chatgpt(conversation: GPTConversation) -> tuple[str, list[tuple[GPTMessage, str]]]:
    """Markdown for one conversation, plus (message, body) pairs that were rendered."""
    rendered = [(message, render_body(message)) for message in visible_branch(conversation)]
    rendered = [(message, body) for message, body in rendered if body]
    head = frontmatter(
        {
            "id": conversation.id,
            "title": conversation.name,
            "created": conversation.create_time,
            "updated": conversation.update_time,
            "model": conversation.default_model_slug,
            "messages": len(rendered),
            "source": "ChatGPT export",
            "url": f"https://chatgpt.com/c/{conversation.id}",
        }
    )
    sections = [head, "", f"# {conversation.name}"]
    for message, body in rendered:
        stamp = utc_stamp(message.create_time)
        sections += ["", f"## {SPEAKERS[message.role]} · {stamp}", "", body]
    return "\n".join(sections).rstrip() + "\n", rendered


# Storing ----------------------------------------------------------------------


def chatgpt_path(layout: Layout, conversation: GPTConversation) -> Path:
    created = conversation.create_time.astimezone(UTC)
    # The ID comes from the export too, so it is slugified like the title.
    short_id = slugify(conversation.id, "id")[:8]
    name = f"{created:%Y-%m-%d}-{slugify(conversation.name, 'chat')}-{short_id}.md"
    return layout.chatgpt / f"{created:%Y}" / f"{created:%m}" / name


def import_chatgpt(
    layout: Layout, index: Index, data: ChatGPTExport, *, prune: bool = False
) -> ChatGPTReport:
    """Write changed conversations as Markdown and index them under `chatgpt`."""
    layout.ensure()
    report = ChatGPTReport(skipped=list(data.skipped))
    seen: set[str] = set(data.skipped_ids)
    with index.transaction():
        for conversation in data.conversations:
            seen.add(conversation.id)
            target = chatgpt_path(layout, conversation)
            markdown, rendered = render_chatgpt(conversation)
            fingerprint = sha256(markdown)
            known = index.get("chatgpt", conversation.id)
            same_place = known is not None and Path(known.path) == target
            if same_place and known and known.fingerprint == fingerprint and target.exists():
                report.unchanged += 1
                continue
            if known and Path(known.path) != target:
                Path(known.path).unlink(missing_ok=True)
            atomic_write(target, markdown)
            index.upsert(
                Document(
                    source="chatgpt",
                    ext_id=conversation.id,
                    title=conversation.name,
                    project="",
                    created=conversation.create_time.isoformat(),
                    updated=conversation.update_time.isoformat(),
                    path=str(target),
                    fingerprint=fingerprint,
                ),
                index_text("\n\n".join(body for _, body in rendered)),
            )
            if known:
                report.updated += 1
            else:
                report.new += 1

        missing = sorted(index.ids("chatgpt") - seen)
        if prune:
            for ext_id in missing:
                document = index.get("chatgpt", ext_id)
                if document:
                    move_to_trash(layout, Path(document.path))
                index.remove("chatgpt", ext_id)
            report.trashed = len(missing)
        else:
            report.missing = missing
    return report
