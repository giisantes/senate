# Plan: how the lead agent picks who does a task

Status: design only, 21 December 2026. Nothing here is built. It fills in one gap in [the Senate plan](senate-plan.md): that plan says a lead agent can route work when you turn routing on, but not *how* it decides which agent gets a task. This is that part.

## What routing has to get right

1. **Respect what you said.** If you name an agent, that agent does it. Routing only decides when you didn't.
2. **Keep work moving when you hit a limit.** The reason Senate exists is that you run out of Claude usage mid-task. Routing should notice a rate-limited agent and send work elsewhere, not fail.
3. **Be explainable in one line.** Every routed task says who got it and why, in words you can check ("Codex: you marked it for tests, and Claude Code is rate-limited").
4. **Be hard to steer by injected text.** The lead's choice must not depend on anything another agent wrote or on file contents, only on your request and your own settings. Otherwise a poisoned README could route your work to the agent an attacker prefers.
5. **Stay boring and testable.** A rule you can read beats a model's mood. The model's judgment is a last step, not the first.

## Options considered

| Option | How it decides | For | Against |
| --- | --- | --- | --- |
| A. Let the lead model choose freely | The lead reads the task and a short description of each agent and picks | Flexible, no rules to write | Unpredictable, can't be unit-tested, and anything in the lead's context can sway it (point 4) |
| B. Rules first, model last | Fixed checks filter and rank agents; the model only breaks ties or classifies the task | Predictable, testable, explainable, injection can't reach the rules | You write a little config; the rules are only as good as your notes |
| C. Learn from history | Score agents by how their past routed tasks went | Gets better with use | Needs history first, and "went well" is hard to measure |

**Proposal: B now, with the logging that makes C possible later.** C should only ever *suggest* changes to your settings, never change routing by itself, so a bad week of results can't quietly reshape it.

## How a task gets routed

```
your request ──▶ 1. named an agent? ──yes──▶ that agent
                        │ no
                        ▼
                 2. sensitive task? ──yes──▶ the lead does it, or asks you
                        │ no
                        ▼
                 3. filter: installed, signed in, not rate-limited,
                    allowed in this folder
                        │
                        ▼
                 4. rank: your notes for this kind of task,
                    then spread usage, then track record
                        │
                        ▼
                 5. tie or nothing left ──▶ the lead does it itself
                        │
                        ▼
                 6. say who and why, log it, run it with the caps
```

### 1. You named an agent

"Get Codex to write the tests" goes to Codex, full stop, as long as it passes the filter in step 3. If it doesn't (say Codex is rate-limited), the lead tells you and asks instead of silently picking someone else.

### 2. Sensitive tasks stay with the lead

Some work shouldn't be handed off without you: anything that pushes, deletes files outside a worktree, changes CI or deploy settings, or touches secrets. The lead does these itself or asks you first. This is also where the open question in the Senate plan lands (whether routed tasks may push); this design assumes **no** until you decide otherwise.

The task's kind is worked out once, from your request alone. This is the only place the model is used for judgment, and its only output is a label from a fixed list (below), so injected text can at worst pick the wrong label, not invent an action.

### 3. Filter

An agent is out if any of these hold:

- its CLI isn't installed, or isn't signed in (checked once per session, not per task);
- it returned a rate-limit or usage-limit error recently (it cools down for a while you set, then is tried again);
- you've excluded it for this folder (for example a client project where only Claude Code is allowed);
- the task needs edits and the agent has no write permission in this folder.

### 4. Rank

What's left is ranked by, in order:

1. **Your notes.** You tag agents with kinds of work you trust them for. Senate ships with no opinions about which model is "better at" what; the defaults are empty, because that changes every few months and your experience beats a guess baked into the code.
2. **Spreading usage.** Among equals, prefer the agent you've used least in the last few hours, so you hit limits later. This is the feature most likely to matter day to day.
3. **Track record.** Only a tie-breaker, and only once there's history (see Logging).

### 5. Fall back to the lead

If nothing is left, or two agents are still level, the lead does the task itself. Handing work off should only happen when there's a reason to.

### 6. Say it, log it, run it

The lead prints one line before starting: who, why, and the caps for the run. Every routed task is logged to the archive, so you can search "what did Codex do this week" like any other history.

## Task kinds

A short, fixed list, so rules can refer to it and tests can cover it:

| Kind | Example request |
| --- | --- |
| `question` | "Why does this test hang?" (no edits) |
| `review` | "Check this diff for bugs" (no edits) |
| `tests` | "Add tests for the parser" |
| `code` | "Add a --json flag to view" |
| `docs` | "Update the README for the new flag" |
| `research` | "What changed in the Gemini CLI flags?" |
| `sensitive` | push, delete, CI or deploy config, secrets |

These names are placeholders; pick your own before anything is built.

## Settings (sketch)

```toml
[routing]
enabled = false          # off until you turn it on, as in the Senate plan
lead = "claude"
cooldown = "30m"         # how long a rate-limited agent sits out

[agents.codex]
good_for = ["tests", "review"]

[agents.gemini]
good_for = ["research", "docs"]

[folders."~/projects/client-x"]
only = ["claude"]        # nothing else runs here
```

## Logging (what makes option C possible later)

For each routed task, append one record to the archive: when, the request, the kind, who got it, why, how long it took, and how it ended (finished, failed, rate-limited, stopped by you). Two signals are cheap and honest enough to use later: **did the tests pass afterwards**, and **did you revert or redo the work within a day**. Anything fuzzier (asking a model to grade the work) is easy to game and should stay out.

## Security

- **Routing reads only your request and your settings.** Not other agents' replies, not file contents, not the archive. That is what stops injected text from steering who gets the work. The task-kind label is the single model call, and it can only return a label from the fixed list.
- **Routed agents can't route.** An agent working on a routed task runs with routing off, so one hijacked agent can't fan out work to the others.
- **No pushing by default** (step 2), and the caps from the Senate plan apply to every routed run.
- **The hijacked-lead risk from the Senate plan still stands.** This design narrows what a hijacked lead can do (sensitive work never leaves it, routed agents can't route) but doesn't remove it. It belongs in the threat model before phase 2 is built.

## Testing

Everything up to step 6 is pure logic over the request label, the settings and each agent's state, so it can be tested with fake agents and no real CLI calls: a named agent that's rate-limited, a folder that allows only one agent, two agents tied on notes and usage, a sensitive task, and so on.

## Decisions for you

- **Names:** "lead", "routing", the task-kind labels and the settings keys are all working names. Some alternatives for "lead": chair, speaker, conductor.
- **Pushing:** may a routed task ever push, or only commit and leave pushing to you? This design assumes no.
- **Cooldown:** a fixed time, or wait until the agent's next reset time when its error message says when that is?
- **Usage spreading:** on by default, or only when an agent is close to its limit?
