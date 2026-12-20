"""Rebuild the final version of each artifact and file Claude made in a chat.

A chat records artifacts as a series of edits: `create`, then any number of
`update` (replace one string) or `rewrite` (replace everything). Files made in
Claude's sandbox work the same way through `create_file` and `str_replace`.
Replaying the edits in order gives what the user last saw.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from senate.models import Message
from senate.render import ATTRIBUTE, LEGACY_ARTIFACT

CODE_EXTENSIONS = {
    "python": "py",
    "javascript": "js",
    "typescript": "ts",
    "jsx": "jsx",
    "tsx": "tsx",
    "rust": "rs",
    "go": "go",
    "java": "java",
    "c": "c",
    "cpp": "cpp",
    "c++": "cpp",
    "csharp": "cs",
    "ruby": "rb",
    "php": "php",
    "swift": "swift",
    "kotlin": "kt",
    "bash": "sh",
    "shell": "sh",
    "sh": "sh",
    "powershell": "ps1",
    "sql": "sql",
    "html": "html",
    "css": "css",
    "json": "json",
    "yaml": "yaml",
    "toml": "toml",
    "markdown": "md",
    "latex": "tex",
    "r": "r",
}

TYPE_EXTENSIONS = {
    "text/html": "html",
    "text/markdown": "md",
    "image/svg+xml": "svg",
    "application/vnd.ant.react": "jsx",
    "application/vnd.ant.mermaid": "mmd",
}


def extension_for(kind: str, language: str) -> str:
    if kind == "application/vnd.ant.code" or (language and kind not in TYPE_EXTENSIONS):
        return CODE_EXTENSIONS.get(language.strip().lower(), "txt")
    return TYPE_EXTENSIONS.get(kind, "txt")


@dataclass
class Artifact:
    """The latest state of one artifact or created file."""

    key: str
    title: str
    extension: str
    content: str
    edits: int = 0
    failed_edits: int = 0


@dataclass
class _Tracker:
    items: dict[str, Artifact] = field(default_factory=dict)

    def artifact(self, data: dict[str, Any]) -> None:
        key = "artifact:" + str(data.get("id") or data.get("identifier") or data.get("title") or "")
        command = str(data.get("command") or "create")
        current = self.items.get(key)
        title = str(
            data.get("title") or (current.title if current else "") or key[9:] or "artifact"
        )
        kind, language = str(data.get("type") or ""), str(data.get("language") or "")
        if command == "update":
            if current is None:
                return
            self._replace(current, str(data.get("old_str", "")), str(data.get("new_str", "")))
            return
        extension = extension_for(kind, language) if kind or language else None
        if current is None:
            self.items[key] = Artifact(key, title, extension or "txt", str(data.get("content", "")))
        else:
            current.content = str(data.get("content", ""))
            current.title = title
            current.extension = extension or current.extension
            current.edits += 1

    def created_file(self, path: str, text: str) -> None:
        key = "file:" + path
        name = Path(path.replace("\\", "/")).name or "file"
        stem, dot, ext = name.rpartition(".")
        if not dot:
            stem, ext = name, "txt"
        current = self.items.get(key)
        if current is None:
            self.items[key] = Artifact(key, stem, ext, text)
        else:
            current.content = text
            current.edits += 1

    def edited_file(self, path: str, old: str, new: str) -> None:
        current = self.items.get("file:" + path)
        if current is not None:
            self._replace(current, old, new)

    @staticmethod
    def _replace(item: Artifact, old: str, new: str) -> None:
        item.edits += 1
        if old and old in item.content:
            item.content = item.content.replace(old, new, 1)
        else:
            item.failed_edits += 1


def extract_artifacts(messages: list[Message]) -> list[Artifact]:
    """Artifacts and files from Claude's messages, in the order they first appeared."""
    tracker = _Tracker()
    for message in messages:
        if message.sender != "assistant":
            continue
        texts = [message.text] if not message.content else []
        for block in message.content:
            kind = block.get("type")
            if kind == "text":
                texts.append(str(block.get("text") or ""))
            elif kind == "tool_use":
                data = block.get("input")
                data = data if isinstance(data, dict) else {}
                name = block.get("name")
                path = str(data.get("path") or "")
                if name == "artifacts":
                    tracker.artifact(data)
                elif name == "create_file" and path and isinstance(data.get("file_text"), str):
                    tracker.created_file(path, data["file_text"])
                elif name == "str_replace" and path:
                    tracker.edited_file(
                        path, str(data.get("old_str", "")), str(data.get("new_str", ""))
                    )
        for text in texts:
            for match in LEGACY_ARTIFACT.finditer(text):
                attrs = dict(ATTRIBUTE.findall(match["attrs"]))
                tracker.artifact({**attrs, "command": "create", "content": match["body"].strip()})
    return [item for item in tracker.items.values() if item.content.strip()]
