# Agent runtime state

`agent_runtime.py` adds durable lifecycle tracking to the schema-1 DAG planner.
It is deliberately a local coordinator primitive, not an autonomous dispatcher.

## Initialize and inspect

    python .claude/ai/agent_runtime.py init \
      --plan .claude/ai/agent-plan.json \
      --state-dir .claude/ai/runtime

    python .claude/ai/agent_runtime.py status \
      --state-dir .claude/ai/runtime

Initialization validates task IDs, dependencies and cycles before creating
runtime history. It refuses to overwrite a non-empty event log.

## Lifecycle

    python .claude/ai/agent_runtime.py transition \
      --state-dir .claude/ai/runtime --task camera \
      --to RUNNING --agent-id opencode-worker-1

    python .claude/ai/agent_runtime.py heartbeat \
      --state-dir .claude/ai/runtime --task camera --lease-seconds 120

    python .claude/ai/agent_runtime.py transition \
      --state-dir .claude/ai/runtime --task camera --to REVIEWING

    python .claude/ai/agent_runtime.py transition \
      --state-dir .claude/ai/runtime --task camera --to COMPLETED \
      --commit <40-character-commit-sha>

Allowed transitions:

- `READY -> RUNNING | CANCELLED`
- `RUNNING -> REVIEWING | FAILED | CANCELLED`
- `REVIEWING -> FIXING | COMPLETED | FAILED | CANCELLED`
- `FIXING -> REVIEWING | FAILED | CANCELLED`
- `FAILED | CANCELLED -> READY` (explicit retry)
- `COMPLETED` is terminal.

A task is `READY` only when every prerequisite is `COMPLETED`. Starting a task
requires an agent ID and immediately creates a lease (default 120 seconds).
Only `RUNNING` and `FIXING` represent active worker execution and require
heartbeats. `REVIEWING` is a reviewer wait state with no execution lease. A completed task must
record its commit SHA; this records provenance, it does not verify the commit
or integrate it into another branch.

## Crash recovery

The authoritative history is `events.jsonl`. `state.json` is only a
materialized projection and is rebuilt from the event log on every read or
mutation. Each append is flushed and fsynced before the projection is replaced
atomically. A malformed, duplicated or discontinuous event log fails closed;
do not hand-edit or truncate it to hide an error.

Run reconciliation periodically:

    python .claude/ai/agent_runtime.py reconcile \
      --state-dir .claude/ai/runtime

Expired `RUNNING` or `FIXING` leases become `FAILED` with reason `lease_expired`.
A task in `REVIEWING` is not failed merely because review takes time. Recovery is
intentionally explicit: an operator inspects the task/worktree, then retries
with `FAILED -> READY`. The runtime never assumes a worker is dead merely
because its process handle disappeared, never auto-retries, and never deletes
worktrees.

The runtime uses OS advisory locking for writers and atomic replacement for
the projection. Keep one state directory on a local filesystem; do not share it
between hosts or rely on network-filesystem lock semantics. Back up the whole
runtime directory together. If a process is terminated mid-write and the log
ends in a partial JSON record, the next operation reports corruption rather
than guessing whether the event was committed.

## Scope boundary

This version does not launch/poll/cancel model-specific agents, enforce a
global concurrency cap, validate commit ancestry, merge branches, or decide
whether a review is acceptable. Those responsibilities stay with the
coordinator and explicit review/integration gates. The next safe increment is
an adapter interface and dispatcher only after this state contract has proven
stable in normal use.


## Coordinator integration (0.14.0)

The optional `agent_coordinator.py` supervises a configured local worker
process and uses Runtime transitions to move successful work into
`REVIEWING`. Review and integration remain explicit steps; the Coordinator
records `COMPLETED` only after an approved review record and integrated commit
have been verified.
