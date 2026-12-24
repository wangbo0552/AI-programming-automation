#!/usr/bin/env python3
"""Single-worker coordinator for the schema-1 Agent DAG and Runtime."""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from string import Formatter
from typing import Any, Protocol

SCHEMA = 1
ALLOWED_FIELDS = {"prompt_file", "workdir", "task_id", "task_branch", "attempt"}
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


class CoordinatorError(ValueError):
    """An actionable coordinator failure."""


class AgentAdapter(Protocol):
    adapter_id: str
    def build_command(self, values: dict[str, str]) -> list[str]: ...


def _format_command(template: list[str], values: dict[str, str]) -> list[str]:
    result = []
    for token in template:
        try:
            for _, field, spec, conversion in Formatter().parse(token):
                if field is not None and field not in ALLOWED_FIELDS:
                    raise CoordinatorError("unsupported adapter placeholder: {%s}" % field)
                if spec or conversion:
                    raise CoordinatorError("adapter placeholders do not allow format specs/conversions")
            result.append(token.format_map(values))
        except (KeyError, ValueError) as exc:
            if isinstance(exc, CoordinatorError):
                raise
            raise CoordinatorError("invalid adapter command: %s" % exc) from exc
    return result


class CommandTemplateAdapter:
    def __init__(self, adapter_id: str, command: list[str]):
        self.adapter_id, self.command = adapter_id, command

    def build_command(self, values: dict[str, str]) -> list[str]:
        return _format_command(self.command, values)


def _run(argv: list[str], cwd: Path | None = None, timeout: int | None = None):
    try:
        return subprocess.run(argv, cwd=str(cwd) if cwd else None, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, shell=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CoordinatorError("cannot run %s: %s" % (argv[0], exc)) from exc


def _git(repo: Path, *args: str) -> str:
    result = _run(["git", "-C", str(repo), *args])
    if result.returncode:
        raise CoordinatorError("git %s failed: %s" % (" ".join(args), (result.stderr or result.stdout).strip()))
    return result.stdout.strip()


def _ancestor(repo: Path, old: str, new: str) -> bool:
    result = _run(["git", "-C", str(repo), "merge-base", "--is-ancestor", old, new])
    if result.returncode == 0:
        return True
    if result.returncode == 1:
        return False
    raise CoordinatorError("cannot verify commit ancestry: " + result.stderr.strip())


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CoordinatorError("cannot read %s %s: %s" % (label, path, exc)) from exc
    if not isinstance(value, dict):
        raise CoordinatorError("%s must be a JSON object" % label)
    return value


def _load_adapter(path: Path) -> AgentAdapter:
    cfg = _read_json(path, "adapter config")
    if cfg.get("schema") != SCHEMA:
        raise CoordinatorError("adapter config schema must be 1")
    adapter_id, command = cfg.get("adapter_id"), cfg.get("command")
    if not isinstance(adapter_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", adapter_id):
        raise CoordinatorError("invalid adapter_id")
    if not isinstance(command, list) or not command or any(not isinstance(x, str) or not x for x in command):
        raise CoordinatorError("adapter command must be a non-empty string array")
    return CommandTemplateAdapter(adapter_id, command)


def _runtime(script: Path, state_dir: Path, command: str, *args: str) -> dict[str, Any]:
    result = _run([sys.executable, str(script), command, "--state-dir", str(state_dir), *args])
    if result.returncode:
        raise CoordinatorError("agent_runtime %s failed: %s" % (command, (result.stderr or result.stdout).strip()))
    value = json.loads(result.stdout)
    if not isinstance(value, dict):
        raise CoordinatorError("agent_runtime returned a non-object result")
    return value


def _load_plan(script: Path, plan: Path, repo: Path) -> dict[str, Any]:
    result = _run([sys.executable, str(script), str(plan)], cwd=repo)
    if result.returncode:
        raise CoordinatorError("DAG validation failed: " + (result.stderr or result.stdout).strip())
    value = json.loads(result.stdout)
    if not isinstance(value, dict) or value.get("status") != "PASS":
        raise CoordinatorError("agent_dag did not return PASS")
    return value


def _task_to_run(plan: dict[str, Any], state: dict[str, Any], repo: Path, base: str):
    states = state.get("tasks", {})
    if set(states) != set(plan.get("tasks", {})):
        raise CoordinatorError("Runtime task IDs do not match the DAG; use a new state directory")
    if any(x.get("status") in {"RUNNING", "FIXING"} for x in states.values()):
        return None, "another worker is active"
    for index, wave in enumerate(plan["waves"]):
        entries = [states[x] for x in wave]
        if all(x["status"] == "COMPLETED" for x in entries):
            if any(not _ancestor(repo, x["commit_sha"], base) for x in entries):
                return None, "completed wave %d is not integrated into base" % (index + 1)
            continue
        ready = [x for x in wave if states[x]["status"] == "READY"]
        for task_id in ready:
            deps = plan["tasks"][task_id].get("depends_on", [])
            if all(states[d]["status"] == "COMPLETED" and
                   _ancestor(repo, states[d]["commit_sha"], base) for d in deps):
                return task_id, None
        return None, "wave %d is waiting for task completion or integration" % (index + 1)
    return None, "all tasks are completed and integrated"


def _scope_violations(repo: Path, base: str, head: str, paths: list[str]) -> list[str]:
    if not paths:
        return []
    changed = _git(repo, "diff", "--name-only", "--diff-filter=ACDMRTUXB", base, head).splitlines()
    roots = []
    for item in paths:
        value = item.replace("\\", "/").casefold()
        mode = "tree"
        if value.endswith("/**"):
            value, mode = value[:-3].rstrip("/"), "tree"
        elif value.endswith("/*"):
            value, mode = value[:-2].rstrip("/"), "direct"
        roots.append((value, mode))
    violations = []
    for raw in changed:
        path = raw.replace("\\", "/").casefold()
        allowed = False
        for root, mode in roots:
            if path == root or path.startswith(root + "/") and (
                mode == "tree" or "/" not in path[len(root) + 1:]
            ):
                allowed = True
                break
        if not allowed:
            violations.append(raw)
    return violations


def _stop_tree(proc: subprocess.Popen):
    if proc.poll() is not None:
        return
    if os.name == "nt":
        _run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], timeout=10)
        if proc.poll() is None:
            proc.kill()
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    proc.wait()


