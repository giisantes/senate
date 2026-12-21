"""Run a coding agent once, without a person at the keyboard, and get its answer.

Each agent is driven through the command-line tool the user already has and is
signed in to, so Senate holds no API keys. The prompt goes in on standard input,
never as an argument, so it does not show up in the process list.

Every agent is started in its read-only mode: a debate may read the project it
runs in, but not change it.
"""

from __future__ import annotations

import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from senate.agents import AGENTS, Agent

DEFAULT_TIMEOUT = 300


def _claude(_last: Path) -> list[str]:
    return ["claude", "-p", "--permission-mode", "plan"]


def _codex(last: Path) -> list[str]:
    # Codex prints progress as it works; its final message is written to a file.
    return [
        "codex",
        "exec",
        "--sandbox",
        "read-only",
        "--skip-git-repo-check",
        "--color",
        "never",
        "--output-last-message",
        str(last),
        "-",
    ]


def _gemini(_last: Path) -> list[str]:
    return ["gemini", "--approval-mode", "plan"]


COMMANDS: dict[Agent, Callable[[Path], list[str]]] = {
    Agent.claude: _claude,
    Agent.codex: _codex,
    Agent.gemini: _gemini,
}


@dataclass(frozen=True)
class Reply:
    agent: Agent
    text: str = ""
    error: str = ""
    seconds: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.error


def ask(agent: Agent, prompt: str, *, timeout: int = DEFAULT_TIMEOUT) -> Reply:
    """One question, one answer. Failures come back as a Reply with `error` set."""
    label = AGENTS[agent].label
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="senate-") as scratch:
        last = Path(scratch) / "last-message.txt"
        try:
            done = subprocess.run(  # noqa: S603 - fixed commands, no shell
                COMMANDS[agent](last),
                input=prompt,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except FileNotFoundError:
            return Reply(agent, error=f"{label} is not installed (no `{agent.value}` command).")
        except subprocess.TimeoutExpired:
            return Reply(agent, error=f"{label} took longer than {timeout} seconds.")
        text = last.read_text(encoding="utf-8") if last.exists() else done.stdout
    seconds = time.monotonic() - started
    if done.returncode != 0:
        reason = (done.stderr or done.stdout).strip().splitlines()[-1:] or ["no output"]
        return Reply(agent, error=f"{label} failed: {reason[0][:300]}", seconds=seconds)
    if not text.strip():
        return Reply(agent, error=f"{label} gave an empty answer.", seconds=seconds)
    return Reply(agent, text=text.strip(), seconds=seconds)
