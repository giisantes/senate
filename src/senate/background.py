"""Keep the archive current without being asked (Linux, systemd user units).

Two triggers start the same one-shot service, which runs `senate sync`:

- a timer, once a day, so Claude Code sessions are copied before Claude Code
  deletes them (`Persistent` makes up for days the machine was off);
- a path unit, whenever the Downloads folder changes, so a new export is
  imported as soon as it lands.

Nothing stays running in between. `senate sync` remembers which export files it
has already imported, so a busy Downloads folder costs almost nothing.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from senate.paths import Layout
from senate.store import atomic_write

NAME = "senate-sync"
PASS_THROUGH = ("SENATE_HOME", "CLAUDE_CONFIG_DIR")


class BackgroundError(Exception):
    """Background syncing can't be turned on or off here."""


def supported() -> bool:
    return sys.platform.startswith("linux") and shutil.which("systemctl") is not None


def unit_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base).expanduser() / "systemd" / "user"


def unit_files(command: Path, downloads: Path) -> dict[str, str]:
    """The three unit files, by file name."""
    env = "".join(
        f'Environment="{name}={os.environ[name]}"\n'
        for name in PASS_THROUGH
        if os.environ.get(name)
    )
    return {
        f"{NAME}.service": (
            "[Unit]\nDescription=Senate: save agent sessions and import new exports\n\n"
            f'[Service]\nType=oneshot\n{env}ExecStart="{command}" sync --downloads "{downloads}"\n'
        ),
        f"{NAME}.timer": (
            "[Unit]\nDescription=Senate: daily sync\n\n"
            "[Timer]\nOnCalendar=daily\nPersistent=true\nRandomizedDelaySec=15min\n\n"
            "[Install]\nWantedBy=timers.target\n"
        ),
        f"{NAME}.path": (
            "[Unit]\nDescription=Senate: import exports as they are downloaded\n\n"
            f"[Path]\nPathChanged={downloads}\nUnit={NAME}.service\n\n"
            "[Install]\nWantedBy=default.target\n"
        ),
    }


def _systemctl(*args: str) -> None:
    systemctl = shutil.which("systemctl")
    if systemctl is None:
        raise BackgroundError("systemctl was not found.")
    result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        [systemctl, "--user", *args], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise BackgroundError(result.stderr.strip() or f"systemctl {' '.join(args)} failed")


def _command() -> Path:
    found = shutil.which("senate")
    return Path(found if found else sys.argv[0]).resolve()


def turn_on(downloads: Path) -> list[Path]:
    """Write the units and start the timer and the folder watch. Safe to repeat."""
    if not supported():
        raise BackgroundError("Background syncing needs Linux with systemd.")
    written = []
    for name, text in unit_files(_command(), downloads.expanduser().resolve()).items():
        path = unit_dir() / name
        atomic_write(path, text)
        written.append(path)
    _systemctl("daemon-reload")
    _systemctl("enable", "--now", f"{NAME}.timer", f"{NAME}.path")
    return written


def turn_off() -> bool:
    """Stop and remove the units. Returns whether there was anything to remove."""
    paths = [unit_dir() / f"{NAME}.{kind}" for kind in ("service", "timer", "path")]
    if not any(path.exists() for path in paths):
        return False
    if supported():
        _systemctl("disable", "--now", f"{NAME}.timer", f"{NAME}.path")
    for path in paths:
        path.unlink(missing_ok=True)
    if supported():
        _systemctl("daemon-reload")
    return True


def is_on() -> bool:
    return (unit_dir() / f"{NAME}.timer").exists()


# Which exports have been imported -----------------------------------------------


def _seen_file(layout: Layout) -> Path:
    return layout.root / "imported-exports.json"


def _stamp(path: Path) -> list[int]:
    stat = path.stat()
    return [stat.st_mtime_ns, stat.st_size]


def already_imported(layout: Layout, export: Path) -> bool:
    try:
        seen = json.loads(_seen_file(layout).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(seen, dict) and seen.get(str(export)) == _stamp(export)


def mark_imported(layout: Layout, export: Path) -> None:
    try:
        seen = json.loads(_seen_file(layout).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seen = {}
    if not isinstance(seen, dict):
        seen = {}
    seen[str(export)] = _stamp(export)
    atomic_write(_seen_file(layout), json.dumps(seen, indent=2) + "\n")
