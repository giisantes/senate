from ctxport.models import Conversation, Message
from ctxport.render import fence, render_conversation, render_message_body, select_branch
from ctxport.view import split_frontmatter
from tests.conftest import conversation, message


def test_fence_outlasts_backticks_in_content():
    body = "```python\nx = 1\n```"
    fenced = fence(body, "markdown")
    assert fenced.startswith("````markdown\n")
    assert fenced.endswith("\n````")


def test_branch_selection_follows_current_leaf():
    msgs = [
        Message.model_validate(m)
        for m in [
            message("a", "human", "q", "2026-01-01T00:00:00Z"),
            message("b1", "assistant", "first answer", "2026-01-01T00:01:00Z", "a"),
            message("b2", "assistant", "regenerated", "2026-01-01T00:02:00Z", "a"),
        ]
    ]
    assert [m.uuid for m in select_branch(msgs, "b1")] == ["a", "b1"]
    assert [m.uuid for m in select_branch(msgs, None)] == ["a", "b2"]


def test_branch_selection_without_parents_keeps_order():
    msgs = [Message(uuid="x", sender="human"), Message(uuid="y", sender="assistant")]
    assert select_branch(msgs, None) == msgs


def test_artifacts_files_thinking_and_tools():
    msg = Message.model_validate(
        {
            "sender": "assistant",
            "content": [
                {"type": "thinking", "thinking": "Let me think"},
                {
                    "type": "tool_use",
                    "name": "artifacts",
                    "input": {
                        "command": "create",
                        "id": "app",
                        "title": "Todo app",
                        "type": "application/vnd.ant.react",
                        "content": "export default () => null",
                    },
                },
                {
                    "type": "tool_use",
                    "name": "artifacts",
                    "input": {"command": "update", "id": "app", "old_str": "null", "new_str": "1"},
                },
                {
                    "type": "tool_use",
                    "name": "create_file",
                    "input": {"path": "/out/plan.py", "file_text": "print(1)"},
                },
                {"type": "tool_use", "name": "web_search", "input": {"query": "fts5 bm25"}},
                {"type": "tool_result", "content": "ignored"},
            ],
        }
    )
    body = render_message_body(msg)
    assert "<summary>Thinking</summary>" in body
    assert "**Artifact: Todo app**\n\n```jsx" in body
    assert "Artifact edited: app" in body
    assert "**File created: `/out/plan.py`**\n\n```py" in body
    assert "> Used tool `web_search`: fts5 bm25" in body
    assert "ignored" not in body


def test_legacy_inline_artifacts_and_attachments():
    msg = Message.model_validate(
        {
            "sender": "assistant",
            "text": 'Here:<antThinking>plan</antThinking><antArtifact identifier="s" type='
            '"text/html" title="Page"><p>hi</p></antArtifact>',
            "attachments": [{"file_name": "cv.txt", "extracted_content": "Ghost CV"}],
            "files": [{"file_name": "photo.png"}],
        }
    )
    body = render_message_body(msg)
    assert "**Artifact: Page**\n\n```html\n<p>hi</p>" in body
    assert "<summary>Attachment: cv.txt</summary>" in body
    assert "> File: photo.png" in body
    assert "antArtifact" not in body


def test_full_render_has_parseable_frontmatter():
    raw = conversation(name='Quotes "and": colons')
    markdown, messages = render_conversation(Conversation.model_validate(raw), "Proj")
    fields, body = split_frontmatter(markdown)
    assert fields["title"] == 'Quotes "and": colons'
    assert fields["project"] == "Proj"
    assert fields["messages"] == 2
    assert "## You · 2026-12-10 10:00 UTC" in body
    assert "## Claude · 2026-12-10 10:01 UTC" in body
    assert len(messages) == 2


def test_tied_timestamps_keep_the_whole_branch():
    from ctxport.models import Message
    from ctxport.render import select_branch
    from tests.conftest import message

    at = "2026-12-10T10:00:00Z"
    raw = [message("m1", "human", "q", at), message("m2", "assistant", "a", at, "m1")]
    raw.append(message("m3", "human", "q2", at, "m2"))
    messages = [Message.model_validate(m) for m in raw]
    assert [m.uuid for m in select_branch(messages, None)] == ["m1", "m2", "m3"]
