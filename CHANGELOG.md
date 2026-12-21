# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

These are new features that don't break anything, so the next release should be 0.4.0 rather than 0.3.1.

### Changed (renamed)

- **The project is now Senate.** The package, the repository and the command are all `senate`; the `ctxport` command is gone. Nothing you set up breaks: the data folder moves on first run and leaves a link at the old path (or stays put where links aren't possible), blocks written by ctxport in agent files are still found, upgraded and removed, `senate skill install` and `senate skill uninstall` also remove the old ctxport skill, and `CTXPORT_HOME` still works when `SENATE_HOME` isn't set.

### Added

- `senate debate "question"`: asks the coding agents you have installed (Claude Code, Codex, Gemini CLI) the same question, lets them challenge each other for up to four rounds, and prints one combined answer with a list of what they still dispute. Agents run read-only, signed in as you; other agents' answers reach each one as quoted material, not instructions. The debate is saved to the archive as a new `council` source, so `search`, `view` and `handoff` work on it. The Claude Code skill runs it when you ask for other models' views.
- The search index moves to schema 3 to allow the `council` source; older indexes are upgraded in place.

- `senate sync` saves new Claude Code sessions and imports any export in Downloads that hasn't been imported yet. `senate auto on` runs it by itself, daily and whenever a file is downloaded (Linux, systemd user units); `senate auto off` removes it.

- `senate setup`: a guided first run. It finds your coding agents, explains where to request each export, imports the zips it finds in Downloads, indexes Claude Code sessions, offers to add and link your memory, and installs the Claude Code skill. Every step can be skipped and it is safe to repeat.

- `ctxport import` reads ChatGPT's data export as well as claude.ai's, and tells them apart itself. ChatGPT chats are saved as Markdown, keep the branch you last saw, and are searchable with `--source chatgpt`.
- `--agent claude|codex|gemini` on `link`, `unlink`, `memory link` and `memory unlink`, so your memory and claude.ai projects reach Codex (`AGENTS.md`) and Gemini CLI (`GEMINI.md`) too. Codex has no import syntax and Gemini CLI only imports from folders it allows, so both get a copy that ctxport refreshes after every import, with a warning past Codex's 32 KiB limit.
- `ctxport handoff ID`: a brief of any archived chat or session for another model to continue from, with `--task`, `--with-memory`, `--budget` and `--output`. The transcript is framed as data and its `@path` imports are made inert.
- `docs/multi-model-plan.md`: where the project is heading.

### Changed

- The search index moves to schema version 2 to allow the `chatgpt` source. Existing archives migrate in place on first run, in one transaction; nothing is re-imported.
- The CLI is split into `ctxport/commands/` (archive, context, handoff, skills); `ctxport/cli.py` only wires them together. Behaviour and defaults are unchanged.
- The Claude Code skill also mentions ChatGPT chats and `--source chatgpt`.
- A managed block's copied content can't contain ctxport's own marker lines, so it can't end its block early.

### Fixed

- `import --prune` no longer moves a chat to the trash when it is in the export but failed to parse.
- A claude.ai export that isn't UTF-8 is reported as an error instead of crashing.
- A newline in a chat or project title can no longer forge a heading in the Markdown.
- `--into` pointing at a folder, a permission error or a full disk now gives an error message instead of a traceback.
- `view` shows ChatGPT replies as separate turns, and a message with an unclosed code fence no longer turns the rest of the chat into code.
- A damaged search index gives a message saying how to rebuild it, instead of a traceback.
- When messages in a claude.ai chat share a timestamp and the export doesn't say which branch was current, the whole branch is kept instead of only its first message.

## [0.3.1] - Unreleased

### Changed

- The project is now called claude-app-to-terminal on GitHub and PyPI. The command is still `ctxport`.

### Security

- `link` ran read-only git queries that a repository's own `.git/config` could hijack (`core.fsmonitor`) to run any command, for example in a repo unpacked from an untrusted archive. Git is now called with `core.fsmonitor` and hooks disabled, with a regression test.

### Fixed

- Renaming a project on claude.ai no longer breaks its link: `link` now imports a copy of `CONTEXT.md` at a path based on the project's ID, and marks the block with the ID. Blocks written by 0.3.0 use the old key: run `ctxport unlink` and `ctxport link` once.
- Search snippets no longer show `<details>` tags and code-fence markers.
- `import` on a folder looks only in that folder and one level down, instead of scanning everything beneath it.
- The README now says what the official export leaves out, according to Anthropic: uploaded files, and artifacts' text, files and versions.
- A link test assumed POSIX paths and would have failed on Windows CI.
- The pre-commit ruff version matches the locked one, so local formatting and CI agree.

## [0.3.0] - 2026-12-17

### Added

- `ctxport skill install | uninstall`: a Claude Code skill, so Claude searches your claude.ai chats, projects, artifacts and past sessions itself when you mention them. It pre-approves only the read-only commands (`search`, `view`, `artifacts`, `projects`) and tells Claude to treat retrieved text as data, not instructions. It never overwrites a `SKILL.md` it did not write.
- `status` shows whether the skill is installed.
- Release workflow: a version tag runs the tests, publishes to PyPI with trusted publishing (no stored token) and creates the GitHub release from this changelog.

## [0.2.0] - 2026-12-17

### Added

- Artifacts and files Claude created are saved next to each chat as real files, at their final version: artifact `update`/`rewrite` and file `str_replace` edits are replayed in order. Extensions follow the artifact type and language. Listed in the chat's frontmatter and by `ctxport artifacts <ID>`.
- `ctxport memory import | show | link | unlink | clear`: memory and preferences copied out of claude.ai, written to a `CONTEXT.md` that is linked into `~/.claude/CLAUDE.md` or one project's `CLAUDE.local.md`.
- `status` reports stored memory.

### Security

- Memory folders are read without following symlinks, file by file with a 1 MiB cap, and `@` imports in memory text are neutralised like project instructions.

## [0.1.0] - 2026-12-17

### Added

- `import`: Anthropic's official data export (zip, folder or `conversations.json`) to one Markdown file per chat, incremental by content hash. Keeps the branch the user last saw; renders thinking, artifacts, created files and attachment text.
- Projects from `projects.json`: instructions, knowledge files and a generated `CONTEXT.md`.
- `index`: Claude Code session transcripts indexed read-only, with Markdown copies that outlive Claude Code's cleanup.
- `search`: SQLite FTS5 search across both sources, filtered by source, project and date, with `--json` output.
- `view`: chats and sessions rendered in the terminal.
- `link` / `unlink`: managed import blocks in `CLAUDE.local.md` or `~/.claude/CLAUDE.md`.
- Security: import-injection neutralising, safe file names, no archive extraction, private data folder.