def run_next(*, repo: Path, plan_path: Path, state_dir: Path, adapter_config: Path,
             brief_dir: Path, worktree_root: Path, base_ref: str = "HEAD",
             lease_seconds: int = 120, timeout_seconds: int = 0, poll_interval: float = 0.5,
             dag_script: Path | None = None, runtime_script: Path | None = None):
    repo, plan_path, state_dir = repo.resolve(), plan_path.resolve(), state_dir.resolve()
    adapter_config, brief_dir, worktree_root = adapter_config.resolve(), brief_dir.resolve(), worktree_root.resolve()
    dag_script = (dag_script or Path(__file__).with_name("agent_dag.py")).resolve()
    runtime_script = (runtime_script or Path(__file__).with_name("agent_runtime.py")).resolve()
    if not 3 <= lease_seconds <= 86400 or timeout_seconds < 0 or not 0 < poll_interval <= 10:
        raise CoordinatorError("invalid lease, timeout or poll interval")
    if not plan_path.is_file() or not adapter_config.is_file() or not brief_dir.is_dir():
        raise CoordinatorError("plan, adapter config and brief directory must exist")
    if not dag_script.is_file() or not runtime_script.is_file():
        raise CoordinatorError("agent_dag.py and agent_runtime.py must be installed beside coordinator")
    if _git(repo, "status", "--porcelain", "--untracked-files=normal"):
        raise CoordinatorError("primary repository has uncommitted changes")
    base = _git(repo, "rev-parse", "--verify", base_ref + "^{commit}")
    adapter = _load_adapter(adapter_config)
    plan = _load_plan(dag_script, plan_path, repo)
    state = _runtime(runtime_script, state_dir, "reconcile")
    task_id, reason = _task_to_run(plan, state, repo, base)
    if not task_id:
        return {"status": "IDLE", "reason": reason, "base_commit": base}, 3

    brief = (brief_dir / (task_id + ".md")).resolve()
    if brief_dir not in brief.parents or not brief.is_file():
        raise CoordinatorError("missing or unsafe task brief: " + str(brief))
    task = plan["tasks"][task_id]
    branch = task.get("branch") or ("agent/" + task_id)
    attempt = int(state["tasks"][task_id]["attempt"]) + 1
    agent_id = "%s-%d-%s" % (adapter.adapter_id, os.getpid(), uuid.uuid4().hex[:8])
    run_dir = state_dir / "runs" / task_id / ("attempt-%d" % attempt)
    log_path, report_path = run_dir / "agent.log", run_dir / "run.json"
    _runtime(runtime_script, state_dir, "transition", "--task", task_id, "--to", "RUNNING",
             "--agent-id", agent_id, "--lease-seconds", str(lease_seconds))
    started = datetime.now(timezone.utc).isoformat()
    proc = None
    failure = None
    exit_code = None
    workdir = None
    source_sha = None
    try:
        prepared = _run([sys.executable, str(dag_script), str(plan_path), "--repo", str(repo),
                         "--base", base, "--worktree-root", str(worktree_root), "--task", task_id], cwd=repo)
        if prepared.returncode:
            raise CoordinatorError("worktree preparation failed: " + (prepared.stderr or prepared.stdout).strip())
        data = json.loads(prepared.stdout)
        workdir = Path(data["worktrees"][task_id]).resolve()
        if worktree_root not in workdir.parents:
            raise CoordinatorError("prepared worktree escaped worktree root")
        if _git(workdir, "status", "--porcelain", "--untracked-files=normal"):
            raise CoordinatorError("task worktree is not clean")
        if not _ancestor(repo, base, _git(workdir, "rev-parse", "HEAD")):
            raise CoordinatorError("task worktree does not descend from selected base")
        values = {"prompt_file": str(brief), "workdir": str(workdir), "task_id": task_id,
                  "task_branch": branch, "attempt": str(attempt)}
        command = adapter.build_command(values)
        run_dir.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + timeout_seconds if timeout_seconds else None
        heartbeat_every = max(1.0, min(lease_seconds / 3.0, 30.0))
        next_heartbeat = time.monotonic() + heartbeat_every
        with log_path.open("wb") as log:
            proc = subprocess.Popen(command, cwd=str(workdir), stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT, shell=False,
                                    start_new_session=os.name != "nt",
                                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0)
            while proc.poll() is None:
                now = time.monotonic()
                if deadline is not None and now >= deadline:
                    _stop_tree(proc)
                    exit_code, failure = 124, "worker_timeout"
                    break
                if now >= next_heartbeat:
                    _runtime(runtime_script, state_dir, "heartbeat", "--task", task_id,
                             "--lease-seconds", str(lease_seconds))
                    next_heartbeat = now + heartbeat_every
                time.sleep(poll_interval)
            if exit_code is None:
                exit_code = proc.wait()
        source_sha = _git(workdir, "rev-parse", "HEAD")
        dirty = bool(_git(workdir, "status", "--porcelain", "--untracked-files=normal"))
        if exit_code == 0 and not failure:
            if dirty:
                failure = "worker_left_uncommitted_changes"
            elif source_sha == base:
                failure = "worker_exited_successfully_without_creating_a_commit"
            elif not _ancestor(repo, base, source_sha):
                failure = "worker_commit_does_not_descend_from_dispatch_base"
            else:
                violations = _scope_violations(repo, base, source_sha, task.get("paths", []))
                if violations:
                    failure = "worker_modified_paths_outside_declared_write_set: " + ", ".join(violations)
        if failure or exit_code != 0:
            why = failure or ("worker_exit_code_%s" % exit_code)
            _runtime(runtime_script, state_dir, "transition", "--task", task_id, "--to", "FAILED", "--reason", why)
            status = "FAILED"
        else:
            _runtime(runtime_script, state_dir, "transition", "--task", task_id, "--to", "REVIEWING")
            status = "REVIEWING"
        report = {"schema": 1, "task_id": task_id, "attempt": attempt, "agent_id": agent_id,
                  "adapter_id": adapter.adapter_id, "base_commit": base, "source_commit_sha": source_sha,
                  "exit_code": exit_code, "status": status, "failure_reason": why if status == "FAILED" else None,
                  "started_at": started, "finished_at": datetime.now(timezone.utc).isoformat(),
                  "workdir": str(workdir), "log_path": str(log_path)}
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return report, 0 if status == "REVIEWING" else 1
    except Exception as exc:
        if proc is not None and proc.poll() is None:
            _stop_tree(proc)
        reason = str(exc)
        try:
            state_now = _runtime(runtime_script, state_dir, "status")
            if state_now["tasks"][task_id]["status"] in {"RUNNING", "FIXING"}:
                _runtime(runtime_script, state_dir, "transition", "--task", task_id, "--to", "FAILED", "--reason", reason)
        except Exception:
            pass
        raise


