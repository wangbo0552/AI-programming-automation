# Agent DAG execution

The optional scripts/agent_dag.py helper validates a task DAG, calculates
conservative execution waves and prepares isolated Git worktrees. It does not
launch agents, merge branches or maintain runtime task state.

## Plan format

Use schema 1:

    {
      "schema": 1,
      "tasks": [
        {"id": "camera", "depends_on": [], "paths": ["src/camera/**"]},
        {"id": "storage", "depends_on": [], "paths": ["src/storage/**"]},
        {"id": "integration", "depends_on": ["camera", "storage"],
         "paths": ["src/app/**"]}
      ]
    }

Each task supports:

- id: unique identifier using letters, digits, underscore or hyphen.
- depends_on: prerequisite task IDs.
- paths: declared write roots, not read/reference files. Entries are
  repository-relative paths; trailing /* and /** are accepted. Parent/child
  roots overlap and are serialized. Comparisons are case-folded for Windows
  safety.
- branch: optional local branch name; the default is agent/<id>.

Unsupported glob patterns, absolute paths, parent traversal and unknown fields
are rejected. A task without paths is treated as having an unknown write set
and is placed in an exclusive wave.

## Usage

Preview the execution waves:

    python .claude/ai/agent_dag.py .claude/ai/agent-plan.json

Prepare worktrees for the first ready wave from one shared base:

    python .claude/ai/agent_dag.py .claude/ai/agent-plan.json \
      --repo . --base HEAD --worktree-root .claude/ai/worktrees

Only the first ready wave is created because its tasks are the only group that
can safely share the supplied base without dependency integration. After that
wave is implemented, tested, reviewed and integrated, create a dependent task
from the integrated commit:

    python .claude/ai/agent_dag.py .claude/ai/agent-plan.json \
      --repo . --base <integrated-commit> \
      --worktree-root .claude/ai/worktrees --task integration

The primary repository must be clean before worktree creation. A worktree with
the same task path and branch can be reused. Existing unrelated paths or
branches are never overwritten. To resume, rerun the same command; inspect the
existing worktree and its Git status before dispatching an agent.

## Execution and safety boundary

The DAG defines prerequisites and conservative write-set conflicts. It does
not prove that tasks are semantically independent: the planner cannot infer
hidden shared state, generated files, build-system coupling or undeclared
writes. Freeze shared interfaces first and declare broad write roots whenever
ownership is uncertain.

The coordinator remains responsible for:

1. dispatching one Implementer per prepared worktree;
2. collecting task reports and verifying each commit;
3. running independent task review and scoped fix/re-review;
4. integrating completed prerequisites before preparing dependent tasks;
5. running branch-level review and the existing delivery gates.

The tool never launches a model, merges branches, deletes worktrees, pushes
branches or creates pull requests. Keep the serial workflow for tightly
coupled tasks, unknown write sets or environments without concurrent subagents.


## Coordinator (0.14.0)

`agent_coordinator.py` is a separate single-worker dispatcher layered on top
of the DAG planner and Runtime. It creates one task worktree, starts one
configured local CLI adapter, renews the worker lease, captures output and
checks the task's committed write set. A successful process enters
`REVIEWING`; it does not complete the task or unlock dependents.

After an independent reviewer approves the worker commit and that commit is
integrated into the selected base, an explicit review record is supplied to
the Coordinator's `complete` command. The Coordinator verifies ancestry before
recording `COMPLETED`. It does not merge branches, push, create PRs or delete
worktrees. See [AGENT_COORDINATOR.md](AGENT_COORDINATOR.md).
