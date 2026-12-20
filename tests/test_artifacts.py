from pathlib import Path

from senate.artifacts import extension_for, extract_artifacts
from senate.export import read_export
from senate.models import Message
from senate.store import artifact_names, artifacts_dir, import_export
from senate.view import split_frontmatter
from tests.conftest import CHAT_A, conversation, message


def tool(name, **data):
    return {"type": "tool_use", "name": name, "input": data}


def claude(*blocks, text=""):
    return Message.model_validate({"sender": "assistant", "content": list(blocks), "text": text})


def test_edits_replay_to_final_version():
    msgs = [
        claude(
            tool(
                "artifacts",
                command="create",
                id="app",
                title="Todo app",
                type="application/vnd.ant.react",
                content="const n = 1",
            )
        ),
        claude(tool("artifacts", command="update", id="app", old_str="1", new_str="2")),
        claude(tool("artifacts", command="update", id="app", old_str="missing", new_str="x")),
        claude(tool("artifacts", command="update", id="never-created", old_str="a", new_str="b")),
    ]
    [app] = extract_artifacts(msgs)
    assert (app.title, app.extension, app.content) == ("Todo app", "jsx", "const n = 2")
    assert (app.edits, app.failed_edits) == (2, 1)


def test_rewrite_replaces_content_and_type():
    msgs = [
        claude(
            tool(
                "artifacts",
                command="create",
                id="d",
                title="Doc",
                type="text/markdown",
                content="v1",
            )
        ),
        claude(tool("artifacts", command="rewrite", id="d", type="text/html", content="<p>v2</p>")),
    ]
    [doc] = extract_artifacts(msgs)
    assert (doc.extension, doc.content) == ("html", "<p>v2</p>")


def test_created_files_and_str_replace():
    msgs = [
        claude(tool("create_file", path="/home/claude/plan.py", file_text="x = 1\n")),
        claude(tool("str_replace", path="/home/claude/plan.py", old_str="1", new_str="42")),
        claude(tool("create_file", path="/out/Makefile", file_text="all:\n")),
        claude(tool("create_file", path="/out/empty.txt", file_text="   ")),
    ]
    items = extract_artifacts(msgs)
    assert [(i.title, i.extension, i.content) for i in items] == [
        ("plan", "py", "x = 42\n"),
        ("Makefile", "txt", "all:\n"),
    ]


def test_legacy_tags_and_human_messages_ignored():
    legacy = claude(
        text='<antArtifact identifier="s" type="application/vnd.ant.code" '
        'language="python" title="Script">print(1)</antArtifact>'
    )
    human = Message.model_validate(
        {"sender": "human", "content": [tool("create_file", path="/x.py", file_text="no")]}
    )
    [script] = extract_artifacts([legacy, human])
    assert (script.title, script.extension, script.content) == ("Script", "py", "print(1)")


def test_extensions():
    assert extension_for("application/vnd.ant.code", "Rust") == "rs"
    assert extension_for("application/vnd.ant.code", "brainfuck") == "txt"
    assert extension_for("image/svg+xml", "") == "svg"
    assert extension_for("application/vnd.ant.mermaid", "") == "mmd"
    assert extension_for("", "") == "txt"


def test_names_are_safe_and_unique():
    msgs = [
        claude(
            tool(
                "artifacts",
                command="create",
                id="a",
                title="Notes",
                type="text/markdown",
                content="1",
            )
        ),
        claude(
            tool(
                "artifacts",
                command="create",
                id="b",
                title="Notes",
                type="text/markdown",
                content="2",
            )
        ),
        claude(tool("create_file", path="../../../etc/notes.md", file_text="3")),
    ]
    assert artifact_names(extract_artifacts(msgs)) == ["notes.md", "notes-2.md", "notes-3.md"]


def with_artifact(content="print(1)", name="Planning the sqlite index"):
    return conversation(
        name=name,
        messages=[
            message("m1", "human", "write a script", "2026-12-10T10:00:00Z"),
            {
                "uuid": "m2",
                "sender": "assistant",
                "created_at": "2026-12-10T10:01:00Z",
                "parent_message_uuid": "m1",
                "content": [
                    {"type": "text", "text": "Here it is."},
                    tool(
                        "artifacts",
                        command="create",
                        id="s",
                        title="Index script",
                        type="application/vnd.ant.code",
                        language="python",
                        content=content,
                    ),
                ],
            },
        ],
    )


def test_import_writes_artifacts_next_to_chat(layout, index, make_export):
    report = import_export(layout, index, read_export(make_export([with_artifact()])))
    assert report.artifacts_written == 1
    chat = index.get("app", CHAT_A)
    folder = artifacts_dir(Path(chat.path))
    assert (folder / "index-script.py").read_text() == "print(1)\n"
    fields, _ = split_frontmatter(Path(chat.path).read_text(encoding="utf-8"))
    assert fields["artifacts"] == [f"{folder.parent.name}/artifacts/index-script.py"]


def test_reimport_updates_or_moves_artifacts(layout, index, make_export):
    from pathlib import Path

    import_export(layout, index, read_export(make_export([with_artifact()])))
    import_export(
        layout, index, read_export(make_export([with_artifact("print(2)")], name="b.zip"))
    )
    chat = index.get("app", CHAT_A)
    assert (artifacts_dir(Path(chat.path)) / "index-script.py").read_text() == "print(2)\n"
    assert list(layout.trash.rglob("index-script.py"))

    import_export(
        layout,
        index,
        read_export(make_export([with_artifact("print(2)", "Renamed")], name="c.zip")),
    )
    chats = sorted(p.name for p in layout.chats.rglob("*") if p.parent.name == "12")
    assert chats == ["2026-12-10-renamed-11111111", "2026-12-10-renamed-11111111.md"]


def test_unchanged_reimport_skips_artifacts(layout, index, make_export):
    import_export(layout, index, read_export(make_export([with_artifact()])))
    report = import_export(layout, index, read_export(make_export([with_artifact()], name="b.zip")))
    assert (report.chats_unchanged, report.artifacts_written) == (1, 0)