def complete_task(*, repo: Path, state_dir: Path, task_id: str, review_record: Path,
                  base_ref: str = "HEAD", runtime_script: Path | None = None):
    repo, state_dir, review_record = repo.resolve(), state_dir.resolve(), review_record.resolve()
    runtime_script = (runtime_script or Path(__file__).with_name("agent_runtime.py")).resolve()
    base = _git(repo, "rev-parse", "--verify", base_ref + "^{commit}")
    state = _runtime(runtime_script, state_dir, "status")
    task = state.get("tasks", {}).get(task_id)
    if task is None or task["status"] != "REVIEWING":
        raise CoordinatorError("task must be REVIEWING before completion")
    runs_dir = state_dir / "runs" / task_id
    reports = sorted(
        runs_dir.glob("attempt-*/run.json"),
        key=lambda path: int(path.parent.name.removeprefix("attempt-")),
    )
    if not reports:
        raise CoordinatorError("no successful worker run report exists")
    report = json.loads(reports[-1].read_text(encoding="utf-8"))
    if report.get("task_id") != task_id or report.get("status") != "REVIEWING" or report.get("exit_code") != 0:
        raise CoordinatorError("latest worker report is not a successful REVIEWING result")
    record = _read_json(review_record, "review record")
    source_sha = report.get("source_commit_sha")
    if not isinstance(source_sha, str) or not SHA_RE.fullmatch(source_sha):
        raise CoordinatorError("worker report has no valid source commit SHA")
    reviewed = record.get("reviewed_commit_sha")
    integrated = record.get("integrated_commit_sha")
    artifact_value = record.get("review_artifact")
    if not isinstance(artifact_value, str) or not artifact_value.strip():
        raise CoordinatorError("review_artifact path is required")
    artifact = Path(artifact_value)
    if record.get("schema") != 1 or record.get("status") != "APPROVED":
        raise CoordinatorError("review record must be schema 1 and APPROVED")
    if record.get("task_id") != task_id or not isinstance(record.get("reviewer_id"), str) or not record["reviewer_id"].strip():
        raise CoordinatorError("review record task_id and reviewer_id are required")
    if not artifact.is_absolute():
        artifact = (repo / artifact).resolve()
    if not artifact.is_file() or not artifact.read_text(encoding="utf-8").strip():
        raise CoordinatorError("review artifact must exist and contain evidence")
    if reviewed != source_sha:
        raise CoordinatorError("reviewed_commit_sha must equal the worker source commit")
    if not isinstance(integrated, str) or not SHA_RE.fullmatch(integrated):
        raise CoordinatorError("integrated_commit_sha must be a 40-character SHA")
    if not _ancestor(repo, source_sha, integrated):
        raise CoordinatorError("integrated commit does not contain the reviewed worker commit")
    if not _ancestor(repo, integrated, base):
        raise CoordinatorError("integrated commit is not contained in selected base")
    final = _runtime(runtime_script, state_dir, "transition", "--task", task_id, "--to", "COMPLETED",
                     "--commit", integrated)
    return {"status": final["tasks"][task_id]["status"], "task_id": task_id,
            "source_commit_sha": source_sha, "integrated_commit_sha": integrated,
            "reviewer_id": record["reviewer_id"], "review_artifact": str(artifact)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run-next")
    for name in ("repo", "plan", "state-dir", "adapter-config", "brief-dir", "worktree-root"):
        run.add_argument("--" + name, type=Path, required=True)
    run.add_argument("--base", default="HEAD")
    run.add_argument("--lease-seconds", type=int, default=120)
    run.add_argument("--timeout-seconds", type=int, default=0)
    run.add_argument("--poll-interval", type=float, default=0.5)
    complete = sub.add_parser("complete")
    complete.add_argument("--repo", type=Path, required=True)
    complete.add_argument("--state-dir", type=Path, required=True)
    complete.add_argument("--task", required=True)
    complete.add_argument("--review-record", type=Path, required=True)
    complete.add_argument("--base", default="HEAD")
    args = parser.parse_args(argv)
    try:
        if args.command == "run-next":
            result, code = run_next(repo=args.repo, plan_path=args.plan, state_dir=args.state_dir,
                                    adapter_config=args.adapter_config, brief_dir=args.brief_dir,
                                    worktree_root=args.worktree_root, base_ref=args.base,
                                    lease_seconds=args.lease_seconds, timeout_seconds=args.timeout_seconds,
                                    poll_interval=args.poll_interval)
        else:
            result = complete_task(repo=args.repo, state_dir=args.state_dir, task_id=args.task,
                                   review_record=args.review_record, base_ref=args.base)
            code = 0
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return code
    except (CoordinatorError, OSError, ValueError, json.JSONDecodeError) as exc:
        print("agent_coordinator: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
