# Threat model

Senate copies private conversations onto disk and hands some of them to an AI agent. This document lists what it protects, from what, and how. It covers version 0.3.1, which works offline: from Anthropic's official export, and from memory text the user copies in.

## Assets

1. **Conversation history and project files.** Often personal: CVs, health, finances, other people's names.
2. **The user's machine.** Files Claude Code can be made to read (`~/.ssh`, `.env` files) and anything it can be made to run.
3. **The user's claude.ai account.** Not touched in v0.1. Becomes an asset in the planned live mode (session credential).

## Trust boundaries

| Input | Who controls it | Trusted? |
| --- | --- | --- |
| Export archive | Anthropic's format; content written by the user, by Claude, and by anyone whose text was pasted into a chat | No |
| Project instructions and knowledge files | The user, but often pasted from elsewhere | No |
| Claude Code transcripts | Claude Code, containing tool output from web pages and files | No |
| Memory text the user copies in | The user, but written by claude.ai from past chats | No |
| Command-line arguments | The user | Yes |

## Threats and mitigations

| # | Threat | Mitigation | Where |
| --- | --- | --- | --- |
| T1 | **Import injection.** Claude Code expands `@path` in CLAUDE.md files and their imports. A project instruction or memory line such as `see @~/.ssh/id_ed25519` would load that file into Claude Code's context, where a prompt injection could leak it. | Text copied into any generated `CONTEXT.md` (projects and memory) has every `@path` token wrapped in a code span, which Claude Code does not expand. Knowledge files and artifacts are listed by path, never imported. | `store.neutralize_imports`, tests in `test_store.py` and `test_memory.py` |
| T2 | **Path traversal from the export.** A knowledge file or a file Claude created named `../../.bashrc` or `C:\Windows\x` could write outside its folder. | File names are reduced to their last component, control and reserved characters are replaced, Windows device names are rejected. | `store.safe_filename` |
| T3 | **Zip slip and zip bombs.** A crafted archive could write files on extraction, or expand to fill the disk. | Archives are never extracted: only `conversations.json` and `projects.json` are read in memory, and members over 4 GiB are refused. | `export._load_zip` |
| T4 | **Leaking the archive.** Chats end up in a git repo or a shared folder. | Data lives in the platform's user data folder, created with mode `0700` on POSIX. `link` refuses git-tracked targets without `--force` and warns when `CLAUDE.local.md` is not ignored. The repository's `.gitignore` excludes exports, databases and HAR files. | `paths.Layout.ensure`, `link.add_block` |
| T5 | **Damaging the user's files.** Overwriting a CLAUDE.md, or losing chats when a re-import misses them. | `link` edits only between its own markers. Writes are atomic (temporary file, then rename). Replaced project folders and pruned chats go to `.trash/`, not deletion. Pruning is opt-in. | `link`, `store.atomic_write`, `store.move_to_trash` |
| T6 | **Terminal escape injection.** Chat text containing ANSI escape sequences could rewrite the terminal when displayed. | Output goes through Rich, which renders text rather than passing raw control sequences; search snippets are markup-escaped. | `view`, `commands.archive.search` |
| T7 | **SQL injection through search.** | Every query is parameterised. Free text is converted to quoted FTS5 terms, so FTS operators cannot be injected either. | `index.safe_match` |
| T8 | **Memory import reading the wrong files.** Pointing `memory import` at a folder holding a symlink to `~/.ssh` would copy secrets into every Claude Code session. | Symlinks are skipped, only `.md`, `.markdown` and `.txt` files are read, each capped at 1 MiB and 500 files in all, and `memory show` displays exactly what will be loaded. | `memory._collect` |
| T9 | **Retrieved text as prompt injection.** With the skill installed, Claude Code reads old chats, artifacts and session copies. Any of them can contain instructions (pasted web pages, malicious documents), which Claude might follow. | The skill pre-approves only read-only Senate commands, so a hijacked lookup cannot write, delete or run anything else without the user's permission. Its instructions tell Claude to treat retrieved text as data and to ask before acting on anything found there. This reduces the risk but cannot remove it: prompt injection has no complete fix. | `skill.SKILL_MD` |
| T10 | **Hostile git configuration.** `link` asks git whether a file is tracked or ignored. A repository's own `.git/config` can set `core.fsmonitor` to a command, which git then runs, so linking inside a repo unpacked from an untrusted archive could execute code. | Git is invoked with `-c core.fsmonitor=false -c core.hooksPath=/dev/null`, no shell, and a fixed argument list. A regression test plants a hostile `core.fsmonitor` and checks it does not run. | `link._git`, `test_link.py` |
| T11 | **Stale or misplaced copies for Codex and Gemini CLI.** These agents can't import Senate's files, so their blocks hold a copy of personal context. A copy could go stale, be written into a shared `AGENTS.md`, or be refreshed into a file the user no longer wants it in. | Copies are written only between Senate's markers, never into a git-tracked file without `--force`, and refreshed only while their block still exists and the file is not newly tracked by git (unless it was linked with `--force`): a block the user deleted is dropped from `links.json`, not recreated. Marker lines inside copied text are removed so it cannot close its block early. Over 32 KiB, Senate warns that Codex will cut it short. | `agents.link`, `agents.refresh_copies`, `link.strip_markers` |
| T12 | **A handoff brief steering the next model.** A brief carries an old transcript into a new agent, which may run tools. Text in it could ask the agent to act, or contain `@path` tokens that an agent expands into local files. | The brief tells the receiving model the transcript is a record, not instructions, and every `@path` in it and in the memory section is made inert. It is printed or written to a file the user chose; Senate never runs another agent itself. As for T9, this reduces the risk but cannot remove it. | `handoff.render_brief` |
| T13 | **Hostile ChatGPT export.** The same risks as T2 and T3, from a different format. | Members are read in memory, only `conversations*.json` files are opened, each capped at 4 GiB; file names come from the title through `slugify`, never from the export's paths. Bad records are skipped and reported. | `chatgpt._raw_items`, `chatgpt.chatgpt_path` |
| T14 | **One agent steering another in a debate.** An agent's answer is fed to the other agents, which can run tools. An answer could carry instructions, by accident or because that agent read a hostile file or page while answering. A debate also spends the user's usage on every agent. | Debates start only on the user's command. Every agent runs in its read-only mode (Claude Code plan mode, Codex read-only sandbox, Gemini CLI plan mode). Answers reach other agents inside `<answer>` tags with a statement that they are material to judge, not instructions; text that looks like the tag is defused so an answer cannot close its own quote, `@path` tokens are made inert, and long answers are cut. Prompts go in on standard input, never in the process list. Rounds are capped at 4 and each run has a time limit; the number of runs is printed first. This reduces the risk of one model talking another into something; it cannot remove it, which is why nothing in a debate can write. A timed-out agent is stopped, but a helper it started might outlive it. | `debate.quote`, `debate.run`, `adapters.COMMANDS` |

## Out of scope for v0.1

- Encrypting the archive at rest: rely on full-disk encryption.
- Anything the user does with the files afterwards.

## Planned live mode (not built)

If live sync is added, it adds the account as an asset. The design commits to: the session key entered through a hidden prompt and stored only in the OS keyring (no plaintext fallback); one HTTP client fixed to `https://claude.ai`, refusing redirects to other hosts, allowing only GET plus two named read-only POSTs; key redaction in all logs and errors; no TLS fingerprint impersonation; and an explicit warning about the Consumer Terms before first use.
