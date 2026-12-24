#!/usr/bin/env python3
"""Validate and schedule independent coding-agent tasks from a JSON DAG.

This tool plans work; it does not launch model-specific subagents. Each task
gets an isolated Git worktree when requested. Shared-path tasks are serialized.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


def load_plan(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
        raise ValueError("plan must be an object containing a tasks array")
    return data


def validate(tasks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError("each task must be an object")
        task_id = task.get("id")
        if not isinstance(task_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", task_id):
            raise ValueError("task id must use letters, digits, underscore or hyphen")
        if task_id in by_id:
            raise ValueError("duplicate task id: " + task_id)
        deps = task.get("depends_on", [])
        paths = task.get("paths", [])
        if not isinstance(deps, list) or not all(isinstance(x, str) for x in deps):
            raise ValueError("depends_on must be a string array: " + task_id)
        if not isinstance(paths, list) or not all(isinstance(x, str) for x in paths):
            raise ValueError("paths must be a string array: " + task_id)
        by_id[task_id] = {**task, "depends_on": deps, "paths": paths}
    for task_id, task in by_id.items():
        unknown = set(task["depends_on"]) - by_id.keys()
        if unknown:
            raise ValueError("%s has unknown dependencies: %s" % (task_id, ", ".join(sorted(unknown))))
        if task_id in task["depends_on"]:
            raise ValueError("task cannot depend on itself: " + task_id)
    return by_id


def schedule(by_id: dict[str, dict[str, Any]]) -> list[list[str]]:
    remaining = set(by_id)
    completed: set[str] = set()
    waves: list[list[str]] = []
    while remaining:
        ready = sorted(x for x in remaining if set(by_id[x]["depends_on"]) <= completed)
        if not ready:
            raise ValueError("dependency cycle detected among: " + ", ".join(sorted(remaining)))
        # Tasks with overlapping declared paths must not share a parallel wave.
        wave: list[str] = []
        claimed: set[str] = set()
        for task_id in ready:
            paths = set(by_id[task_id]["paths"])
            # An undeclared write set is unknown, therefore serialize it.
            if not paths and wave:
                continue
            if not paths and wave:
                continue
            if paths & claimed:
                continue
            wave.append(task_id)
            claimed.update(paths)
            if not paths:
                break
        if not wave:
            raise ValueError("unable to form a safe execution wave")
        waves.append(wave)
        completed.update(wave)
        remaining.difference_update(wave)
    return waves


def create_worktree(repo: Path, task: dict[str, Any], base: str, root: Path) -> Path:
    task_id = task["id"]
    branch = task.get("branch", "agent/" + task_id)
    if not isinstance(branch, str) or not branch or branch.startswith("-"):
        raise ValueError("invalid branch for task " + task_id)
    if Path(branch).is_absolute() or ".." in Path(branch).parts:
        raise ValueError("branch must be a safe relative name: " + branch)
    target = (root / task_id).resolve()
    root_resolved = root.resolve()
    if target == root_resolved or root_resolved not in target.parents:
        raise ValueError("worktree path escapes worktree root")
    if target.exists():
        raise ValueError("worktree path already exists: " + str(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-b", branch,
                    str(target), base], check=True)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="JSON task DAG")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--base", default="HEAD")
    parser.add_argument("--worktree-root", type=Path)
    args = parser.parse_args(argv)
    try:
        plan = load_plan(args.plan)
        by_id = validate(plan["tasks"])
        waves = schedule(by_id)
        output: dict[str, Any] = {"status": "PASS", "waves": waves, "tasks": by_id}
        if args.worktree_root:
            output["worktrees"] = {}
            for wave in waves:
                for task_id in wave:
                    output["worktrees"][task_id] = str(
                        create_worktree(args.repo.resolve(), by_id[task_id],
                                        args.base, args.worktree_root.resolve()))
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, json.JSONDecodeError, subprocess.CalledProcessError) as exc:
        print("agent_dag: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
