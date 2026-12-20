# Plan: one context layer for every model

Status: draft, 20 December 2026. Phase 1 is built on the `feat/multi-model-context` branch; later phases are proposals. The project is being renamed Senate, and [the Senate plan](senate-plan.md) takes over from phase 3 here.

## The problem

You build up context in one AI tool (memory, project instructions, a half-finished conversation) and then have to move to another: you hit your Claude usage limit, another model suits the task better, or you work in Codex or Gemini CLI as well as Claude Code. Today that means re-explaining everything by hand.

ctxport already solves half of this for one direction: it turns claude.ai's export into local Markdown, makes it searchable next to Claude Code sessions, and links memory and project instructions into `CLAUDE.md`. The multi-model interface idea needs exactly that: a shared, local context layer. So instead of building a second tool, ctxport becomes that layer.

## Design principles

1. **Local and offline.** No API keys, no network, no accounts. Everything comes from exports you download and files already on your machine. This keeps the existing security promise and avoids terms-of-service problems with automated access.
2. **One archive, many sources.** Every source (claude.ai, ChatGPT, Claude Code, later Codex and Gemini sessions) lands in the same Markdown archive and the same search index, with a `source` field.
3. **Many agents, one model of "linking".** Each coding agent reads a context file (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`). ctxport writes a managed block into whichever file the agent reads, and nothing else.
4. **Imported text is data, never instructions.** Everything ctxport hands to a model is marked as a record of past conversations, and `@path` imports inside it are neutralised.
5. **Small, boring modules.** One module per source and one table of agents; the CLI only wires them together.

## Architecture

```
   sources (read)                 archive (local)               agents (write)
 ┌────────────────────┐        ┌──────────────────┐        ┌──────────────────────┐
 │ claude.ai export    │──┐     │ Markdown files    │   ┌──▶│ Claude Code  CLAUDE.md│
 │ ChatGPT export      │──┼────▶│ SQLite FTS index  │───┼──▶│ Codex        AGENTS.md│
 │ Claude Code sessions│──┘     │ memory, projects  │   └──▶│ Gemini CLI   GEMINI.md│
 └────────────────────┘        └──────────────────┘        └──────────────────────┘
                                         │
                                         └──▶ handoff brief (stdout) ──▶ any model
```

- **Sources** are adapters: each parses its own format into Markdown plus an index row. `export.py` (claude.ai), `chatgpt.py` (new) and `claude_code.py`.
- **Agents** are a small strategy table in `agents.py`: where the agent's global and project context files live, and how a block points at ctxport's content. Claude Code imports `@file` from anywhere, so its block is one import line. Codex has no import syntax, and Gemini CLI only imports from folders it allows, so their blocks hold a copy of the content, which ctxport refreshes whenever the content changes.
- **Handoff** reads any archived chat or session and prints a compact brief (recent turns within a character budget, plus optional memory) that you paste or pipe into another model.

## Phases

### Phase 1: built on this branch

| Feature | What you run | Why it matters |
| --- | --- | --- |
| ChatGPT import | `ctxport import chatgpt-export.zip` (auto-detected) | ChatGPT history becomes searchable next to Claude history |
| Link for any agent | `ctxport memory link --agent codex`, `ctxport link PROJECT --agent gemini` | Your memory and project instructions follow you into Codex and Gemini CLI |
| Handoff | `ctxport handoff ID` | Hit a limit mid-task, carry the conversation to another model in one command |
| Search by source | `ctxport search words --source chatgpt` | Filter the shared archive |

Index schema goes to version 2 (adds the `chatgpt` source). Existing archives migrate in place on first run; nothing is re-imported.

### Phase 2: more sources

- Index Codex CLI sessions (`~/.codex/sessions/**/*.jsonl`) and Gemini CLI chats, read-only, like Claude Code sessions.
- Import ChatGPT memory the same way as claude.ai memory (copied in by you).
- `handoff --from-latest`: the most recent session in the current folder, so you don't need an ID.

### Phase 3: the interface

- A small terminal UI (`ctxport tui`) to browse, search and hand off.
- Shared skills: install ctxport's skill into each agent that supports skills or custom commands.
- Shared MCP config: write one MCP server list into each agent's config.

The multi-model chat interface itself (one window, switch models mid-conversation) sits on top of this layer. It needs model APIs and keys, so it is deliberately last and would be a separate package that depends on ctxport.

## Decisions for you

- **Names.** `handoff`, `--agent` and the source label `chatgpt` are working names. Alternatives for the command: `carry`, `brief`, `continue`, `pass`. Pick before merging.
- **Project name.** "claude-app-to-terminal" no longer describes a tool that also reads ChatGPT and writes for Codex and Gemini. Renaming is your call; the `ctxport` command can stay either way.
- **Version.** Phase 1 adds features without breaking anything, so it is a MINOR bump: 0.4.0.

## Risks

| Risk | Mitigation |
| --- | --- |
| Export formats are undocumented and change | Lenient models, skip-and-report on bad records, synthetic fixtures for each known shape |
| Copies for Codex and Gemini go stale | ctxport records each copy and refreshes it after every memory or project import |
| Codex truncates instructions past 32 KiB by default | Warn when a copied block is over that size |
| Handoff text steers the next model | The brief is framed as a record, and `@path` imports are neutralised |
| Writing personal paths into a file git tracks | Refused without `--force`, as for `CLAUDE.md` today |
