#!/usr/bin/env python3
"""Format only changed lines, avoiding whole-repository churn.

Usage:
  python format_changed.py                  # worktree + index vs HEAD, plus untracked files
  python format_changed.py --dry-run        # check only, do not write
  python format_changed.py --base main      # branch changes vs the merge-base with main
  python format_changed.py --all            # format whole files (new or small files)
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys

EXTS = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx"}
GLOBS = ["*.c", "*.cc", "*.cpp", "*.cxx", "*.h", "*.hh", "*.hpp", "*.hxx"]
HUNK_RE = re.compile(r"\+(\d+)(?:,(\d+))?")


def git(root: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def find_clang_format() -> str:
    env = os.environ.get("CLANG_FORMAT")
    if env and os.path.isfile(env):
        return env
    candidates = [
        r"C:/Program Files/Microsoft Visual Studio/2022/Community/VC/Tools/Llvm/x64/bin/clang-format.exe",
        r"C:/Program Files/Microsoft Visual Studio/2022/Professional/VC/Tools/Llvm/x64/bin/clang-format.exe",
        r"C:/Program Files/Microsoft Visual Studio/2022/Enterprise/VC/Tools/Llvm/x64/bin/clang-format.exe",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    found = shutil.which("clang-format")
    if found:
        return found
    raise SystemExit("clang-format not found; set CLANG_FORMAT or install clang-format")


def changed_ranges(root: str, base: str | None = None) -> dict[str, list[tuple[int, int]]]:
    revision = f"{base}...HEAD" if base else "HEAD"
    result = git(
        root,
        "diff",
        "--unified=0",
        "--no-color",
        "--diff-filter=ACMR",
        revision,
        "--",
        *GLOBS,
    )
    if result.returncode != 0 and not base:
        # Unborn HEAD (no commits yet): fall back to worktree vs index.
        result = git(
            root,
            "diff",
            "--unified=0",
            "--no-color",
            "--diff-filter=ACMR",
            "--",
            *GLOBS,
        )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip())

    ranges: dict[str, list[tuple[int, int]]] = {}
    current: str | None = None
    for line in result.stdout.splitlines():
        if line.startswith("+++ b/"):
            current = line[6:]
            ranges.setdefault(current, [])
        elif line.startswith("@@") and current:
            match = HUNK_RE.search(line)
            if not match:
                continue
            start = int(match.group(1))
            count = int(match.group(2) or "1")
            if count > 0:
                ranges[current].append((start, start + count - 1))
    return {path: spans for path, spans in ranges.items() if spans}


def untracked_files(root: str) -> list[str]:
    result = git(root, "ls-files", "--others", "--exclude-standard")
    if result.returncode != 0:
        return []
    files = []
    for line in result.stdout.splitlines():
        if os.path.splitext(line)[1].lower() in EXTS:
            files.append(line)
    return files


def run_clang(cf: str, root: str, path: str, spans: list[tuple[int, int]], dry_run: bool) -> int:
    cmd = [cf, "--style=file"]
    if dry_run:
        cmd += ["--dry-run", "--Werror"]
    else:
        cmd += ["-i"]
    for start, end in spans:
        cmd.append(f"--lines={start}:{end}")
    cmd.append(path)
    result = subprocess.run(cmd, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0 and result.stderr.strip():
        sys.stderr.write(result.stderr)
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Format only changed lines")
    parser.add_argument("--dry-run", action="store_true", help="check only, do not write")
    parser.add_argument("--all", action="store_true", help="format whole file instead of changed lines")
    parser.add_argument("--base", help="compare branch changes against this ref (e.g. main)")
    args = parser.parse_args()

    root = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stdout.strip()
    if not root:
        print("not a git repository", file=sys.stderr)
        return 2

    cf = find_clang_format()
    targets = changed_ranges(root, args.base)
    for path in untracked_files(root):
        targets.setdefault(path, [])

    if not targets:
        print("no changed C/C++ files")
        return 0

    failures = 0
    for path, spans in sorted(targets.items()):
        if not os.path.isfile(os.path.join(root, path)):
            continue
        use_spans = [] if args.all or not spans else spans
        rc = run_clang(cf, root, path, use_spans, args.dry_run)
        if rc != 0:
            failures += 1
            print(f"FAIL {path}")
        else:
            label = "whole file" if not use_spans else ", ".join(f"{a}:{b}" for a, b in use_spans)
            print(f"{'check' if args.dry_run else 'format'} {path} [{label}]")

    print(f"\n{len(targets)} file(s), {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
