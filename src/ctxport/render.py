"""Turn an exported conversation into one readable Markdown file."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from ctxport.models import Block, Conversation, Message

ARTIFACT_LANGUAGE = {
    "text/html": "html",
    "text/markdown": "markdown",
    "image/svg+xml": "svg",
    "application/vnd.ant.react": "jsx",
    "application/vnd.ant.mermaid": "mermaid",
}

# Older exports carry artifacts inline in the message text.
LEGACY_ARTIFACT = re.compile(r"<antArtifact\s+(?P<attrs>[^>]*)>(?P<body>.*?)</antArtifact>", re.S)
LEGACY_THINKING = re.compile(r"<antThinking>(?P<body>.*?)</antThinking>", re.S)
ATTRIBUTE = re.compile(r'(\w+)="([^"]*)"')
BACKTICK_RUN = re.compile(r"`+")


def fence(body: str, language: str = "") -> str:
    """A code fence that cannot be closed early by backticks inside `body`."""
    longest = max((len(run) for run in BACKTICK_RUN.findall(body)), default=0)
    ticks = "`" * max(3, longest + 1)
    return f"{ticks}{language}\n{body.rstrip()}\n{ticks}"


def details(summary: str, body: str) -> str:
    return f"<details>\n<summary>{summary}</summary>\n\n{body.strip()}\n\n</details>"


def utc_stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _newest_leaf(messages: list[Message]) -> Message:
    """The newest message that nothing replies to; on a tie, the one listed last.

    Preferring leaves matters when timestamps tie: the newest message by time
    alone could then be an early one, and the walk back would drop the rest.
    """
    parents = {m.parent_message_uuid for m in messages if m.parent_message_uuid}
    leaves = [m for m in messages if m.uuid not in parents] or messages
    order = {id(m): n for n, m in enumerate(messages)}
    return max(leaves, key=lambda m: (m.created_at, order[id(m)]))


def select_branch(messages: list[Message], leaf_uuid: str | None) -> list[Message]:
    """Keep the branch the user last saw when a chat was edited or regenerated.

    Exports may hold every branch, linked by `parent_message_uuid`. Walk back
    from the current leaf (or the newest message) to the root. Without parent
    links, the export order is already the conversation.
    """
    by_uuid = {message.uuid: message for message in messages if message.uuid}
    if not by_uuid or not any(m.parent_message_uuid in by_uuid for m in messages):
        return messages
    leaf = by_uuid.get(leaf_uuid or "") or _newest_leaf(messages)
    path: list[Message] = []
    seen: set[str] = set()
    current: Message | None = leaf
    while current is not None and current.uuid not in seen:
        seen.add(current.uuid)
        path.append(current)
        current = by_uuid.get(current.parent_message_uuid or "")
    path.reverse()
    return path


def _artifact_block(data: dict[str, Any]) -> str:
    command = data.get("command", "create")
    title = data.get("title") or data.get("id") or "artifact"
    if command == "update":
        old, new = str(data.get("old_str", "")), str(data.get("new_str", ""))
        return details(f"Artifact edited: {title}", fence(f"- {old}\n+ {new}", "diff"))
    kind = str(data.get("type", ""))
    language = str(data.get("language") or ARTIFACT_LANGUAGE.get(kind, ""))
    label = "Artifact rewritten" if command == "rewrite" else "Artifact"
    return f"**{label}: {title}**\n\n{fence(str(data.get('content', '')), language)}"


def _tool_use(block: Block) -> str:
    name = str(block.get("name", "tool"))
    data = block.get("input")
    data = data if isinstance(data, dict) else {}
    if name == "artifacts":
        return _artifact_block(data)
    if name == "create_file" and data.get("file_text"):
        path = str(data.get("path", "file"))
        suffix = path.rsplit(".", 1)[-1] if "." in path else ""
        return f"**File created: `{path}`**\n\n{fence(str(data['file_text']), suffix)}"
    for key in ("query", "url", "path", "command"):
        if isinstance(data.get(key), str):
            return f"> Used tool `{name}`: {data[key]}"
    return f"> Used tool `{name}`"


def _legacy_text(text: str) -> str:
    def artifact(match: re.Match[str]) -> str:
        attrs = dict(ATTRIBUTE.findall(match["attrs"]))
        return "\n" + _artifact_block({**attrs, "content": match["body"].strip()}) + "\n"

    text = LEGACY_THINKING.sub(lambda m: details("Thinking", m["body"]), text)
    return LEGACY_ARTIFACT.sub(artifact, text)


def _attachments(message: Message) -> list[str]:
    parts: list[str] = []
    for item in message.attachments:
        name = str(item.get("file_name") or "attachment")
        extracted = item.get("extracted_content")
        if isinstance(extracted, str) and extracted.strip():
            parts.append(details(f"Attachment: {name}", fence(extracted)))
        else:
            parts.append(f"> Attachment: {name}")
    for item in message.files:
        name = str(item.get("file_name") or item.get("file_uuid") or "file")
        parts.append(f"> File: {name}")
    return parts


def render_message_body(message: Message) -> str:
    parts = _attachments(message)
    if message.content:
        for block in message.content:
            kind = block.get("type")
            if kind == "text" and block.get("text"):
                parts.append(_legacy_text(str(block["text"])).strip())
            elif kind == "thinking" and block.get("thinking"):
                parts.append(details("Thinking", str(block["thinking"])))
            elif kind == "tool_use":
                parts.append(_tool_use(block))
    elif message.text:
        parts.append(_legacy_text(message.text).strip())
    return "\n\n".join(part for part in parts if part)


def speaker(sender: str) -> str:
    return {"human": "You", "assistant": "Claude"}.get(sender, sender.capitalize() or "Unknown")


def frontmatter(fields: dict[str, Any]) -> str:
    """YAML frontmatter. Values are written as JSON, which is valid YAML."""
    lines = ["---"]
    for key, value in fields.items():
        if value is None or value == "" or value == []:
            continue
        if isinstance(value, datetime):
            value = value.astimezone(UTC).isoformat()
        lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
    lines.append("---")
    return "\n".join(lines)


def branch(conversation: Conversation) -> list[Message]:
    return select_branch(conversation.chat_messages, conversation.current_leaf_message_uuid)


def render_conversation(
    conversation: Conversation,
    project_name: str | None = None,
    artifact_files: list[str] | None = None,
) -> tuple[str, list[Message]]:
    """Markdown for one chat, plus the messages on the branch that was rendered."""
    messages = branch(conversation)
    extra = conversation.model_extra or {}
    head = frontmatter(
        {
            "uuid": conversation.uuid,
            "title": conversation.title,
            "created": conversation.created_at,
            "updated": conversation.updated_at,
            "project": project_name,
            "project_uuid": conversation.project_uuid,
            "model": extra.get("model") if isinstance(extra.get("model"), str) else None,
            "messages": len(messages),
            "artifacts": artifact_files or None,
            "source": "claude.ai export",
            "url": f"https://claude.ai/chat/{conversation.uuid}",
        }
    )
    sections = [head, "", f"# {conversation.title}"]
    for message in messages:
        body = render_message_body(message)
        if not body:
            continue
        sections += ["", f"## {speaker(message.sender)} · {utc_stamp(message.created_at)}", ""]
        sections.append(body)
    return "\n".join(sections).rstrip() + "\n", messages
