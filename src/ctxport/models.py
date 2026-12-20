"""Typed views of the official claude.ai data export.

The export format is not documented and changes over time, so every model is
lenient: unknown fields are kept, missing ones get defaults, and only the IDs
we cannot work without are required. A missing ID fails loudly, by design.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

Block = dict[str, Any]

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def parse_time(value: object) -> datetime:
    """Parse the export's ISO timestamps; anything unparsable becomes the epoch."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return EPOCH
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    return EPOCH


Timestamp = Annotated[datetime, BeforeValidator(parse_time)]


def one_line(text: str) -> str:
    """Titles go into Markdown headings: a newline in one could forge a new
    heading (and a fake turn in `ctxport handoff`), so collapse all whitespace."""
    return " ".join(text.split())


class _Lenient(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    @model_validator(mode="before")
    @classmethod
    def _drop_nulls(cls, data: Any) -> Any:
        # The export uses null where we want defaults ("text": null, "files": null).
        if isinstance(data, dict):
            return {key: value for key, value in data.items() if value is not None}
        return data


class Message(_Lenient):
    uuid: str = ""
    sender: str = "unknown"
    text: str = ""
    content: list[Block] = Field(default_factory=list)
    created_at: Timestamp = EPOCH
    attachments: list[Block] = Field(default_factory=list)
    files: list[Block] = Field(default_factory=list)
    parent_message_uuid: str | None = None


class Conversation(_Lenient):
    uuid: str
    name: str = ""
    created_at: Timestamp = EPOCH
    updated_at: Timestamp = EPOCH
    chat_messages: list[Message] = Field(default_factory=list)
    project_uuid: str | None = None
    current_leaf_message_uuid: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _project_from_nested(cls, data: Any) -> Any:
        # Some exports nest the project: {"project": {"uuid": ...}}.
        if isinstance(data, dict) and not data.get("project_uuid"):
            project = data.get("project")
            if isinstance(project, dict) and isinstance(project.get("uuid"), str):
                data = {**data, "project_uuid": project["uuid"]}
        return data

    @property
    def title(self) -> str:
        return one_line(self.name) or "Untitled"


class ProjectDoc(_Lenient):
    uuid: str = ""
    filename: str = Field(default="untitled.md", alias="file_name")
    content: str = ""
    created_at: Timestamp = EPOCH

    @model_validator(mode="before")
    @classmethod
    def _either_name(cls, data: Any) -> Any:
        # Both "filename" and "file_name" appear in the wild.
        if isinstance(data, dict) and "file_name" not in data and "filename" in data:
            data = {**data, "file_name": data["filename"]}
        return data


class Project(_Lenient):
    uuid: str
    name: str = ""
    description: str = ""
    prompt_template: str = ""
    created_at: Timestamp = EPOCH
    updated_at: Timestamp = EPOCH
    docs: list[ProjectDoc] = Field(default_factory=list)

    @property
    def title(self) -> str:
        return one_line(self.name) or "Untitled project"
