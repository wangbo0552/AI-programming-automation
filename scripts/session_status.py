#!/usr/bin/env python3
"""SessionStart hook: inject ai-workflow workspace status for the current project.

Prints nothing when the project has no ai-workflow artifacts, so sessions in
unrelated repositories stay quiet.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ARTIFACTS = ("baseline.md", "plan.md", "ledger.md", "tier1.md")


def _force_utf8_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            continue


def _utf8_child_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def _project_dir() -> Path:
    raw = ""
    try:
        if not sys.stdin.isatty():
            raw = sys.stdin.read()
    except OSError:
        raw = ""
    if raw.strip():
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = {}
        cwd = payload.get("cwd") if isinstance(payload, dict) else None
        if isinstance(cwd, str) and Path(cwd).is_dir():
            return Path(cwd)
    return Path.cwd()


def main() -> int:
    _force_utf8_stdio()
    root = _project_dir()
    workspace = root / ".claude" / "ai"
    if not any((workspace / name).is_file() for name in ARTIFACTS):
        return 0
    script = workspace / "flow_check.py"
    if not script.is_file():
        return 0
    try:
        result = subprocess.run(
            [sys.executable, str(script), "--status"],
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            env=_utf8_child_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return 0
    output = result.stdout.strip()
    if not output:
        return 0
    print(
        "[ai-workflow] workspace artifacts found under .claude/ai. "
        "Current status (flow_check.py --status):"
    )
    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
