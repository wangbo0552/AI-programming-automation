#!/usr/bin/env python3
"""Audit the branch diff against a base branch.

Flags public API files, tests, docs, large changes, headers and files that
also changed on the base branch.

Usage:
  python behavior_diff.py
  python behavior_diff.py --base origin/main
  python behavior_diff.py --base origin/main --out audit.md
"""
from __future__ import annotations

import argparse
import subprocess
import sys


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="origin/main", help="baseline ref (default: origin/main)")
    parser.add_argument("--include-dir", default="/include/", help="directory segment treated as public API")
    parser.add_argument("--test-prefix", default="tests/", help="path prefix treated as tests")
    parser.add_argument("--large-threshold", type=int, default=200, help="added+deleted lines treated as a large change")
    parser.add_argument("--out", help="write markdown to file")
    args = parser.parse_args()

    base = args.base
    try:
        merge_base = git("merge-base", base, "HEAD").strip()
    except SystemExit:
        print(f"cannot find merge-base with {base}; run git fetch first", file=sys.stderr)
        return 2

    numstat = git("diff", "--numstat", f"{merge_base}..HEAD", "--")
    rows = []
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        add, delete, path = parts
        try:
            added, deleted = int(add), int(delete)
        except ValueError:
            added, deleted = 0, 0
        flags = []
        low = path.lower()
        include_dir = args.include_dir.lower()
        test_prefix = args.test_prefix.lower()
        if include_dir in low:
            flags.append("public-api")
        if low.startswith(test_prefix) or "_test" in low:
            flags.append("test")
        if low.startswith("docs/") or low.endswith(".md"):
            flags.append("docs")
        if added + deleted >= args.large_threshold:
            flags.append("large")
        if path.endswith((".h", ".hpp")) and include_dir not in low:
            flags.append("header")
        concurrent = git("log", "--oneline", f"{merge_base}..{base}", "--", path).strip()
        if concurrent:
            flags.append("base-changed")
        rows.append((added + deleted, added, deleted, path, flags, concurrent))

    rows.sort(reverse=True)
    total_add = sum(r[1] for r in rows)
    total_del = sum(r[2] for r in rows)

    lines = []
    lines.append("# Behavior diff audit\n")
    lines.append(f"- base: `{base}`")
    lines.append(f"- merge-base: `{merge_base}`")
    lines.append(f"- files: {len(rows)}")
    lines.append(f"- lines: +{total_add} / -{total_del}\n")
    lines.append("| file | + | - | flags | base commits touching file |")
    lines.append("|---|---:|---:|---|---|")
    for _, added, deleted, path, flags, concurrent in rows:
        commit_count = len(concurrent.splitlines())
        lines.append(f"| `{path}` | {added} | {deleted} | {', '.join(flags) or '-'} | {commit_count} |")

    lines.append("\n## Files also changed on the base branch\n")
    for _, _, _, path, flags, concurrent in rows:
        if "base-changed" in flags:
            lines.append(f"### `{path}`\n")
            for entry in concurrent.splitlines():
                lines.append(f"- {entry}")
            lines.append("")

    lines.append("## Next steps\n")
    lines.append("- public-api / header / base-changed 文件逐个查调用方，判断行为变化是否必需。")
    lines.append("- large 文件优先看是否混入重构或格式化。")
    lines.append("- 非必需变化默认回退；必需变化写入行为变化矩阵并请用户确认。")

    text = "\n".join(lines)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text)
        print(f"wrote {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
