# Plan: Senate

Status: plan only, 20 December 2026. Nothing here is built yet.

## What Senate is

One context, every model. Senate keeps your history from the chat apps (claude.ai and ChatGPT) and from your coding agents in one local archive, gives that context to Claude Code, Codex and Gemini CLI, and, when you ask, gets those agents to work together: arguing a question out, or splitting a task and working on it at the same time.

Senate is today's ctxport, renamed and extended. Everything ctxport does now stays, under the new name.

## The three parts

| Part | What it does | Status |
| --- | --- | --- |
| **Archive** | Imports claude.ai and ChatGPT exports and Claude Code sessions as Markdown, searchable in one index | Built |
| **Context** | Links memory and projects into each agent's context file; hands a conversation from one model to another | Built |
| **Council** | Runs several agents on one question or task, when you ask | This plan |

The interface over all three is a terminal UI (the app-like front end you asked for), planned in phase 3.

## Design rules

1. **Nothing runs unless you ask.** The council never starts by itself. It runs only from an explicit command, or when you tell an agent something like "debate this with Gemini" and the Senate skill turns that into the command.
2. **No API keys.** Senate drives the agent CLIs you already have, signed in with your own accounts, in their non-interactive modes. It never holds credentials or calls a model's API itself.
3. **Offline by default.** The archive and context parts stay offline. Only the council causes network traffic, through the agents it runs.
4. **Read-only unless you say otherwise.** Discussion runs every agent in its read-only mode. Only the parallel mode can edit files, and only inside its own git worktree.
5. **Other models' words are data.** One agent's reply reaches the next as quoted text to judge, never as instructions (see Security).
6. **Bounded.** Every run has a cap on rounds, agents and time, shown before it starts.

## How each agent is driven

Checked against the tools' current command-line options:

| Agent | Command | Read-only | Machine-readable output |
| --- | --- | --- | --- |
| Claude Code | `claude -p PROMPT` | `--permission-mode plan` | `--output-format json` |
| Codex | `codex exec PROMPT` (or `-` for stdin) | read-only sandbox is the default | `--json`, `--output-last-message FILE` |
| Gemini CLI | `gemini -p PROMPT` | `--approval-mode plan` | `-o json` |

Each agent is one adapter class with the same small interface (`ask(prompt, workdir, writable) -> Reply`), like the agent table in `agents.py` today. A new agent means one new adapter. The prompt goes in through standard input, never as a command-line argument, so it never shows up in the process list.

Gemini CLI also speaks the Agent Client Protocol (`--acp`), which allows a live two-way session rather than one-shot calls. That is a later option, not the first version.

## Mode 1: discussion (name to be chosen)

You ask one question and pick the agents. Round 1: each answers on its own, without seeing the others. Round 2 (and up to the cap): each sees the others' answers, quoted, and says where they agree, where they're wrong, and what it would change. Final step: one agent (your choice, or the first one) writes a combined answer that lists the remaining disagreements instead of hiding them.

```
senate <discuss> "Should Toria's monitor block or only flag on the first offence?" --with claude,codex,gemini --rounds 2
```

Output: the final answer printed, and the full transcript saved to the archive as a new source (`council`), so you can search it and hand it off later like any other chat.

## Mode 2: parallel work (name to be chosen)

You give a task and either split it into parts yourself or let one agent propose the split for you to approve. Each agent gets its own git worktree on its own branch, runs with edits allowed only in that worktree, and stops at the time cap. Senate then shows each branch's diff and test results side by side. You choose what to merge; Senate never merges by itself.

The other use is **same task, several agents**: all of them attempt the same change, and you keep the best one.

## Security

This is the riskiest part of the project, and it is your research area, so it gets its own threat-model section before any code is written.

- **Injection between models.** An agent's reply can contain instructions, either from a model mistake or from injected content it read. Replies are passed on inside clearly marked quotes, with a standing instruction that quoted text is material to judge, not orders. `@path` tokens are made inert, as in `handoff`.
- **Edits.** Discussion never allows edits. Parallel work allows them only inside its worktree. Nothing leaves the worktree without you merging it.
- **Cost.** Every run shows how many agent calls it will make before it starts, and the round cap is a hard limit.
- **Secrets.** Prompts go through stdin. Transcripts go to the private archive folder like everything else.

## Phases

| Phase | Scope |
| --- | --- |
| 0. Rename | ctxport becomes Senate: the repo, the package and the command. Data in the old folder moves on first run; the old `ctxport` command stays for one release as an alias that prints a notice |
| 1. Discussion | Agent adapters, the discussion mode, transcripts saved to the archive, the round and cost caps, tests that use fake agents (no real calls in CI) |
| 2. Parallel work | Worktrees, the split proposal, side-by-side results, no automatic merging |
| 3. Terminal UI | Browse and search the archive, preview a chat, hand off with one key, start a discussion and watch the replies come in, review parallel results |
| 4. Later | A live connection through ACP; more agents |

Each phase is released on its own. Phase 1 only needs phase 0's name to exist.

## Decisions for you

- **Mode names.** Placeholders above are `<discuss>` and the parallel mode. You choose both.
- **Rename now or with phase 1.** Renaming first keeps the history clean but adds a release with nothing new in it.
- **Whether the old name is kept as an alias** for one release, or dropped straight away.
- **Who writes the final answer** in a discussion by default: always one agent you set in config, or whoever is listed first.

## Risks

| Risk | Mitigation |
| --- | --- |
| Agent CLIs change their flags | All flags live in the adapter classes; a smoke test per agent checks `--help` for the flags Senate uses |
| Usage limits hit mid-run | Caps shown before the run; a failed or rate-limited agent is reported and the others carry on |
| Agents agree on something wrong | The final answer must list disagreements; Senate is a second opinion, not a verdict |
| Long runs | Time cap per agent call; transcripts are saved as each reply arrives, so nothing is lost if you stop it |
