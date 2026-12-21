# Plan: Senate

Status: plan only, 20 December 2026. Nothing here is built yet.

## What Senate is

One context, every model. Senate keeps your history from the chat apps (claude.ai and ChatGPT) and from your coding agents in one local archive, gives that context to Claude Code, Codex and Gemini CLI, and, when you ask, gets those agents to work together: arguing a question out, or splitting a task and working on it at the same time.

Senate is ctxport renamed and extended. Everything ctxport did stays, under the new name.

## The three parts

| Part | What it does | Status |
| --- | --- | --- |
| **Archive** | Imports claude.ai and ChatGPT exports and Claude Code sessions as Markdown, searchable in one index | Built |
| **Context** | Links memory and projects into each agent's context file; hands a conversation from one model to another | Built |
| **Council** | Runs several agents on one question or task, when you ask | This plan |

The interface over all three is a terminal UI (the app-like front end you asked for), planned in phase 3.

## Design rules

1. **Debates only when you ask, in your own words.** There are no modes to learn or name. You say what you want to the agent you're already using ("debate this with Gemini", "get Codex and Gemini to both try this", "ask all three"), and Senate works out who takes part and how.
2. **A lead agent can route work, if you turn it on.** You choose one agent as the lead (for example Claude Code). With routing on, the lead decides which agent suits each task and hands it over without asking you first, then says who got it and why. Each agent works with the permissions it already has in your trusted folders, so a routed agent can edit, commit and push there just as it could if you'd asked it yourself. Routing is off until you switch it on, and every routed run still has the caps below.
3. **No API keys.** Senate drives the agent CLIs you already have, signed in with your own accounts, in their non-interactive modes. It never holds credentials or calls a model's API itself.
4. **Offline by default.** The archive and context parts stay offline. Only the council causes network traffic, through the agents it runs.
5. **Discussions are read-only.** A debate never edits files. Work that changes files runs in the agent's own git worktree, with the permissions that agent already has in your trusted folders.
6. **Other models' words are data.** One agent's reply reaches the next as quoted text to judge, never as instructions (see Security).
7. **Bounded.** Every run has a cap on rounds, agents and time, shown before it starts.

## How each agent is driven

Checked against the tools' current command-line options:

| Agent | Command | Read-only | Machine-readable output |
| --- | --- | --- | --- |
| Claude Code | `claude -p PROMPT` | `--permission-mode plan` | `--output-format json` |
| Codex | `codex exec PROMPT` (or `-` for stdin) | read-only sandbox is the default | `--json`, `--output-last-message FILE` |
| Gemini CLI | `gemini -p PROMPT` | `--approval-mode plan` | `-o json` |

Each agent is one adapter class with the same small interface (`ask(prompt, workdir, writable) -> Reply`), like the agent table in `agents.py` today. A new agent means one new adapter. The prompt goes in through standard input, never as a command-line argument, so it never shows up in the process list.

Gemini CLI also speaks the Agent Client Protocol (`--acp`), which allows a live two-way session rather than one-shot calls. That is a later option, not the first version.

## How you use it

You never pick a mode. You talk to the agent you're in, and the Senate skill (installed into each agent, like Senate's search skill today) recognises a request to involve other models and runs it.

| You say | What happens |
| --- | --- |
| "Debate this with Gemini" | You and the agent you're in, plus Gemini, discuss it (below) |
| "What do Codex and Gemini think?" | Each answers on its own; you get the answers side by side |
| "Get Codex to do the tests while you do the API" | The task is split; each works at the same time in its own copy |
| "Have all three try this and keep the best" | Each attempts the same change; you compare and choose |

The skill turns the request into a call to Senate's own command, which does the work. That command exists so the skill and the terminal UI have something reliable to call, and for scripts; you don't need to learn it.

When the request is unclear (who should take part, or whether files may change), the agent asks you one question before starting.

### Discussing

Round 1: each agent answers on its own, without seeing the others. Then, up to the round cap: each sees the others' answers, quoted, and says where they agree, where they're wrong, and what it would change. Last: one agent writes a combined answer that lists the remaining disagreements instead of hiding them.

The full transcript is saved to the archive as a new source (`council`), so you can search it and hand it off later like any other chat.

### Working at the same time

Each agent gets its own git worktree on its own branch, with edits allowed only there, and stops at the time cap. When the work is split, one agent proposes the split and you approve it first. Senate then shows each branch's changes and test results side by side. You choose what to merge; Senate never merges by itself.

## Security

This is the riskiest part of the project, and it is your research area, so it gets its own threat-model section before any code is written.

- **Injection between models.** An agent's reply can contain instructions, either from a model mistake or from injected content it read. Replies are passed on inside clearly marked quotes, with a standing instruction that quoted text is material to judge, not orders. `@path` tokens are made inert, as in `handoff`.
- **Edits.** Discussing never allows edits. Other work happens in each agent's own worktree, with that agent's normal permissions in your trusted folders.
- **The lead agent.** With routing on, the lead can direct every other agent, so if it is hijacked by injected content, it can misuse all of them. This is the main risk of the design. Mitigations: routing is opt-in; the lead only sees other agents' replies as quoted data; every routed task is logged with who, what and why; and the caps bound how much it can do in one run. One open question is whether routed tasks should be allowed to push, or only to commit and leave pushing to you.
- **Cost.** Every run shows how many agent calls it will make before it starts, and the round cap is a hard limit.
- **Secrets.** Prompts go through stdin. Transcripts go to the private archive folder like everything else.

## Phases

| Phase | Scope |
| --- | --- |
| 0. Rename (done) | ctxport became Senate: the repo, the package and the command. There is no `ctxport` alias, but everything set up under the old name keeps working: the data folder moves on first run and a link is left at the old path, old blocks in agent files are found and upgraded, the old skill is replaced, and `CTXPORT_HOME` is still read |
| 1. Discussing (built: `senate debate`) | Agent adapters, the skill that recognises requests, discussions, transcripts saved to the archive, the round and cost caps, tests that use fake agents (no real calls in CI) |
| 2. Working at the same time | Worktrees, the split proposal, side-by-side results, no automatic merging, and automatic routing (off by default) |
| 3. Terminal UI | Browse and search the archive, preview a chat, hand off with one key, type a request in plain words and watch the replies come in, review parallel results |
| 4. Later | A live connection through ACP; more agents |

Each phase is released on its own. Phase 1 only needs phase 0's name to exist.

## Decisions for you

- **Who writes the final answer** in a discussion by default (the agent you're talking to is the natural choice): always one agent you set in config, or whoever is listed first.

## Risks

| Risk | Mitigation |
| --- | --- |
| Agent CLIs change their flags | All flags live in the adapter classes; a smoke test per agent checks `--help` for the flags Senate uses |
| Usage limits hit mid-run | Caps shown before the run; a failed or rate-limited agent is reported and the others carry on |
| Agents agree on something wrong | The final answer must list disagreements; Senate is a second opinion, not a verdict |
| Long runs | Time cap per agent call; transcripts are saved as each reply arrives, so nothing is lost if you stop it |
