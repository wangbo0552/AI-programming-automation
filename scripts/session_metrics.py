#!/usr/bin/env python3
"""Summarize Claude Code session transcripts: cost, active time, tools,
builds/tests, tokens and subagent runs.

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


BUILD_TOOLS = {
    "msbuild",
    "ninja",
    "make",
    "mingw32-make",
    "gmake",
    "nmake",
    "jom",
}
WRAPPER_TOOLS = {"env", "time", "sudo", "nice", "command", "exec"}
SHELL_WRAPPERS = {"cmd", "powershell", "pwsh", "bash", "sh"}
TOKEN_RE = re.compile(r'"[^"]*"|\'[^\']*\'|\S+')


def split_commands(command: str) -> list[str]:
    """Split on newlines, ;, &&, || and | while ignoring quoted separators."""
    parts = []
    buffer = []
    quote = None
    index = 0
    while index < len(command):
        char = command[index]
        if quote:
            buffer.append(char)
            if char == quote:
                quote = None
            index += 1
            continue
        if char in ("'", '"'):
            quote = char
            buffer.append(char)
            index += 1
            continue
        if char == "\n" or char == ";":
            parts.append("".join(buffer))
            buffer = []
            index += 1
            continue
        if char == "&" and index + 1 < len(command) and command[index + 1] == "&":
            parts.append("".join(buffer))
            buffer = []
            index += 2
            continue
        if char == "|":
            parts.append("".join(buffer))
            buffer = []
            if index + 1 < len(command) and command[index + 1] == "|":
                index += 2
            else:
                index += 1
            continue
        buffer.append(char)
        index += 1
    parts.append("".join(buffer))
    return [part.strip() for part in parts if part.strip()]


def strip_quotes(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"'):
        return token[1:-1]
    return token


def strip_prefixes(tokens: list[str]) -> tuple[str, object]:
    """Drop env assignments and wrappers; return the remaining command."""
    index = 0
    while index < len(tokens):
        token = strip_quotes(tokens[index])
        base = os.path.basename(token).lower()
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", token):
            index += 1
            continue
        if base in WRAPPER_TOOLS:
            index += 1
            continue
        if base in SHELL_WRAPPERS and index + 1 < len(tokens):
            flag = strip_quotes(tokens[index + 1]).lower()
            if flag in ("/c", "/k", "-c", "-command"):
                index += 2
                return "string", strip_quotes(" ".join(tokens[index:]))
        break
    return "tokens", tokens[index:]


def segment_is_build(segment: str) -> bool:
    kind, value = strip_prefixes(TOKEN_RE.findall(segment))
    if kind == "string":
        return command_is_build(str(value))
    tokens = value
    if not tokens:
        return False
    executable = os.path.basename(strip_quotes(tokens[0])).lower()
    if executable.endswith(".exe"):
        executable = executable[:-4]
    if executable in BUILD_TOOLS:
        return True
    if executable == "cmake":
        return any(
            strip_quotes(token).lower() == "--build" for token in tokens[1:]
        )
    return False


def command_is_build(command: str) -> bool:
    return any(segment_is_build(segment) for segment in split_commands(command))


def category(command: str) -> str:
    low = command.lower()
    # Only a real command token counts as a build. Substring matching counted
    # `where msbuild`, grep patterns and log reads as builds.
    if command_is_build(command):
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
        "tokens": collections.Counter(),
    }
    try:
        handle = open(path, encoding="utf-8-sig", errors="replace")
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
            usage = (obj.get("message") or {}).get("usage") or {}
            for key in (
                "input_tokens",
                "output_tokens",
                "cache_read_input_tokens",
                "cache_creation_input_tokens",
            ):
                record["tokens"][key] += usage.get(key) or 0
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


def active_ms(record: dict) -> int:
    """Prefer explicit turn durations; fall back to the transcript time span."""
    if record["active_ms"] > 0:
        return record["active_ms"]
    if record["start"] and record["end"]:
        return int((record["end"] - record["start"]).total_seconds() * 1000)
    return 0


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

    agent_paths = []
    for path in sorted(
        glob.glob(os.path.join(args.root, "*", "subagents", "agent-*.jsonl"))
    ):
        session = os.path.basename(os.path.dirname(os.path.dirname(path)))
        agent_paths.append((path, session))
    for path in sorted(glob.glob(os.path.join(args.root, "agent-*.jsonl"))):
        agent_paths.append((path, "root"))

    agents = []
    for path, session in agent_paths:
        record = analyze(path)
        if not record:
            continue
        day = record["start"].date()
        if since and day < since:
            continue
        if until and day > until:
            continue
        record["session"] = session
        record["agent"] = os.path.basename(path)[:-6]
        agents.append(record)

    total_cost = sum(item["cost"] for item in sessions)
    lines = ["# Claude Code session metrics\n"]
    lines.append(f"- sessions: {len(sessions)}")
    lines.append(f"- cost: ${total_cost:.2f} (client estimate, main sessions only)")
    lines.append(f"- active: {sum(active_ms(item) for item in sessions) / 3600000:.2f} h")
    lines.append(f"- prompts: {sum(item['prompts'] for item in sessions)}")
    lines.append(f"- tool calls: {sum(item['tool_calls'] for item in sessions)}")
    if agents:
        lines.append(f"- subagent runs: {len(agents)}")
        lines.append(f"- subagent tool calls: {sum(item['tool_calls'] for item in agents)}")
    if total_cost == 0 and any(item["tokens"]["output_tokens"] for item in sessions):
        lines.append(
            "- cost note: no cost-state events recorded (e.g. non-Anthropic models); "
            "compare token counts instead."
        )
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
            f"{sum(active_ms(i) for i in items) / 3600000:.2f} | "
            f"{sum(i['prompts'] for i in items)} | {sum(i['tool_calls'] for i in items)} | "
            f"{build} | {test} | {fmt} |"
        )

    lines.append("\n## Sessions\n")
    lines.append("| start | session | cost | active h | prompts | tools | build | test | compact |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for item in sessions:
        lines.append(
            f"| {item['start']:%m-%d %H:%M} | `{item['session'][:8]}` | ${item['cost']:.2f} | "
            f"{active_ms(item) / 3600000:.2f} | {item['prompts']} | {item['tool_calls']} | "
            f"{item['bash']['build']} | {item['bash']['test']} | {item['compactions']} |"
        )

    lines.append("\n## Tokens (main sessions)\n")
    lines.append("| session | input | output | cache read | cache create |")
    lines.append("|---|---:|---:|---:|---:|")
    for item in sessions:
        lines.append(
            f"| `{item['session'][:8]}` | {item['tokens']['input_tokens']} | "
            f"{item['tokens']['output_tokens']} | "
            f"{item['tokens']['cache_read_input_tokens']} | "
            f"{item['tokens']['cache_creation_input_tokens']} |"
        )

    if agents:
        lines.append("\n## Subagents\n")
        lines.append("| session | agent | active h | tools | output tok | cache read |")
        lines.append("|---|---|---:|---:|---:|---:|")
        for item in agents:
            agent_label = item["agent"]
            if agent_label.startswith("agent-"):
                agent_label = agent_label[len("agent-"):]
            lines.append(
                f"| `{item['session'][:8]}` | `{agent_label[:8]}` | "
                f"{active_ms(item) / 3600000:.2f} | {item['tool_calls']} | "
                f"{item['tokens']['output_tokens']} | "
                f"{item['tokens']['cache_read_input_tokens']} |"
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
