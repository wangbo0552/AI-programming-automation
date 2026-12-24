# Agent DAG execution

The optional \`scripts/agent_dag.py\` helper adds deterministic planning and
Git worktree preparation without changing the existing serial subagent flow.

## Plan format

\`\`\`json
{
  "tasks": [
    {"id": "camera", "depends_on": [], "paths": ["src/camera/**"]},
    {"id": "storage", "depends_on": [], "paths": ["src/storage/**"]},
    {"id": "integration", "depends_on": ["camera", "storage"],
     "paths": ["src/app/**"]}
  ]
}
\`\`\`

- \`id\` is a stable task identifier.
- \`depends_on\` lists prerequisite task IDs.
- \`paths\` declares the write set. Tasks with overlapping declared paths are
  serialized conservatively.
- \`branch\` optionally overrides the default \`agent/<id>\` branch name.

## Usage

Preview safe execution waves:

\`\`\`bash
python scripts/agent_dag.py .claude/ai/agent-plan.json
\`\`\`

Prepare one isolated worktree per task:

\`\`\`bash
python scripts/agent_dag.py .claude/ai/agent-plan.json \\
  --repo . --base HEAD --worktree-root .claude/ai/worktrees
\`\`\`

The command prints JSON containing ordered waves and worktree paths. It does
not launch agents, merge branches, delete worktrees, or push branches. The
caller remains responsible for dispatching one implementer per task, collecting
reports, running independent reviews, integrating commits, and invoking the
existing delivery gates.

## Safety and fallback

Run only from a clean feature branch. Freeze shared interfaces before creating
parallel tasks. Declare broad paths when ownership is uncertain; overlapping
paths are serialized. Missing path declarations mean the planner cannot detect
file conflicts, so tasks without declarations should be treated as potentially
conflicting by the coordinator. Keep the current serial workflow as the
fallback for tightly coupled tasks, shared generated files, or unclear write
sets. Worktree creation uses local Git operations only.
