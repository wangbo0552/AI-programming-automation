# Agent Coordinator (0.14.0)

The Coordinator is an optional **single-worker** dispatcher. It connects the
schema-1 DAG planner, durable Runtime and a configured local coding-agent CLI.
It does not provide its own model, perform reviews, merge branches or push.

## Configure an adapter

Copy `templates/agent-adapter.example.json` to
`.claude/ai/agent-adapter.json`, then replace the executable and arguments
with the provider's documented CLI options:

```json
{
  "schema": 1,
  "adapter_id": "local-agent",
  "command": ["your-agent", "--prompt-file", "{prompt_file}"]
}
```

The command is an argv array, never a shell command string. Supported
placeholders are `{prompt_file}`, `{workdir}`, `{task_id}`,
`{task_branch}` and `{attempt}`. Unknown placeholders and format conversions
are rejected. Keep credentials in the provider's normal local credential
store; do not put secrets in this file or in task briefs.

Create one self-contained brief per task at
`.claude/ai/subagent/<task-id>.md`. Runtime must already be initialized from
the same DAG plan.

## Dispatch one task

```bash
python .claude/ai/agent_coordinator.py run-next \
  --repo . \
  --plan .claude/ai/agent-plan.json \
  --state-dir .claude/ai/runtime \
  --adapter-config .claude/ai/agent-adapter.json \
  --brief-dir .claude/ai/subagent \
  --worktree-root .claude/ai/worktrees \
  --base HEAD \
  --lease-seconds 120 \
  --timeout-seconds 3600
```

Only one worker is dispatched per invocation, and the Coordinator refuses to
start another while a task is `RUNNING` or `FIXING`. It requires a clean
primary repository, a clean task worktree based on the selected commit and a
declared task brief. It captures adapter output under
`.claude/ai/runtime/runs/<task-id>/attempt-<n>/`.

The worker must create a commit and leave the worktree clean. Committed paths
outside the DAG task's declared `paths` fail the task. A successful process
moves the task to `REVIEWING`, never directly to `COMPLETED`. Non-zero exit,
timeout, no commit, dirty output or scope violation moves it to `FAILED`.
Exit code 3 means no task is currently dispatchable.

## Review, integrate, complete

Review the worker commit in an independent context. Integrate the reviewed
commit into the selected base using the repository's normal merge procedure.
Then create a review record such as:

```json
{
  "schema": 1,
  "status": "APPROVED",
  "task_id": "camera",
  "reviewer_id": "independent-review-session",
  "reviewed_commit_sha": "<worker commit SHA>",
  "integrated_commit_sha": "<integrated commit SHA>",
  "review_artifact": ".claude/ai/subagent/camera-review.md"
}
```

The reviewer must not be the worker that implemented the task. The record is
an operator attestation, not a cryptographic identity proof; do not let the
worker author its own approval record. Review the exact worker SHA and retain
the review artifact.

```bash
python .claude/ai/agent_coordinator.py complete \
  --repo . \
  --state-dir .claude/ai/runtime \
  --task camera \
  --review-record .claude/ai/subagent/camera-review.json \
  --base HEAD
```

Completion is rejected unless the reviewed SHA matches the worker's recorded
source commit, the integrated commit contains that source commit, and the
integrated commit is an ancestor of the selected base. Only then is Runtime
transitioned to `COMPLETED` and dependent tasks become `READY`.

## Boundaries and recovery

- This release dispatches one local worker at a time; it is not a parallel pool.
- It never runs a shell command, merges, pushes, opens PRs or deletes worktrees.
- Review waiting has no worker lease. Only `RUNNING` and `FIXING` require
  heartbeats; Runtime reconciliation expires only those active executions.
- A normal timeout terminates the adapter process tree. If the Coordinator
  itself is forcibly terminated, the Runtime lease lets the next invocation
  detect an abandoned execution; inspect the worktree before an explicit retry.
- Keep the Runtime directory on a local filesystem. Review and integration
  remain explicit human-controlled gates.
