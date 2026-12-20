"""Write an export to the local archive, touching only what changed."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

from ctxport.artifacts import Artifact, extract_artifacts
from ctxport.export import ExportData
from ctxport.index import Document, Index, ProjectRow
from ctxport.models import Conversation, Project
from ctxport.paths import Layout
from ctxport.render import branch, render_conversation, render_message_body

WINDOWS_RESERVED = {"con", "prn", "aux", "nul"} | {
    f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)
}
UNSAFE_CHARS = re.compile(r'[\x00-\x1f<>:"/\\|?*]')
# `@path` outside code is an import in Claude Code: a project instruction saying
# "@~/.ssh/id_rsa" would pull that file into context. See neutralize_imports.
IMPORT_TOKEN = re.compile(r"(?<![\w`@])@(?=[~./\w])[^\s`]+")
FENCE_LINE = re.compile(r"^\s*(`{3,}|~{3,})")
SCAFFOLDING = re.compile(r"</?(details|summary)>|^\s*(`{3,}|~{3,})\w*\s*$", re.M)


def index_text(markdown: str) -> str:
    """Searchable text: drop collapsible-block tags and fence lines, keep everything else."""
    return SCAFFOLDING.sub(" ", markdown)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def slugify(text: str, fallback: str = "untitled", limit: int = 60) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return slug[:limit].rstrip("-") or fallback


def safe_filename(name: str, fallback: str) -> str:
    """A file name that cannot escape its folder or upset Windows."""
    base = PureWindowsPath(PurePosixPath(name.replace("\\", "/")).name).name
    base = UNSAFE_CHARS.sub("_", base).strip().lstrip(".")
    stem = base.split(".", 1)[0].lower()
    if not base or stem in WINDOWS_RESERVED:
        return fallback
    return base[:150]


def neutralize_imports(text: str) -> str:
    """Wrap `@path` tokens in backticks so Claude Code does not import them.

    Claude Code skips imports inside code spans and fenced blocks, so text that
    is already in code is left alone.
    """
    out: list[str] = []
    in_fence = False
    for line in text.splitlines(keepends=True):
        if FENCE_LINE.match(line):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence:
            out.append(line)
            continue
        pieces = line.split("`")
        # Even-indexed pieces are outside inline code spans.
        for i in range(0, len(pieces), 2):
            pieces[i] = IMPORT_TOKEN.sub(lambda m: f"`{m.group(0)}`", pieces[i])
        out.append("`".join(pieces))
    return "".join(out)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=path.suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        Path(tmp).replace(path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def move_to_trash(layout: Layout, path: Path) -> None:
    if not path.exists():
        return
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = layout.trash / stamp / path.relative_to(layout.root)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(target))


@dataclass
class ImportReport:
    chats_new: int = 0
    chats_updated: int = 0
    chats_unchanged: int = 0
    chats_missing: list[str] = field(default_factory=list)
    chats_trashed: int = 0
    artifacts_written: int = 0
    projects_new: int = 0
    projects_updated: int = 0
    projects_unchanged: int = 0
    skipped: list[str] = field(default_factory=list)
    has_projects_file: bool = False


def chat_path(layout: Layout, conversation: Conversation) -> Path:
    created = conversation.created_at.astimezone(UTC)
    name = f"{created:%Y-%m-%d}-{slugify(conversation.title, 'chat')}-{conversation.uuid[:8]}.md"
    return layout.chats / f"{created:%Y}" / f"{created:%m}" / name


def artifacts_dir(chat_file: Path) -> Path:
    """`chats/2026/12/<chat>.md` keeps its artifacts in `chats/2026/12/<chat>/artifacts/`."""
    return chat_file.with_suffix("") / "artifacts"


def artifact_names(artifacts: list[Artifact]) -> list[str]:
    """One safe, unique file name per artifact."""
    used: set[str] = set()
    names: list[str] = []
    for number, item in enumerate(artifacts, start=1):
        if item.key.startswith("file:"):
            base = safe_filename(
                f"{item.title}.{item.extension}", f"file-{number}.{item.extension}"
            )
        else:
            base = f"{slugify(item.title, f'artifact-{number}')}.{item.extension}"
        stem, dot, ext = base.rpartition(".")
        candidate, n = base, 2
        while candidate.lower() in used:
            candidate = f"{stem}-{n}{dot}{ext}"
            n += 1
        used.add(candidate.lower())
        names.append(candidate)
    return names


def write_artifacts(
    layout: Layout, folder: Path, artifacts: list[Artifact], names: list[str]
) -> None:
    if folder.exists():
        move_to_trash(layout, folder)
    for item, name in zip(artifacts, names, strict=True):
        atomic_write(
            folder / name, item.content if item.content.endswith("\n") else item.content + "\n"
        )


def project_dir(layout: Layout, project: Project) -> Path:
    return layout.projects / f"{slugify(project.title, 'project')}-{project.uuid[:8]}"


def stable_context(layout: Layout, uuid: str) -> Path:
    """A copy of CONTEXT.md at a path that never changes, even when the project is
    renamed on claude.ai. `ctxport link` imports this file, so links don't break."""
    return layout.projects / ".by-id" / f"{uuid}.md"


def _project_fingerprint(project: Project) -> str:
    payload = {
        "name": project.name,
        "description": project.description,
        "instructions": project.prompt_template,
        "docs": [[doc.filename, doc.content] for doc in project.docs],
    }
    return sha256(json.dumps(payload, sort_keys=True))


