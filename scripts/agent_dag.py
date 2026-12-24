#!/usr/bin/env python3
"""Validate a task DAG and prepare isolated Git worktrees safely.

The planner does not launch agents or integrate dependent task branches.
Independent tasks in the first ready wave may share a base commit. A dependent
task must be prepared explicitly after its prerequisites have been integrated.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any


PLAN_SCHEMA = 1
_ALLOWED_PLAN_KEYS = {"schema", "tasks"}
_ALLOWED_TASK_KEYS = {"id", "depends_on", "paths", "branch"}


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise ValueError("git %s failed: %s" % (" ".join(args), detail))
    return result


def _normalize_write_path(raw: str) -> str:
    if not raw.strip():
        raise ValueError("write paths cannot be empty")
    value = raw.strip().replace("\\", "/")
    if value.startswith("/") or re.match(r"^[A-Za-z]:", value):
        raise ValueError("write paths must be repository-relative: " + raw)
    if value.startswith("!") or any(char in value for char in "[]?!"):
        raise ValueError("unsupported write-path pattern: " + raw)
    if "**" in value and not value.endswith("/**"):
        raise ValueError("** is supported only as a trailing /**: " + raw)
    if "*" in value and not (value.endswith("/**") or value.endswith("/*")):
        raise ValueError("wildcards are supported only as trailing /* or /**: " + raw)
    if value.endswith("/**"):
        value = value[:-3]
    elif value.endswith("/*"):
        value = value[:-2]
    parts = PurePosixPath(value).parts
    if any(part == ".." for part in parts):
        raise ValueError("write paths cannot contain '..': " + raw)
    normalized = "/".join(part for part in parts if part not in ("", "."))
    if not normalized:
        raise ValueError("write path cannot refer to the repository root: " + raw)
    # Case-folding is deliberately conservative for Windows workspaces.
    return normalized.rstrip("/").casefold()


def _paths_overlap(left: str, right: str) -> bool:
    return (
        left == right
        or left.startswith(right + "/")
        or right.startswith(left + "/")
    )


def load_plan(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("plan must be a JSON object")
    unknown = set(data) - _ALLOWED_PLAN_KEYS
    if unknown:
        raise ValueError("unknown plan fields: " + ", ".join(sorted(unknown)))
    if data.get("schema") != PLAN_SCHEMA:
        raise ValueError("plan schema must be %d" % PLAN_SCHEMA)
    if not isinstance(data.get("tasks"), list) or not data["tasks"]:
        raise ValueError("plan must contain a non-empty tasks array")
    return data


def validate(tasks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError("each task must be an object")
        unknown = set(task) - _ALLOWED_TASK_KEYS
        if unknown:
            raise ValueError("unknown task fields: " + ", ".join(sorted(unknown)))
        task_id = task.get("id")
        if not isinstance(task_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", task_id):
            raise ValueError("task id must use letters, digits, underscore or hyphen")
        if task_id in by_id:
            raise ValueError("duplicate task id: " + task_id)
        deps = task.get("depends_on", [])
        paths = task.get("paths", [])
        branch = task.get("branch")
        if not isinstance(deps, list) or not all(isinstance(x, str) and x for x in deps):
            raise ValueError("depends_on must be a non-empty-string array: " + task_id)
        if len(deps) != len(set(deps)):
            raise ValueError("duplicate dependencies for task: " + task_id)
        if not isinstance(paths, list) or not all(isinstance(x, str) for x in paths):
            raise ValueError("paths must be a string array: " + task_id)
        if branch is not None and (not isinstance(branch, str) or not branch.strip()):
            raise ValueError("branch must be a non-empty string: " + task_id)
        normalized_paths = sorted({_normalize_write_path(path) for path in paths})
        by_id[task_id] = {
            **task,
            "depends_on": deps,
            "paths": paths,
            "_normalized_paths": normalized_paths,
        }
    for task_id, task in by_id.items():
        unknown = set(task["depends_on"]) - by_id.keys()
        if unknown:
            raise ValueError(
                "%s has unknown dependencies: %s"
                % (task_id, ", ".join(sorted(unknown)))
            )
        if task_id in task["depends_on"]:
            raise ValueError("task cannot depend on itself: " + task_id)
    return by_id


def schedule(by_id: dict[str, dict[str, Any]]) -> list[list[str]]:
    remaining = set(by_id)
    completed: set[str] = set()
    waves: list[list[str]] = []
    while remaining:
        ready = sorted(
            task_id
            for task_id in remaining
            if set(by_id[task_id]["depends_on"]) <= completed
        )
        if not ready:
            raise ValueError(
                "dependency cycle detected among: " + ", ".join(sorted(remaining))
            )
        wave: list[str] = []
        claimed: list[str] = []
        for task_id in ready:
            paths = by_id[task_id]["_normalized_paths"]
            # An unknown write set is exclusive: it cannot share a wave.
            if not paths and wave:
                continue
            if any(_paths_overlap(path, used) for path in paths for used in claimed):
                continue
            wave.append(task_id)
            claimed.extend(paths)
            if not paths:
                break
        if not wave:
            raise ValueError("unable to form a safe execution wave")
        waves.append(wave)
        completed.update(wave)
        remaining.difference_update(wave)
    return waves


def _worktree_records(repo: Path) -> dict[str, dict[str, str]]:
    result = _git(repo, "worktree", "list", "--porcelain")
    records: dict[str, dict[str, str]] = {}
    current: dict[str, str] = {}
    for line in result.stdout.splitlines() + [""]:
        if not line:
            if "worktree" in current:
                records[str(Path(current["worktree"]).resolve())] = current
            current = {}
            continue
        key, _, value = line.partition(" ")
        current[key] = value
    return records


def _assert_clean_repository(repo: Path) -> None:
    status = _git(repo, "status", "--porcelain", "--untracked-files=all")
    if status.stdout.strip():
        raise ValueError(
            "repository has uncommitted changes; commit or stash them before "
            "creating agent worktrees"
        )


def create_worktree(repo: Path, task: dict[str, Any], base: str, root: Path) -> Path:
    repo = repo.resolve()
    top = _git(repo, "rev-parse", "--show-toplevel").stdout.strip()
    if not top:
        raise ValueError("cannot determine repository root")
    repo = Path(top).resolve()
    _assert_clean_repository(repo)

    task_id = task["id"]
    branch = task.get("branch") or "agent/" + task_id
    branch_check = _git(repo, "check-ref-format", "--branch", branch, check=False)
    if branch_check.returncode != 0:
        raise ValueError("invalid Git branch name for task %s: %s" % (task_id, branch))

    base_result = _git(repo, "rev-parse", "--verify", base + "^{commit}", check=False)
    if base_result.returncode != 0:
        raise ValueError("base ref does not resolve to a commit: " + base)
    base_sha = base_result.stdout.strip()

    root = root.resolve()
    target = (root / task_id).resolve()
    if target == root or root not in target.parents:
        raise ValueError("worktree path escapes worktree root")
    records = _worktree_records(repo)
    target_key = str(target)
    existing = records.get(target_key)
    if existing:
        expected_branch = "refs/heads/" + branch
        if existing.get("branch") == expected_branch:
            return target
        raise ValueError("worktree path is already registered to another branch: " + str(target))
    if target.exists() or target.is_symlink():
        raise ValueError("worktree target already exists and is not the expected worktree: " + str(target))

    branch_exists = _git(
        repo, "show-ref", "--verify", "--quiet", "refs/heads/" + branch, check=False
    )
    if branch_exists.returncode == 0:
        raise ValueError("branch already exists; refusing to reuse it implicitly: " + branch)

    root.mkdir(parents=True, exist_ok=True)
    _git(repo, "worktree", "add", "-b", branch, str(target), base_sha)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path, help="schema-1 JSON task DAG")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--base", help="commit/ref used as the worktree base")
    parser.add_argument("--worktree-root", type=Path)
    parser.add_argument(
        "--task",
        help="create a worktree for exactly this task; use an integrated base for dependent tasks",
    )
    args = parser.parse_args(argv)

    try:
        plan = load_plan(args.plan)
        by_id = validate(plan["tasks"])
        waves = schedule(by_id)
        output: dict[str, Any] = {
            "status": "PASS",
            "schema": PLAN_SCHEMA,
            "waves": waves,
            "tasks": {
                task_id: {key: value for key, value in task.items() if not key.startswith("_")}
                for task_id, task in by_id.items()
            },
        }
        if args.task and not args.worktree_root:
            raise ValueError("--task requires --worktree-root")
        if args.worktree_root:
            if not args.base:
                raise ValueError("--base is required when creating worktrees")
            if args.task:
                if args.task not in by_id:
                    raise ValueError("unknown task: " + args.task)
                selected = [args.task]
            else:
                # Only the first ready wave can safely share one common base.
                selected = waves[0]
            output["worktrees"] = {
                task_id: str(
                    create_worktree(
                        args.repo,
                        by_id[task_id],
                        args.base,
                        args.worktree_root,
                    )
                )
                for task_id in selected
            }
            output["prepared_tasks"] = selected
            output["note"] = (
                "Dependent tasks require an explicitly integrated --base and --task."
                if args.task
                else "Prepared only the first ready wave; integrate it before preparing dependent waves."
            )
        elif args.base or args.task:
            raise ValueError("--base and --task are valid only with --worktree-root")
        print(json.dumps(output, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("agent_dag: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
