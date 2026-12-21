"""Commands that fill and read the archive: import, index, search, view, and so on."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.markup import escape
from rich.table import Table

from senate import memory, skill
from senate.agents import refresh_copies
from senate.chatgpt import import_chatgpt, is_chatgpt_export, read_chatgpt_export
from senate.claude_code import index_sessions
from senate.commands._shared import (
    SOURCE_LABELS,
    SourceChoice,
    err,
    open_archive,
    out,
    parse_date,
    report_refresh,
)
from senate.export import read_export
from senate.index import MARK_OFF, MARK_ON, Document, Index, LookupFailed
from senate.paths import Layout, claude_config_dir
from senate.store import artifacts_dir, import_export
from senate.view import show, strip_controls


def import_cmd(
    export: Annotated[
        Path,
        typer.Argument(help="A claude.ai or ChatGPT export: the .zip, its folder, or its JSON."),
    ],
    prune: Annotated[
        bool, typer.Option(help="Move chats missing from this export to the trash folder.")
    ] = False,
) -> None:
    """Import an official data export from claude.ai or ChatGPT (detected automatically)."""
    layout, index = open_archive()
    if is_chatgpt_export(export):
        _import_chatgpt(layout, index, export, prune=prune)
    else:
        _import_claude(layout, index, export, prune=prune)
    _refresh(layout)
    out.print(f"[dim]Archive: {layout.root}[/]")


def _import_claude(layout: Layout, index: Index, export: Path, *, prune: bool) -> None:
    data = read_export(export)
    with out.status("Writing Markdown and updating the index…"):
        report = import_export(layout, index, data, prune=prune)
    out.print(
        f"Chats: [green]{report.chats_new} new[/], [yellow]{report.chats_updated} updated[/], "
        f"{report.chats_unchanged} unchanged."
    )
    if report.artifacts_written:
        out.print(f"Artifacts and files saved: {report.artifacts_written}.")
    if report.has_projects_file:
        out.print(
            f"Projects: [green]{report.projects_new} new[/], "
            f"[yellow]{report.projects_updated} updated[/], {report.projects_unchanged} unchanged."
        )
    else:
        out.print("[dim]This export has no projects.json, so no projects were imported.[/]")
    _report_missing(report.chats_trashed, report.chats_missing)
    for problem in report.skipped:
        err.print(f"[yellow]Skipped[/] {problem}")


def _import_chatgpt(layout: Layout, index: Index, export: Path, *, prune: bool) -> None:
    data = read_chatgpt_export(export)
    with out.status("Writing Markdown and updating the index…"):
        report = import_chatgpt(layout, index, data, prune=prune)
    out.print(
        f"ChatGPT chats: [green]{report.new} new[/], [yellow]{report.updated} updated[/], "
        f"{report.unchanged} unchanged."
    )
    _report_missing(report.trashed, report.missing)
    for problem in report.skipped:
        err.print(f"[yellow]Skipped[/] {problem}")


def _report_missing(trashed: int, missing: list[str]) -> None:
    if trashed:
        out.print(f"Moved {trashed} chats missing from this export to the trash.")
    elif missing:
        out.print(
            f"[dim]{len(missing)} archived chats are not in this export. "
            "They were kept; use --prune to move them to the trash.[/]"
        )


def _refresh(layout: Layout) -> None:
    """Keep copied context (for agents without imports) in step with the archive."""
    report_refresh(refresh_copies(layout))


def index_cmd(
    claude_dir: Annotated[
        Path | None, typer.Option(help="Claude Code's config folder. Default: ~/.claude.")
    ] = None,
) -> None:
    """Index local Claude Code sessions (only changed transcripts are re-read)."""
    layout, index = open_archive()
    report = index_sessions(layout, index, claude_dir or claude_config_dir())
    out.print(
        f"Claude Code sessions: [green]{report.new} new[/], [yellow]{report.updated} updated[/], "
        f"{report.unchanged} unchanged."
    )


def search(
    words: Annotated[list[str], typer.Argument(help="Words that must all appear.")],
    source: Annotated[
        SourceChoice,
        typer.Option(help="app = claude.ai, code = Claude Code, chatgpt = ChatGPT."),
    ] = SourceChoice.all,
    project: Annotated[
        str | None, typer.Option(help="Project name or folder path contains this.")
    ] = None,
    since: Annotated[str | None, typer.Option(help="Last active on or after: date or 7d.")] = None,
    until: Annotated[str | None, typer.Option(help="Last active on or before this date.")] = None,
    limit: Annotated[int, typer.Option(min=1, max=500)] = 20,
    as_json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
    refresh: Annotated[
        bool, typer.Option(help="Re-index changed Claude Code sessions first.")
    ] = True,
) -> None:
    """Full-text search across everything in the archive."""
    layout, index = open_archive()
    if refresh and source in (SourceChoice.all, SourceChoice.code):
        index_sessions(layout, index, claude_config_dir())
    hits = index.search(
        " ".join(words),
        source=source.as_source(),
        project=project,
        since=parse_date(since),
        until=parse_date(until, end=True),
        limit=limit,
    )
    if as_json:
        _write_json(
            [
                {
                    **_document_json(hit.document),
                    "snippet": hit.snippet.replace(MARK_ON, "").replace(MARK_OFF, ""),
                }
                for hit in hits
            ]
        )
        return
    if not hits:
        out.print("No matches.")
        return
    table = Table(show_lines=True, expand=True)
    table.add_column("ID", style="bold", no_wrap=True)
    table.add_column("When", no_wrap=True)
    table.add_column("Where", no_wrap=True)
    table.add_column("Title and match", ratio=1)
    for hit in hits:
        doc = hit.document
        where = SOURCE_LABELS.get(doc.source, doc.source)
        project_name = Path(doc.project).name if doc.source == "code" else doc.project
        if project_name:
            where += f"\n[dim]{escape(project_name)}[/]"
        snippet = (
            escape(strip_controls(hit.snippet))
            .replace(MARK_ON, "[bold yellow]")
            .replace(MARK_OFF, "[/]")
        )
        table.add_row(
            doc.ext_id[:8],
            doc.updated[:10],
            where,
            f"[bold]{escape(strip_controls(doc.title))}[/]\n{snippet}",
        )
    out.print(table)
    out.print("[dim]Open one with `senate view <ID>`, or carry it on with `senate handoff`.[/]")


JSON_HELP = "Machine-readable output, for scripts and plugins."


def _write_json(value: object) -> None:
    sys.stdout.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _document_json(document: Document) -> dict[str, str]:
    """The fields every JSON listing shares, so scripts can rely on one shape."""
    return {
        "id": document.ext_id,
        "source": document.source,
        "title": document.title,
        "project": document.project,
        "created": document.created,
        "updated": document.updated,
        "path": document.path,
    }


def view(
    ident: Annotated[str, typer.Argument(metavar="ID", help="A chat or session ID, or its start.")],
    raw: Annotated[bool, typer.Option(help="Print the Markdown file as it is.")] = False,
    pager: Annotated[bool, typer.Option(help="Page long output.")] = True,
    as_json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """Show one archived chat or session."""
    _, index = open_archive()
    document = index.find(ident)
    markdown = Path(document.path).read_text(encoding="utf-8")
    if as_json:
        _write_json({**_document_json(document), "markdown": markdown})
        return
    if not sys.stdout.isatty():
        sys.stdout.write(markdown)  # Piped to a file or another program: exact bytes.
        return
    if raw:
        sys.stdout.write(strip_controls(markdown))
        return
    show(markdown, out, pager=pager)


def artifacts(
    ident: Annotated[str, typer.Argument(metavar="ID", help="A claude.ai chat ID, or its start.")],
    as_json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """List the artifacts and files saved from one claude.ai chat."""
    _, index = open_archive()
    document = index.find(ident)
    if document.source != "app":
        raise LookupFailed("Artifacts are saved for claude.ai chats only.")
    folder = artifacts_dir(Path(document.path))
    files = sorted(folder.iterdir()) if folder.is_dir() else []
    if as_json:
        _write_json(
            {
                **_document_json(document),
                "files": [
                    {"name": path.name, "path": str(path), "bytes": path.stat().st_size}
                    for path in files
                ],
            }
        )
        return
    if not files:
        out.print(f"No artifacts in [bold]{escape(document.title)}[/].")
        return
    out.print(f"[bold]{escape(document.title)}[/] · {len(files)} saved:")
    for path in files:
        out.print(f"{escape(str(path))}  [dim]({path.stat().st_size:,} bytes)[/]")


def projects(
    as_json: Annotated[bool, typer.Option("--json", help=JSON_HELP)] = False,
) -> None:
    """List imported claude.ai projects."""
    _, index = open_archive()
    rows = index.projects()
    if as_json:
        _write_json(
            [{"id": row.uuid, "name": row.name, "slug": row.slug, "path": row.path} for row in rows]
        )
        return
    if not rows:
        out.print("No projects yet. Run `senate import <export.zip>`.")
        return
    table = Table()
    table.add_column("Project", style="bold")
    table.add_column("Folder")
    for row in rows:
        table.add_row(row.name, row.path)
    out.print(table)


def status() -> None:
    """Where the archive is and what it holds."""
    layout, index = open_archive()
    counts = index.counts()
    out.print(f"Archive:              {layout.root}")
    out.print(f"claude.ai chats:      {counts.get('app', 0)}")
    out.print(f"claude.ai projects:   {len(index.projects())}")
    out.print(f"ChatGPT chats:        {counts.get('chatgpt', 0)}")
    out.print(f"Claude Code sessions: {counts.get('code', 0)} (from {claude_config_dir()})")
    skills_root = claude_config_dir() / "skills"
    if skill.skill_path(skills_root).exists():
        skill_state = "installed"
    elif skill.legacy_path(skills_root).exists():
        skill_state = "old ctxport version installed (run `senate skill install` to replace it)"
    else:
        skill_state = "not installed (senate skill install)"
    out.print(f"Claude Code skill:    {skill_state}")
    current = memory.state(layout)
    if current.context:
        count = len(current.files)
        parts = [f"{count} memory file{'s' if count != 1 else ''}"]
        if current.preferences:
            parts.append("preferences")
        out.print(f"Memory:               {', '.join(parts)}, copied {current.imported_at}")
    else:
        out.print("Memory:               none")
