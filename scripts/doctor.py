#!/usr/bin/env python3
"""Check a project's ai-workflow workspace and its environment.

Checks required scripts, workflow.env, git exclude, optional tools and the
workspace version. Required failures exit 1; warnings do not fail unless
--strict is given. Exit codes: 0 PASS, 1 FAIL, 2 usage.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_USAGE = 2

EXCLUDE_ENTRY = ".claude/ai/"
REQUIRED_SCRIPTS = (
    "verify.sh",
    "preflight.py",
    "e2e_report.py",
    "db_snapshot.py",
    "package_verify.py",
    "flow_check.py",
    "doctor.py",
    "uia_to_cases.py",
    "agent_dag.py",
    "agent_runtime.py",
    "agent_coordinator.py",
)
CONFIG_RE = re.compile(
    r"^(BUILD_[A-Z_]+_CMD|TEST_CMDS|TEST_EXES|GUI_SMOKE_CMD)=(.+)$"
)
LOG_SUFFIXES = {".log", ".md", ".json"}
RUN_DIR_RE = re.compile(r"^\d{8}-\d{6}-\d+$")
CLAUDE_TRIGGERS = ("ai-feature-flow", "ai-debug", "ai-verify", "ai-test-flow")


def _run(command: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(
            command,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError:
        return None


def _find_clang_format() -> str | None:
    env = os.environ.get("CLANG_FORMAT")
    if env and Path(env).is_file():
        return env
    candidates = [
        r"C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Tools/Llvm/x64/bin/clang-format.exe",
        r"C:/Program Files/Microsoft Visual Studio/2022/Professional/VC/Tools/Llvm/x64/bin/clang-format.exe",
        r"C:/Program Files/Microsoft Visual Studio/2022/Enterprise/VC/Tools/Llvm/x64/bin/clang-format.exe",
    ]
    for path in candidates:
        if Path(path).is_file():
            return path
    return shutil.which("clang-format")


def _repo_root() -> Path:
    result = _run(["git", "rev-parse", "--show-toplevel"])
    if result is not None and result.returncode == 0 and result.stdout.strip():
        return Path(result.stdout.strip())
    return Path.cwd()


class Doctor:
    def __init__(self, root: Path, workspace: Path, strict: bool):
        self.root = root
        self.workspace = workspace
        self.strict = strict
        self.checks: list[dict] = []

    def add(self, check_id: str, status: str, message: str) -> None:
        self.checks.append({"id": check_id, "status": status, "message": message})

    def ok(self, check_id: str, message: str) -> None:
        self.add(check_id, "PASS", message)

    def warn(self, check_id: str, message: str) -> None:
        self.add(check_id, "WARN", message)

    def fail(self, check_id: str, message: str) -> None:
        self.add(check_id, "FAIL", message)

    def result(self) -> str:
        statuses = {item["status"] for item in self.checks}
        if "FAIL" in statuses:
            return "FAIL"
        if self.strict and "WARN" in statuses:
            return "FAIL"
        return "PASS"

    def check_python(self) -> None:
        version = "%d.%d.%d" % sys.version_info[:3]
        if sys.version_info >= (3, 10):
            self.ok("python", "Python %s" % version)
        else:
            self.fail("python", "Python %s is older than 3.10" % version)

    def check_bash(self) -> None:
        found = shutil.which("bash")
        if found:
            self.ok("bash", found)
        else:
            self.fail("bash", "bash not found on PATH")

    def check_git(self) -> bool:
        result = _run(["git", "-C", str(self.root), "rev-parse", "--git-dir"])
        if result is None or result.returncode != 0:
            self.warn("git", "not a git repository: %s" % self.root)
            return False
        self.ok("git", "git repository: %s" % self.root)
        return True

    def check_workspace(self) -> None:
        if self.workspace.is_dir():
            self.ok("workspace", str(self.workspace))
        else:
            self.fail("workspace", "missing workspace: %s" % self.workspace)

    def check_scripts(self) -> None:
        for name in REQUIRED_SCRIPTS:
            path = self.workspace / name
            if path.is_file():
                self.ok("script.%s" % name, "present")
            else:
                self.fail("script.%s" % name, "missing: %s" % path)

    def check_config(self) -> None:
        path = self.workspace / "workflow.env"
        if not path.is_file():
            self.fail("config", "missing %s" % path)
            return
        configured = 0
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            self.fail("config", "cannot read %s (%s)" % (path, exc))
            return
        for line in text.splitlines():
            match = CONFIG_RE.match(line.strip())
            if not match:
                continue
            value = match.group(2).strip()
            if value in {"()", '""', "''"}:
                continue
            value = value.strip('"').strip("'")
            if value:
                configured += 1
        if configured:
            self.ok("config", "%d command(s) configured" % configured)
        else:
            self.warn(
                "config",
                "no build/test command configured; verify.sh will report SKIP",
            )

    def check_exclude(self, is_git: bool) -> None:
        if not is_git:
            return
        result = _run(
            ["git", "-C", str(self.root), "rev-parse", "--git-path", "info/exclude"]
        )
        if result is None or result.returncode != 0:
            self.warn("git-exclude", "cannot resolve info/exclude")
            return
        value = result.stdout.strip()
        exclude = Path(value)
        if not exclude.is_absolute():
            exclude = self.root / exclude
        if not exclude.is_file():
            self.warn("git-exclude", "missing %s" % exclude)
        elif EXCLUDE_ENTRY not in exclude.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines():
            self.warn(
                "git-exclude",
                "%s does not contain %s" % (exclude, EXCLUDE_ENTRY),
            )
        else:
            self.ok("git-exclude", "%s contains %s" % (exclude, EXCLUDE_ENTRY))

    def check_tools(self) -> None:
        clang = _find_clang_format()
        if clang:
            self.ok("tool.clang-format", clang)
        else:
            self.warn("tool.clang-format", "clang-format not found; format_changed.py will fail")
        for name in ("powershell", "pwsh"):
            found = shutil.which(name)
            if found:
                self.ok("tool.%s" % name, found)
                break
        else:
            self.warn(
                "tool.powershell",
                "PowerShell not found; UI smoke is Windows-only",
            )
        for name in ("shellcheck", "claude"):
            found = shutil.which(name)
            if found:
                self.ok("tool.%s" % name, found)
            else:
                self.warn("tool.%s" % name, "%s not found" % name)

    def check_version(self) -> None:
        path = self.workspace / "VERSION"
        if path.is_file():
            self.ok(
                "version",
                "workspace %s" % path.read_text(encoding="utf-8").strip(),
            )
        else:
            self.warn("version", "missing %s; rerun init_workspace.sh" % path)

    def check_logs(self) -> None:
        path = self.workspace / "logs"
        if path.is_dir():
            self.ok("logs", str(path))
        else:
            self.warn("logs", "missing %s; verify.sh will create it" % path)

    def check_log_volume(self) -> None:
        path = self.workspace / "logs"
        if not path.is_dir():
            return
        files = [
            item
            for item in path.iterdir()
            if item.is_file() or (item.is_dir() and RUN_DIR_RE.match(item.name))
        ]
        if len(files) > 200:
            self.warn(
                "logs.volume",
                "%d files; consider --prune-logs 30" % len(files),
            )
        else:
            self.ok("logs.volume", "%d file(s)" % len(files))

    def prune_logs(self, days: int) -> None:
        path = self.workspace / "logs"
        if not path.is_dir():
            self.warn("prune", "no logs directory: %s" % path)
            return
        cutoff = time.time() - days * 86400
        removed = 0
        for item in sorted(path.iterdir()):
            if item.is_symlink():
                continue
            if item.is_dir():
                if not RUN_DIR_RE.match(item.name):
                    continue
                try:
                    if item.stat().st_mtime >= cutoff:
                        continue
                    shutil.rmtree(item)
                    removed += 1
                    print("removed: %s" % item)
                except OSError as exc:
                    self.warn("prune", "cannot remove %s (%s)" % (item, exc))
                    return
                continue
            if not item.is_file():
                continue
            if item.suffix.lower() not in LOG_SUFFIXES:
                continue
            try:
                if item.stat().st_mtime >= cutoff:
                    continue
                item.unlink()
                removed += 1
                print("removed: %s" % item)
            except OSError as exc:
                self.warn("prune", "cannot remove %s (%s)" % (item, exc))
                return
        self.ok(
            "prune",
            "removed %d log file(s)/run dir(s) older than %d day(s)" % (removed, days),
        )

    def prune_runs(self, days: int) -> None:
        path = self.workspace / "test-runs"
        if not path.is_dir():
            self.warn("prune-runs", "no test-runs directory: %s" % path)
            return
        cutoff = time.time() - days * 86400
        removed = 0
        for item in sorted(path.iterdir()):
            if item.is_symlink() or not item.is_dir():
                continue
            try:
                if item.stat().st_mtime >= cutoff:
                    continue
                shutil.rmtree(item)
                removed += 1
                print("removed: %s" % item)
            except OSError as exc:
                self.warn("prune-runs", "cannot remove %s (%s)" % (item, exc))
                return
        self.ok(
            "prune-runs",
            "removed %d test run dir(s) older than %d day(s)" % (removed, days),
        )

    def check_artifacts(self) -> None:
        names = [
            name
            for name in ("baseline.md", "plan.md", "ledger.md", "tier1.md")
            if (self.workspace / name).is_file()
        ]
        if names:
            self.ok(
                "artifacts",
                "%s present; run flow_check.py --status" % ", ".join(names),
            )
        else:
            self.warn("artifacts", "no baseline/plan/ledger/tier1 yet")

    def check_claude_rules(self) -> None:
        path = self.root / "CLAUDE.md"
        if not path.is_file():
            self.warn(
                "claude-rules",
                "missing CLAUDE.md; merge templates/CLAUDE.snippet.md",
            )
            return
        try:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            self.warn("claude-rules", "cannot read %s (%s)" % (path, exc))
            return
        missing = [name for name in CLAUDE_TRIGGERS if name not in text]
        if missing:
            self.warn(
                "claude-rules",
                "CLAUDE.md missing workflow triggers: %s; merge templates/CLAUDE.snippet.md"
                % ", ".join(missing),
            )
        else:
            self.ok("claude-rules", "CLAUDE.md mentions workflow triggers")

    def check_test_runs(self) -> None:
        path = self.workspace / "test-runs"
        if not path.is_dir():
            return
        runs = [
            item
            for item in path.iterdir()
            if item.is_dir() and not item.is_symlink()
        ]
        if len(runs) > 20:
            self.warn(
                "test-runs.volume",
                "%d run dir(s); consider --prune-runs 30" % len(runs),
            )
        else:
            self.ok("test-runs.volume", "%d run dir(s)" % len(runs))

    def run(self) -> str:
        self.check_python()
        self.check_bash()
        is_git = self.check_git()
        self.check_workspace()
        self.check_scripts()
        self.check_config()
        self.check_exclude(is_git)
        self.check_tools()
        self.check_version()
        self.check_logs()
        self.check_log_volume()
        self.check_artifacts()
        self.check_claude_rules()
        self.check_test_runs()
        return self.result()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check an ai-workflow workspace and its environment."
    )
    parser.add_argument("--root", help="project root (default: git root or cwd)")
    parser.add_argument("--dir", help="workspace directory (default: <root>/.claude/ai)")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="treat warnings as failures",
    )
    parser.add_argument(
        "--prune-logs",
        type=int,
        metavar="DAYS",
        help="delete .log/.md/.json files and run dirs under logs/ older than DAYS",
    )
    parser.add_argument(
        "--prune-runs",
        type=int,
        metavar="DAYS",
        help="delete test-runs/ run directories older than DAYS",
    )
    parser.add_argument("--json-out", help="write machine-readable results")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    root = Path(args.root).resolve() if args.root else _repo_root()
    workspace = Path(args.dir) if args.dir else root / ".claude" / "ai"
    if not root.is_dir():
        print("missing project root: %s" % root, file=sys.stderr)
        return EXIT_USAGE
    if args.prune_logs is not None and args.prune_logs < 1:
        print("--prune-logs must be at least 1", file=sys.stderr)
        return EXIT_USAGE
    if args.prune_runs is not None and args.prune_runs < 1:
        print("--prune-runs must be at least 1", file=sys.stderr)
        return EXIT_USAGE

    doctor = Doctor(root, workspace, args.strict)
    if args.prune_logs is not None:
        doctor.prune_logs(args.prune_logs)
    if args.prune_runs is not None:
        doctor.prune_runs(args.prune_runs)
    status = doctor.run()
    for item in doctor.checks:
        print("[%s] %s: %s" % (item["status"], item["id"], item["message"]))

    payload = {
        "status": status,
        "root": str(root),
        "workspace": str(workspace),
        "strict": bool(args.strict),
        "checks": doctor.checks,
    }
    if args.json_out:
        out = Path(args.json_out)
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as exc:
            print("cannot write json-out %s: %s" % (out, exc), file=sys.stderr)
            return EXIT_USAGE

    print("RESULT: %s" % status)
    return EXIT_PASS if status == "PASS" else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
