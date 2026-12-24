#!/usr/bin/env python3
"""Durable local task runtime for the optional agent DAG workflow.

The append-only event log is authoritative. state.json is a rebuildable projection.
This module manages task lifecycle only; it never launches agents or merges code.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = 1
ACTIVE = {"RUNNING", "REVIEWING", "FIXING"}
_LOCAL_LOCKS: dict[str, threading.RLock] = {}
_LOCAL_LOCKS_GUARD = threading.Lock()
TRANSITIONS = {
    "READY": {"RUNNING", "CANCELLED"},
    "RUNNING": {"REVIEWING", "FAILED", "CANCELLED"},
    "REVIEWING": {"FIXING", "COMPLETED", "FAILED", "CANCELLED"},
    "FIXING": {"REVIEWING", "FAILED", "CANCELLED"},
    "FAILED": {"READY"},
    "CANCELLED": {"READY"},
    "COMPLETED": set(),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@contextmanager
def _locked(state_dir: Path):
    """Cross-platform advisory lock; the lock file is persistent by design."""
    state_dir.mkdir(parents=True, exist_ok=True)
    lock_path = state_dir / ".runtime.lock"
    lock_key = str(lock_path.resolve())
    with _LOCAL_LOCKS_GUARD:
        local_lock = _LOCAL_LOCKS.setdefault(lock_key, threading.RLock())
    local_lock.acquire()
    handle = None
    os_locked = False
    try:
        handle = lock_path.open("a+b")
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            if handle.read(1) == b"":
                handle.seek(0)
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    os_locked = True
                    break
                except OSError:
                    time.sleep(0.05)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            os_locked = True
        yield
    finally:
        try:
            if handle is not None and os_locked:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            if handle is not None:
                handle.close()
            local_lock.release()


def _read_events(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    events = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError("corrupt event log at line %d: %s" % (number, exc))
        if not isinstance(event, dict) or not isinstance(event.get("event_id"), str):
            raise ValueError("invalid event record at line %d" % number)
        events.append(event)
    return events


def _project(events: list[dict[str, Any]]) -> dict[str, Any]:
    state: dict[str, Any] = {"schema": SCHEMA, "seq": 0, "tasks": {}, "created_at": None}
    seen: set[str] = set()
    for event in events:
        event_id = event["event_id"]
        if event_id in seen:
            raise ValueError("duplicate event id in event log: " + event_id)
        seen.add(event_id)
        if event.get("seq") != state["seq"] + 1:
            raise ValueError("event sequence discontinuity at seq %s" % event.get("seq"))
        kind = event.get("kind")
        task_id = event.get("task_id")
        if kind == "task_created":
            if task_id in state["tasks"]:
                raise ValueError("duplicate task creation: " + str(task_id))
            state["tasks"][task_id] = {
                "task_id": task_id, "depends_on": event["depends_on"],
                "status": "PENDING", "attempt": 0, "agent_id": None,
                "lease_expires_at": None, "updated_at": event["timestamp"],
                "last_error": None, "commit_sha": None,
            }
        elif kind == "transition":
            task = state["tasks"].get(task_id)
            if task is None or task["status"] != event["from_state"]:
                raise ValueError("invalid transition history for task: " + str(task_id))
            task["status"] = event["to_state"]
            task["updated_at"] = event["timestamp"]
            if event["to_state"] == "RUNNING":
                task["attempt"] += 1
                task["agent_id"] = event.get("agent_id")
                task["lease_expires_at"] = event.get("lease_expires_at")
            if event["to_state"] not in ACTIVE:
                task["lease_expires_at"] = None
            if event["to_state"] == "FAILED":
                task["last_error"] = event.get("reason")
            if event["to_state"] == "COMPLETED":
                task["commit_sha"] = event.get("commit_sha")
        elif kind == "heartbeat":
            task = state["tasks"].get(task_id)
            if task is None or task["status"] not in ACTIVE:
                raise ValueError("heartbeat for non-active task: " + str(task_id))
            task["lease_expires_at"] = event["lease_expires_at"]
            task["updated_at"] = event["timestamp"]
        elif kind == "plan_created":
            if state["created_at"] is not None:
                raise ValueError("duplicate plan_created event")
            state["created_at"] = event["timestamp"]
        else:
            raise ValueError("unknown event kind: " + str(kind))
        state["seq"] = event["seq"]
        # READY is a derived state: recalculate after every event so replay can
        # validate later READY -> RUNNING transitions deterministically.
        for candidate in state["tasks"].values():
            if candidate["status"] == "PENDING" and all(
                dep in state["tasks"] and state["tasks"][dep]["status"] == "COMPLETED"
                for dep in candidate["depends_on"]
            ):
                candidate["status"] = "READY"
    return state


def _persist(state_dir: Path, events: list[dict[str, Any]]) -> dict[str, Any]:
    state = _project(events)
    target = state_dir / "state.json"
    temp = state_dir / ("state.json.tmp-" + uuid.uuid4().hex)
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(str(temp), str(target))
    return state


def _append(state_dir: Path, events: list[dict[str, Any]], kind: str, **fields: Any) -> dict[str, Any]:
    event = {
        "schema": SCHEMA, "seq": len(events) + 1, "event_id": uuid.uuid4().hex,
        "kind": kind, "timestamp": _now(), **fields,
    }
    log = state_dir / "events.jsonl"
    with log.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    events.append(event)
    return _persist(state_dir, events)


def initialize(state_dir: Path, tasks: list[dict[str, Any]]) -> dict[str, Any]:
    task_ids = [task.get("id") for task in tasks]
    if not task_ids or any(not isinstance(x, str) or not x for x in task_ids):
        raise ValueError("plan must contain tasks with non-empty string ids")
    if len(task_ids) != len(set(task_ids)):
        raise ValueError("duplicate task ids")
    known = set(task_ids)
    normalized = []
    for task in tasks:
        deps = task.get("depends_on", [])
        if not isinstance(deps, list) or any(not isinstance(x, str) or x not in known for x in deps):
            raise ValueError("invalid dependencies for task " + task["id"])
        if len(deps) != len(set(deps)) or task["id"] in deps:
            raise ValueError("duplicate or self dependency for task " + task["id"])
        normalized.append({"id": task["id"], "depends_on": deps})
    # Detect cycles before writing any state.
    remaining, done = set(task_ids), set()
    while remaining:
        ready = {x for x in remaining if set(next(t["depends_on"] for t in normalized if t["id"] == x)) <= done}
        if not ready:
            raise ValueError("dependency cycle detected")
        done.update(ready)
        remaining.difference_update(ready)
    with _locked(state_dir):
        log = state_dir / "events.jsonl"
        if log.exists() and log.stat().st_size:
            raise ValueError("runtime already initialized; refusing to overwrite history")
        events: list[dict[str, Any]] = []
        _append(state_dir, events, "plan_created", task_count=len(normalized))
        for task in normalized:
            _append(state_dir, events, "task_created", task_id=task["id"], depends_on=task["depends_on"])
        return _persist(state_dir, events)


def snapshot(state_dir: Path) -> dict[str, Any]:
    with _locked(state_dir):
        events = _read_events(state_dir / "events.jsonl")
        return _persist(state_dir, events)


def transition(state_dir: Path, task_id: str, target: str, *, agent_id: str | None = None,
               reason: str | None = None, commit_sha: str | None = None,
               lease_seconds: int = 120) -> dict[str, Any]:
    with _locked(state_dir):
        events = _read_events(state_dir / "events.jsonl")
        state = _project(events)
        task = state["tasks"].get(task_id)
        if task is None:
            raise ValueError("unknown task: " + task_id)
        current = task["status"]
        if target not in TRANSITIONS.get(current, set()):
            raise ValueError("transition not allowed: %s -> %s" % (current, target))
        if target == "RUNNING" and not agent_id:
            raise ValueError("agent_id is required when starting a task")
        if target == "RUNNING" and (lease_seconds < 1 or lease_seconds > 86400):
            raise ValueError("lease_seconds must be between 1 and 86400")
        if target == "COMPLETED":
            if not isinstance(commit_sha, str) or len(commit_sha) != 40 or any(c not in "0123456789abcdef" for c in commit_sha.lower()):
                raise ValueError("completed tasks require a 40-character commit SHA")
        if target == "FAILED" and not reason:
            raise ValueError("failed tasks require a reason")
        if target == "READY" and current not in {"FAILED", "CANCELLED"}:
            raise ValueError("only failed or cancelled tasks can be retried")
        if target == "RUNNING" and any(state["tasks"][dep]["status"] != "COMPLETED" for dep in task["depends_on"]):
            raise ValueError("task prerequisites are not completed")
        lease_expires_at = None
        if target == "RUNNING":
            expiry = time.time() + lease_seconds
            lease_expires_at = datetime.fromtimestamp(expiry, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        _append(state_dir, events, "transition", task_id=task_id, from_state=current,
                to_state=target, agent_id=agent_id, reason=reason, commit_sha=commit_sha,
                lease_expires_at=lease_expires_at)
        return _persist(state_dir, events)


def heartbeat(state_dir: Path, task_id: str, lease_seconds: int) -> dict[str, Any]:
    if lease_seconds < 1 or lease_seconds > 86400:
        raise ValueError("lease_seconds must be between 1 and 86400")
    with _locked(state_dir):
        events = _read_events(state_dir / "events.jsonl")
        state = _project(events)
        task = state["tasks"].get(task_id)
        if task is None or task["status"] not in ACTIVE:
            raise ValueError("heartbeat requires an active task")
        expiry = time.time() + lease_seconds
        _append(state_dir, events, "heartbeat", task_id=task_id,
                lease_expires_at=datetime.fromtimestamp(expiry, timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"))
        return _persist(state_dir, events)


def reconcile(state_dir: Path, now_epoch: float | None = None) -> dict[str, Any]:
    now_epoch = time.time() if now_epoch is None else now_epoch
    with _locked(state_dir):
        events = _read_events(state_dir / "events.jsonl")
        state = _project(events)
        expired = []
        for task_id, task in state["tasks"].items():
            lease = task.get("lease_expires_at")
            if task["status"] in ACTIVE and lease:
                deadline = datetime.fromisoformat(lease.replace("Z", "+00:00")).timestamp()
                if deadline <= now_epoch:
                    _append(state_dir, events, "transition", task_id=task_id,
                            from_state=task["status"], to_state="FAILED",
                            agent_id=None, reason="lease_expired", commit_sha=None)
                    expired.append(task_id)
        result = _persist(state_dir, events)
        result["expired_tasks"] = expired
        return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init", "status", "transition", "heartbeat", "reconcile"])
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--task")
    parser.add_argument("--to", choices=sorted({x for values in TRANSITIONS.values() for x in values}))
    parser.add_argument("--agent-id")
    parser.add_argument("--reason")
    parser.add_argument("--commit")
    parser.add_argument("--lease-seconds", type=int, default=120)
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            if not args.plan:
                raise ValueError("--plan is required for init")
            plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
            if not isinstance(plan, dict) or plan.get("schema") != 1 or not isinstance(plan.get("tasks"), list):
                raise ValueError("expected a schema-1 DAG plan")
            result = initialize(args.state_dir, plan["tasks"])
        elif args.command == "status":
            result = snapshot(args.state_dir)
        elif args.command == "transition":
            if not args.task or not args.to:
                raise ValueError("--task and --to are required")
            result = transition(args.state_dir, args.task, args.to, agent_id=args.agent_id,
                                reason=args.reason, commit_sha=args.commit,
                                lease_seconds=args.lease_seconds)
        elif args.command == "heartbeat":
            if not args.task:
                raise ValueError("--task is required")
            result = heartbeat(args.state_dir, args.task, args.lease_seconds)
        else:
            result = reconcile(args.state_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("agent_runtime: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
