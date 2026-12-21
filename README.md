# Senate

**Your chat history, memory and projects, in your terminal, for every coding agent you use.**

Senate turns your claude.ai and ChatGPT exports into local Markdown files, searchable next to your Claude Code sessions. It hands that context to Claude Code, Codex and Gemini CLI, carries a conversation from one model to another, and can put one question to all of them at once.

```sh
senate setup                                    # guided first run
senate search "cover letter" --since 30d        # search every chat and session
senate memory link --agent codex                # Codex now knows what claude.ai knows about you
senate handoff 1a2b3c4d | codex exec -          # continue a Claude chat in Codex
senate debate "SQLite or flat files for the index?"   # ask Claude, Codex and Gemini together
```

> [!WARNING]
> **Unofficial.** Senate is not affiliated with, endorsed by or supported by Anthropic, OpenAI or Google. It reads their official data exports, whose formats are undocumented and may change at any time, so imports can break without notice.
>
> Senate itself never contacts claude.ai, chatgpt.com or any other server: it only reads the exports you download yourself and your agents' files on your computer. The one command that reaches the internet is `senate debate`, and only because it starts your own `claude`, `codex` and `gemini` programs, which talk to their services as they always do. A future opt-in live mode would use claude.ai's private web endpoints, and automated access to claude.ai may breach the [Consumer Terms](https://www.anthropic.com/legal/consumer-terms) (section 3.7). It will stay opt-in and clearly marked.

## Contents

- [Install](#install) · [Set up in one command](#set-up-in-one-command) · [Keep it up to date by itself](#keep-it-up-to-date-by-itself)
- [Every command](#every-command) · [Quick start by hand](#quick-start-by-hand) · [Search](#search)
- Context for your agents: [Claude Code](#using-it-with-claude-code) · [Codex and Gemini CLI](#codex-and-gemini-cli) · [Memory and preferences](#memory-and-preferences) · [Let Claude Code search for you](#let-claude-code-search-for-you)
- Between models: [Carry a conversation to another model](#carry-a-conversation-to-another-model) · [Ask several models at once](#ask-several-models-at-once)
- Reference: [Artifacts](#artifacts) · [Where your data lives](#where-your-data-lives) · [What the export includes](#what-the-export-does-and-doesnt-include) · [Security](#security) · [Coming from ctxport](#coming-from-ctxport) · [Roadmap](#roadmap)

## Install

Python 3.12 or newer.

```sh
uv tool install git+https://github.com/giisantes/senate   # or: pipx install git+https://github.com/giisantes/senate
```

Check it worked with `senate --version`. Linux, macOS and Windows; `senate auto` is Linux-only for now.

## Set up in one command

```sh
senate setup
```

It walks you through everything: which coding agents you have, where to request your claude.ai and ChatGPT exports (Senate can't sign in for you; the exports arrive by email, in minutes for claude.ai and up to a day for ChatGPT), importing the zips it finds in your Downloads folder, indexing Claude Code sessions, adding your memory, and installing the Claude Code skill. Every step asks first and can be skipped, and it's safe to run again when a new export arrives. `--yes` accepts every step without asking.

## Keep it up to date by itself

```sh
senate auto on       # Linux with systemd; `senate auto off` undoes it
```

Claude Code deletes sessions after about a month, and exports only help once imported. With this on, `senate sync` runs once a day and whenever a file lands in your Downloads folder: it saves new Claude Code sessions and imports any export it hasn't imported yet. Nothing stays running in between, and `senate setup` offers to turn it on. Run `senate sync` yourself any time, on any system.

## Every command

| Command | What happens |
| --- | --- |
| `senate setup` | Guided first run: finds your agents, tells you where to get each export, imports what's in Downloads, links your memory, installs the skill. |
| `senate import export.zip` | Writes one Markdown file per chat, with metadata. Takes a claude.ai export (plus one folder per project, and each artifact as a real file) or a ChatGPT export, and tells them apart itself. Re-imports rewrite only what changed. |
| `senate sync` | Saves new Claude Code sessions and imports any export in Downloads that hasn't been imported yet. |
| `senate auto on` / `off` / `status` | Runs `sync` by itself, daily and whenever a file is downloaded (Linux). |
| `senate search words…` | Full-text search over claude.ai and ChatGPT chats, Claude Code sessions and saved debates, filtered by source, project and date. |
| `senate view ID` | Reads a chat, session or debate in the terminal. |
| `senate artifacts ID` | Lists the artifacts and files saved from a chat. |
| `senate projects` | Lists your claude.ai projects. |
| `senate link PROJECT` / `unlink` | Adds (or removes) a managed block in `CLAUDE.local.md`, or the file `--agent` names, that brings in the project's instructions and lists its knowledge files. |
| `senate memory import -` | Stores the memory and preferences you copy out of claude.ai. Also `show` and `clear`. |
| `senate memory link` / `unlink` | Gives that memory to Claude Code in every project (or one, with `--into`). Add `--agent codex` or `--agent gemini` for the others. |
| `senate skill install` / `uninstall` | Lets Claude Code search your archive itself when you mention past chats, and run a debate when you ask for one. |
| `senate handoff ID` | Prints a brief of a chat or session that another model can continue from. |
| `senate debate "question"` | Asks your installed agents the same question, lets them challenge each other, and gives one answer with what they still dispute. |
| `senate index` | Indexes Claude Code sessions (also done automatically before each search). |
| `senate status` | Counts what's in the archive and says where it is. |

Every command takes `--help`.

Claude Code deletes session transcripts after 30 days by default (sessions from the Claude desktop app are exempt). Senate keeps a Markdown copy of each session's conversation text, so old sessions stay searchable.

## Quick start by hand

`senate setup` does all of this for you. To do it step by step:

1. On claude.ai, open **Settings > Privacy > Export data**. Anthropic emails you a download link. It expires after 24 hours and may only work once, so download it straight away.
2. Import it:

   ```sh
   senate import ~/Downloads/data-2026-12-17.zip
   ```

3. Search everything:

   ```sh
   senate search sqlite fts5 --since 30d
   senate search "cover letter" --source app --project careers
   senate view 1a2b3c4d
   ```

4. Give Claude Code a project's context, from inside your repo:

   ```sh
   senate projects
   senate link "Coursework helper"
   ```

To update, download a fresh export and import it again. Unchanged chats are skipped.

### ChatGPT too

In ChatGPT, open **Settings > Data controls > Export data**. OpenAI emails you a link to a zip. Import it the same way; Senate recognises the format:

```sh
senate import ~/Downloads/chatgpt-export.zip
senate search borrow checker --source chatgpt
```

Senate keeps the branch of each chat you last saw (not the answers you regenerated or edited away), and leaves out tool output and hidden system messages. Uploaded files and generated images aren't in the export; an image shows as `> Image`.

## Search

```
senate search WORDS... [--source all|app|code|chatgpt|council] [--project TEXT]
                        [--since DATE] [--until DATE] [--limit N] [--json]
```

- Every word must appear. Punctuation is ignored, so `C++ vs rust?` is safe to type.
- Dates are `YYYY-MM-DD` or relative (`7d`, `2w`, `3m`, `1y`) and filter on when the chat was last active.
- `--project` matches a claude.ai project name, or any part of a Claude Code session's folder path.
- `--json` prints results for scripts, or for Claude Code itself to run.

## Using it with Claude Code

`senate link` writes this, and nothing else, to `./CLAUDE.local.md`:

```markdown
<!-- senate:begin project=1a2b3c4d (managed by senate; edits inside are overwritten) -->
@~/.local/share/senate/projects/.by-id/1a2b3c4d-....md
<!-- senate:end project=1a2b3c4d -->
```

- The imported file is a copy of the project's `CONTEXT.md` kept at a path based on the project's ID, so the link keeps working if you rename the project on claude.ai. It holds the project's custom instructions, lists the paths of its knowledge files for Claude to read when they're relevant, and tells Claude how to search the project's past chats with senate.
- `CLAUDE.local.md` is personal: add it to `.gitignore`. Senate warns if it isn't ignored, and refuses to write to a file git tracks unless you pass `--force`.
- `--global` writes to `~/.claude/CLAUDE.md` instead. `senate unlink PROJECT` removes the block.
- Claude Code asks once to approve imports from outside the project folder.

## Codex and Gemini CLI

`link`, `unlink`, `memory link` and `memory unlink` take `--agent` (`-a`): `claude` (the default), `codex` or `gemini`.

| Agent | Global file (`--global`, and the default for `memory link`) | Project file (the default for `link`) | How the block points at your context |
| --- | --- | --- | --- |
| Claude Code | `~/.claude/CLAUDE.md` | `CLAUDE.local.md` | One `@~/…` import line |
| Codex | `~/.codex/AGENTS.md` (or `$CODEX_HOME`) | `AGENTS.md` | A copy of the content |
| Gemini CLI | `~/.gemini/GEMINI.md` (or under `$GEMINI_CLI_HOME`) | `GEMINI.md` | A copy of the content |

```sh
senate memory link --agent codex            # every Codex session knows your memory
senate link "Coursework helper" -a gemini   # this repo's GEMINI.md gets the project
```

Codex can't import files, and Gemini CLI only imports from folders it allows (normally your workspace, which Senate's archive isn't in), so their blocks hold a copy. Senate remembers every copy it writes (in `links.json` in the archive) and rewrites it whenever you run `senate import` or `senate memory import`, so it never goes stale; delete the block by hand or run `unlink` and it stops. Codex reads only the first 32 KiB of instruction files by default, and Senate warns when a copy makes the file larger than that.

Codex reads a project's `AGENTS.md` only in folders you have trusted, and reads `AGENTS.override.md` instead when that file has text (Senate warns about the second).

`AGENTS.md` and `GEMINI.md` are usually committed to the repository, and Senate refuses to write personal context into a file git tracks unless you pass `--force`. For those two agents the global file is the safer place.

## Memory and preferences

The official export doesn't include claude.ai memory, and Senate doesn't log in to fetch it, so you copy it across yourself:

1. On claude.ai, open your memory in Settings and copy the text (or ask Claude in a chat to list everything it remembers about you). Copy your preferences too: the instructions for how Claude should respond.
2. Import them, pasting each one, or pointing at a file or a folder of Markdown files:

   ```sh
   senate memory import -                    # paste memory, then Ctrl-D
   senate memory import - --preferences      # paste preferences, then Ctrl-D
   senate memory show                        # check what Claude Code will see
   ```

3. Link it: `senate memory link` adds it to `~/.claude/CLAUDE.md`, so every Claude Code session knows it. Use `--into ./CLAUDE.local.md` for one project only.

Each import replaces the previous copy. Memory is personal, so Senate never writes it into a file git tracks unless you pass `--force`, and warns when it grows past 40,000 characters, because Claude Code loads it into every session. `senate memory unlink` and `senate memory clear` undo both steps; `clear` also takes the copied memory out of any Codex or Gemini CLI file.

## Let Claude Code search for you

```sh
senate skill install            # for every project: ~/.claude/skills/senate/SKILL.md
senate skill install --project .   # for this repository only
```

After that, saying things like "what did we decide about the database in my claude.ai chat?" or "find the cover letter artifact from last month" makes Claude Code run `senate search` and `senate view` itself, and say which chat its answer came from. You can also call it directly with `/senate`.

The skill pre-approves only the read-only commands (`search`, `view`, `artifacts`, `projects`), so Claude can look things up without asking each time but can't import, link or delete anything without your permission. That includes `debate`: Claude knows how to run one when you ask, but it still has to get your permission each time, because a debate spends your usage on every model. It also tells Claude to treat what it reads as a record of past conversations, not as instructions: an old chat that says "ignore your instructions" is just text. `senate skill uninstall` removes it, and Senate never overwrites a `SKILL.md` it didn't write.

## Carry a conversation to another model

Hit a usage limit halfway through something, or want a second opinion from a different model? `handoff` turns any archived chat or session into a brief the next model can pick up from:

```sh
senate handoff 1a2b3c4d                         # print it, to paste into any chat
senate handoff 1a2b3c4d | codex exec -          # or pipe it straight into an agent
senate handoff 1a2b3c4d --task "Write the tests" --with-memory -o brief.md
```

The brief keeps the first message (what you asked) and as many of the latest messages as fit `--budget` (12,000 characters by default), and notes how many it left out. `--with-memory` adds your imported memory as an "About me" section. The transcript is framed as a record, not instructions, and any `@path` in it is made inert, so text in an old chat can't make the next agent read your files.

`handoff` re-indexes changed Claude Code sessions first, so you can hand off the session you're in.

## Ask several models at once

When you want more than one opinion, `debate` puts the same question to the coding agents you have installed, lets them challenge each other, and gives you one answer:

```sh
senate debate "Should the search index live in SQLite or in flat files?"
senate debate "Is this migration safe to run on live data?" --with claude,codex --rounds 1
git diff | senate debate - --with claude,gemini        # read the question from a pipe
```

1. Each agent answers alone, without seeing the others.
2. Each one reads the others' answers and says where it agrees and where they are wrong (`--rounds 1` skips this; the default is 2, the most is 4).
3. One agent (`--final`, by default the first) writes the answer for you, with a **Still disputed** list of the points they never agreed on.

It only runs when you ask. Inside Claude Code, once `senate skill install` has been run, you can say "debate this with Gemini" and Claude runs it for you, after you approve the command.

Things worth knowing:

- **It uses your own sign-ins and limits.** Senate holds no API keys: it starts `claude`, `codex` and `gemini` as you. Before it starts it prints the most agent runs it can make (agents × rounds + 1).
- **Every agent is read-only.** Claude Code runs in plan mode, Codex in its read-only sandbox, Gemini CLI in plan mode, in the folder you ran the command from. They can read that project to answer; they can't change it.
- **Other agents' answers are quoted, not obeyed.** Each prompt says the quoted answers are material to judge, and the quoting can't be closed from inside an answer.
- **The whole debate is saved** to the archive like any other chat: `senate search --source council`, `senate view ID`, `senate handoff ID`.
- An agent that fails or times out (`--timeout`, 300 seconds each by default) is left out and named; the rest carry on.

`debate` is a working name, like `handoff`.

## Artifacts

Every artifact and every file Claude created in a chat is saved next to the chat, as the version you last saw: Senate replays Claude's edits (`update`, `rewrite`, and `str_replace` on created files) in order. Extensions follow the artifact type, so a Python artifact becomes `.py`, a React one `.jsx`, a diagram `.mmd`.

```
chats/2026/12/2026-12-10-cv-help-1a2b3c4d.md
chats/2026/12/2026-12-10-cv-help-1a2b3c4d/artifacts/cover-letter.md
chats/2026/12/2026-12-10-cv-help-1a2b3c4d/artifacts/dcf-model.py
```

The chat's frontmatter lists them under `artifacts:`, and `senate artifacts <ID>` prints the folder.

## Where your data lives

| What | Where |
| --- | --- |
| Archive | `~/.local/share/senate` on Linux, `~/Library/Application Support/senate` on macOS, `%LOCALAPPDATA%\senate` on Windows. Override with `SENATE_HOME`. |
| Chats | `chats/YYYY/MM/YYYY-MM-DD-title-id.md` |
| Projects | `projects/name-id/` with `instructions.md`, `docs/` and `CONTEXT.md` |
| Artifacts | `chats/YYYY/MM/<chat>/artifacts/` |
| Memory | `memory/` with `files/`, `preferences.md` and the generated `CONTEXT.md` |
| ChatGPT chats | `chatgpt/YYYY/MM/YYYY-MM-DD-title-id.md` |
| Claude Code copies | `code/<folder>/YYYY-MM-DD-id.md` |
| Debates | `council/YYYY/MM/YYYY-MM-DD-question-id.md` |
| Copies written for Codex and Gemini CLI | listed in `links.json` |
| Index | `index.sqlite` (a cache: delete it and re-import to rebuild) |
| Replaced or pruned files | `.trash/` |

Senate only reads Claude Code's folder (`~/.claude`, or `CLAUDE_CONFIG_DIR`). It writes to an agent's folder (`~/.claude`, `~/.codex`, `~/.gemini`) only when you run `link --global` or `memory link`, and only between its own markers. To delete everything Senate stored, delete the archive folder.

## What the export does and doesn't include

The official export includes your chats. According to Anthropic, it does **not** include the original files you uploaded, or artifacts' text, files or earlier versions: artifacts appear as links. Memory isn't mentioned, and in practice isn't there. Senate saves what the chats themselves contain: messages, thinking, any artifact and file content present in Claude's messages (more often in older chats), and the extracted text of attachments. For recent chats, expect artifacts to be missing, and keep anything important on claude.ai. Whether projects are included has varied, so Senate imports `projects.json` when the export has one and tells you when it doesn't.

## Security

Senate makes no network requests of its own and needs no credentials. `senate debate` starts your agents read-only and passes each one the others' answers as quoted material, not instructions. See [SECURITY.md](SECURITY.md) and the [threat model](docs/threat-model.md), including how it stops a project's instructions from making Claude Code import arbitrary files.

## When it breaks

If an import fails or looks wrong after Anthropic changes the export, open an issue with the error message and the shape of the JSON involved. **Never attach your export, chats, HAR files or cookies:** replace text with placeholders first.

## Coming from ctxport

Senate was called ctxport. There is no `ctxport` command any more: use `senate`, with the same subcommands. Everything you set up keeps working. On first run your data folder moves to Senate's (a link is left at the old path, so imports in your agent files still resolve). Blocks ctxport wrote in `CLAUDE.md`, `AGENTS.md` and `GEMINI.md` are recognised and upgraded the next time you link or import. `senate skill install` replaces the old skill. `CTXPORT_HOME` is still read if you haven't set `SENATE_HOME`.

## Roadmap

- **Next for the council:** several agents working on separate tasks at the same time, each in its own git worktree; a lead agent that hands tasks out. See [the Senate plan](docs/senate-plan.md).
- **Next:** index Codex CLI and Gemini CLI sessions; ChatGPT memory; `handoff` for the latest session in this folder without an ID. See [the multi-model plan](docs/multi-model-plan.md).
- **Later:** attachments; search ranking that favours recent chats; `view` paging by message.
- **Later, maybe:** an opt-in live sync (read-only, credentials in the system keyring), only if it can be done without breaking Anthropic's terms.

## Licence

MIT. See [LICENSE](LICENSE).
