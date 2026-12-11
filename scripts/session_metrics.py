#!/usr/bin/env python3
"""Summarize Claude Code session transcripts: cost, active time, tools, builds/tests.

Usage:
  python session_metrics.py
  python session_metrics.py --root ~/.claude/projects/<project-slug>
  python session_metrics.py --since 2026-10-01 --out metrics.md
"""
from __future__ import annotations

import argparse
import collections
import datetime
import glob
import json
import os
import re
import subprocess
import sys


def git_root() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return result.stdout.strip()
    except Exception:
        return ""


def default_root() -> str:
    candidates = []
    top = git_root()
    if top:
        candidates.append(top)
        if top.startswith("/"):
            try:
                result = subprocess.run(
                    ["cygpath", "-w", top],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                if result.stdout.strip():
                    candidates.append(result.stdout.strip())
            except Exception:
                pass
    for path in candidates:
        slug = re.sub(r"[:\\/.]", "-", path)
        root = os.path.join(os.path.expanduser("~"), ".claude", "projects", slug)
        if os.path.isdir(root):
            return root
    return ""


def category(command: str) -> str:
    low = command.lower()
    if re.search(r"msbuild|cmake\s+--build|ninja\b|\bmake\b", low):
        return "build"
    if re.search(r"ctest|(?:test|unit)[\w.-]*\.exe", low):
        return "test"
    if "clang-format" in low or "format_changed" in low:
        return "format"
    if low.strip().startswith("git ") or "&& git " in low:
        return "git"
    if re.search(r"^\s*(ls|find|grep|cat|head|tail|sed|awk|wc|du|file)\b", low) or " find " in low or " grep " in low:
        return "search"
    return "other"


def analyze(path: str) -> dict | None:
    record = {
        "session": os.path.basename(path)[:-6],
        "start": None,
        "end": None,
        "cost": 0.0,
        "active_ms": 0,
        "prompts": 0,
        "tool_calls": 0,
        "compactions": 0,
        "tools": collections.Counter(),
        "bash": collections.Counter(),
    }
    try:
        handle = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in handle:
        try:
            obj = json.loads(line)
        except Exception:
            continue
        kind = obj.get("type")
        timestamp = obj.get("timestamp")
        if timestamp:
            try:
                moment = datetime.datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                if record["start"] is None or moment < record["start"]:
                    record["start"] = moment
                if record["end"] is None or moment > record["end"]:
                    record["end"] = moment
            except ValueError:
                pass
        if kind == "cost-state":
            record["cost"] = max(record["cost"], obj.get("totalCostUSD") or 0)
        elif kind == "system" and obj.get("subtype") == "compact_boundary":
            record["compactions"] += 1
        elif kind == "system" and obj.get("subtype") == "turn_duration":
            record["active_ms"] += obj.get("durationMs") or 0
        elif kind == "user":
            message = obj.get("message") or {}
            content = message.get("content")
            is_result = isinstance(content, list) and any(
                isinstance(block, dict) and block.get("type") == "tool_result" for block in content
            )
            if not is_result and (obj.get("origin") or {}).get("kind") == "human":
                record["prompts"] += 1
        elif kind == "assistant":
            for block in (obj.get("message") or {}).get("content") or []:
                if not isinstance(block, dict) or block.get("type") != "tool_use":
                    continue
                name = block.get("name", "?")
                record["tool_calls"] += 1
                record["tools"][name] += 1
                if name == "Bash":
                    record["bash"][category((block.get("input") or {}).get("command", ""))] += 1
    handle.close()
    return record if record["start"] else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=default_root(), help="Claude project transcript directory")
    parser.add_argument("--since", default="")
    parser.add_argument("--until", default="")
    parser.add_argument("--out", help="write markdown to file")
    args = parser.parse_args()

    if not args.root:
        print("cannot infer the Claude project directory", file=sys.stderr)
        print("pass --root ~/.claude/projects/<project-slug>", file=sys.stderr)
        return 2
    if not os.path.isdir(args.root):
        print(f"not a directory: {args.root}", file=sys.stderr)
        return 2

    since = datetime.date.fromisoformat(args.since) if args.since else None
    until = datetime.date.fromisoformat(args.until) if args.until else None

    sessions = []
    for path in glob.glob(os.path.join(args.root, "*.jsonl")):
        if os.path.basename(path).startswith("agent-"):
            continue
        record = analyze(path)
        if not record:
            continue
        day = record["start"].date()
        if since and day < since:
            continue
        if until and day > until:
            continue
        sessions.append(record)

    sessions.sort(key=lambda item: item["start"])
    by_day: dict[datetime.date, list[dict]] = collections.defaultdict(list)
    for record in sessions:
        by_day[record["start"].date()].append(record)

    lines = ["# Claude Code session metrics\n"]
    lines.append(f"- sessions: {len(sessions)}")
    lines.append(f"- cost: ${sum(item['cost'] for item in sessions):.2f} (client estimate)")
    lines.append(f"- active: {sum(item['active_ms'] for item in sessions) / 3600000:.2f} h")
    lines.append(f"- prompts: {sum(item['prompts'] for item in sessions)}")
    lines.append(f"- tool calls: {sum(item['tool_calls'] for item in sessions)}")
    lines.append("")

    lines.append("## By day\n")
    lines.append("| day | sessions | cost | active h | prompts | tools | build | test | format |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for day in sorted(by_day):
        items = by_day[day]
        build = sum(item["bash"]["build"] for item in items)
        test = sum(item["bash"]["test"] for item in items)
        fmt = sum(item["bash"]["format"] for item in items)
        lines.append(
            f"| {day} | {len(items)} | ${sum(i['cost'] for i in items):.2f} | "
            f"{sum(i['active_ms'] for i in items) / 3600000:.2f} | "
            f"{sum(i['prompts'] for i in items)} | {sum(i['tool_calls'] for i in items)} | "
            f"{build} | {test} | {fmt} |"
        )

    lines.append("\n## Sessions\n")
    lines.append("| start | session | cost | active h | prompts | tools | build | test | compact |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for item in sessions:
        lines.append(
            f"| {item['start']:%m-%d %H:%M} | `{item['session'][:8]}` | ${item['cost']:.2f} | "
            f"{item['active_ms'] / 3600000:.2f} | {item['prompts']} | {item['tool_calls']} | "
            f"{item['bash']['build']} | {item['bash']['test']} | {item['compactions']} |"
        )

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