def render_context(project: Project, folder: Path, doc_files: list[tuple[str, int]]) -> str:
    """CONTEXT.md: the file a CLAUDE.md imports for this project."""
    lines = [
        f"<!-- Generated by ctxport from the claude.ai project {json.dumps(project.title)}."
        " Rewritten on every import: edit the project on claude.ai instead. -->",
        "",
        f"# claude.ai project: {project.title}",
        "",
    ]
    if project.description.strip():
        lines += [neutralize_imports(project.description.strip()), ""]
    lines += ["## Project instructions", ""]
    lines.append(neutralize_imports(project.prompt_template.strip()) or "_None set._")
    lines += ["", "## Knowledge files", ""]
    if doc_files:
        lines.append("Read these when they are relevant; they are not loaded automatically.")
        lines.append("")
        lines += [f"- `{folder / 'docs' / name}` ({size:,} bytes)" for name, size in doc_files]
    else:
        lines.append("_None._")
    lines += [
        "",
        "## Past chats",
        "",
        f"Search this project's claude.ai chats with `ctxport search <words> --project "
        f"{json.dumps(project.title)}`, then read one with `ctxport view <id> --raw`.",
    ]
    return "\n".join(lines).rstrip() + "\n"


def write_project(layout: Layout, project: Project) -> Path:
    """Build the project folder next to the old one, then swap it in."""
    final = project_dir(layout, project)
    staging = Path(tempfile.mkdtemp(dir=layout.projects, prefix=".staging-"))
    try:
        atomic_write(staging / "instructions.md", project.prompt_template.rstrip() + "\n")
        used: set[str] = set()
        doc_files: list[tuple[str, int]] = []
        for number, doc in enumerate(project.docs, start=1):
            name = safe_filename(doc.filename, f"doc-{number}.md")
            stem, dot, ext = name.partition(".")
            candidate, n = name, 2
            while candidate.lower() in used:
                candidate = f"{stem}-{n}{dot}{ext}"
                n += 1
            used.add(candidate.lower())
            atomic_write(staging / "docs" / candidate, doc.content)
            doc_files.append((candidate, len(doc.content.encode("utf-8"))))
        context = render_context(project, final, doc_files)
        atomic_write(staging / "CONTEXT.md", context)
        if final.exists():
            move_to_trash(layout, final)
        staging.replace(final)
        atomic_write(stable_context(layout, project.uuid), context)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return final


def import_projects(
    layout: Layout, index: Index, projects: list[Project], report: ImportReport
) -> None:
    for project in projects:
        fingerprint = _project_fingerprint(project)
        known = index.get_project(project.uuid)
        target = project_dir(layout, project)
        unchanged = known and known.fingerprint == fingerprint and Path(known.path) == target
        if unchanged and target.exists() and stable_context(layout, project.uuid).exists():
            report.projects_unchanged += 1
            continue
        if known and Path(known.path) != target and Path(known.path).exists():
            move_to_trash(layout, Path(known.path))
        folder = write_project(layout, project)
        index.upsert_project(
            ProjectRow(project.uuid, project.title, folder.name, str(folder), fingerprint)
        )
        if known:
            report.projects_updated += 1
        else:
            report.projects_new += 1


def import_chats(
    layout: Layout,
    index: Index,
    conversations: list[Conversation],
    report: ImportReport,
    prune: bool,
    skipped_ids: set[str] | None = None,
) -> None:
    seen: set[str] = set(skipped_ids or ())
    for conversation in conversations:
        seen.add(conversation.uuid)
        project = index.project_name(conversation.project_uuid) or ""
        target = chat_path(layout, conversation)
        artifacts = extract_artifacts(branch(conversation))
        names = artifact_names(artifacts)
        relative = [f"{target.stem}/artifacts/{name}" for name in names]
        markdown, messages = render_conversation(conversation, project or None, relative)
        fingerprint = sha256(markdown)
        known = index.get("app", conversation.uuid)
        unchanged = known and known.fingerprint == fingerprint and Path(known.path) == target
        if unchanged and target.exists() and (not names or artifacts_dir(target).exists()):
            report.chats_unchanged += 1
            continue
        if known and Path(known.path) != target:
            Path(known.path).unlink(missing_ok=True)
            if artifacts_dir(Path(known.path)).exists():
                move_to_trash(layout, artifacts_dir(Path(known.path)).parent)
        atomic_write(target, markdown)
        if names:
            write_artifacts(layout, artifacts_dir(target), artifacts, names)
            report.artifacts_written += len(names)
        elif artifacts_dir(target).exists():
            move_to_trash(layout, artifacts_dir(target))
        # Index the conversation text, not the Markdown scaffolding around it.
        body = index_text("\n\n".join(render_message_body(message) for message in messages))
        index.upsert(
            Document(
                source="app",
                ext_id=conversation.uuid,
                title=conversation.title,
                project=project,
                created=conversation.created_at.astimezone(UTC).isoformat(),
                updated=conversation.updated_at.astimezone(UTC).isoformat(),
                path=str(target),
                fingerprint=fingerprint,
            ),
            body,
        )
        if known:
            report.chats_updated += 1
        else:
            report.chats_new += 1

    missing = sorted(index.ids("app") - seen)
    if prune:
        for ext_id in missing:
            document = index.get("app", ext_id)
            if document:
                move_to_trash(layout, Path(document.path))
                if artifacts_dir(Path(document.path)).exists():
                    move_to_trash(layout, artifacts_dir(Path(document.path)).parent)
            index.remove("app", ext_id)
        report.chats_trashed = len(missing)
    else:
        report.chats_missing = missing


def import_export(
    layout: Layout, index: Index, data: ExportData, *, prune: bool = False
) -> ImportReport:
    layout.ensure()
    report = ImportReport(skipped=list(data.skipped), has_projects_file=data.has_projects_file)
    with index.transaction():
        import_projects(layout, index, data.projects, report)
        import_chats(layout, index, data.conversations, report, prune, data.skipped_ids)
    return report
