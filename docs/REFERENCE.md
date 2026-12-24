# Reference

Command-line and output reference. Shared constants and artifact fields are in
[`CONTRACTS.md`](CONTRACTS.md).

## Scripts

| Command | Key flags | Exit codes |
|---|---|---|
| `init_workspace.sh [repo]` | `--force`, `--force-config`, `--with-skeletons`, `--profile auto|cmake-qt|qmake-qt|msbuild-qt|generic`, `--check` | 0/1/2 |
| `project_profile.py` | `--root`, `--profile`, `--out-env`, `--out-preflight`, `--json` | 0/1/2 |
| `verify.sh [mode]` | modes `full|quick|run|lib|gui|auto`; `--allow-empty`, `--json-out` | 0 PASS / 1 FAIL / 2 config / 3 SKIP |
| `doctor.py` | `--root`, `--dir`, `--strict`, `--prune-logs <days>`, `--prune-runs <days>`, `--json-out` | 0/1/2 |
| `preflight.py` | `--config`, `--json-out`, `--only` | 0/1/2/3 |
| `e2e_report.py` | `--results` or `--results-jsonl`, `--out-dir`, `--evidence-dir`, `--exclude`, `--title`, `--allow-empty`, `--allow-all-skip` | 0/1/2/3 |
| `uia_to_cases.py` | `--report`, `--out`, `--title`, `--evidence` | 0/2 |
| `db_snapshot.py snapshot` | `--db`, `--out`, `--tables`, `--full` | 0/2 |
| `db_snapshot.py diff` | `--before`, `--after`, `--out` | 0 same / 1 different / 2 usage |
| `package_verify.py` | `--root`, `--manifest`, `--generate`, `--include`, `--exclude`, `--strict-extra`, `--json-out` | 0/1/2 |
| `flow_check.py` | `--dir`, `--phase plan|delivery`, `--tier 1|2` (default: auto-detect), `--status`, `--check-git`, `--check-review`, `--behavior-base <ref>`, `--tier 1 --init`, `--archive [--archive-name <slug>]`, `--strict`, `--json-out` | 0/1/2; `--status` exits 0 when readable |
| `session_status.py` | none (plugin `SessionStart` hook; prints `flow_check.py --status` when workspace artifacts exist) | 0 |
| `behavior_diff.py` | `--base`, `--include-dir`, `--test-prefix`, `--large-threshold`, `--out` | 0/2 |
| `format_changed.py` | `--dry-run`, `--all`, `--base` | 0/1/2 |
| `session_metrics.py` | `--root`, `--since`, `--until`, `--out` | 0/2 |
| `agent_dag.py` | JSON plan, `--repo`, `--base`, `--worktree-root`, `--task` | 0 PASS / 1 FAIL |
| `agent_runtime.py` | `init`, `status`, `transition`, `heartbeat`, `reconcile`; `--state-dir`, `--plan`, `--task`, `--to`, `--agent-id`, `--reason`, `--commit`, `--lease-seconds` | 0 PASS / 1 FAIL |
| `agent_coordinator.py run-next` | `--repo`, `--plan`, `--state-dir`, `--adapter-config`, `--brief-dir`, `--worktree-root`, `--base`, `--lease-seconds`, `--timeout-seconds` | 0 dispatched / 1 failure / 3 idle |
| `agent_coordinator.py complete` | `--repo`, `--state-dir`, `--task`, `--review-record`, `--base` | 0 completed / 1 rejected |
| `check.sh` | none | 0/1 |

## Environment variables

| Variable | Used by | Meaning |
|---|---|---|
| `WORKFLOW_ENV` | `verify.sh` | alternate `workflow.env` path |
| `AUTO_LIB_PATHS` / `AUTO_APP_PATHS` / `AUTO_TEST_PATHS` | `verify.sh auto` | space-separated path prefixes for automatic mode routing |
| `AUTO_BASE` | `verify.sh auto` | baseline ref for committed branch changes; `auto` diffs `merge-base(AUTO_BASE, HEAD)..HEAD` (default `origin/main`). If it cannot be resolved, `auto` falls back to `full` |
| `CLANG_FORMAT` | `format_changed.py` | clang-format executable |
| `TEST_CASES_REGEX` / `TEST_ASSERTIONS_REGEX` | `verify.sh` | one capture group each, for JSON counts |
| `TEST_RESULT_REGEX` | `verify.sh` | lines printed after a test step |
| `ERROR_PATTERN` | `verify.sh` | error lines printed on failure |

## JSON outputs

| File | Shape |
|---|---|
| `summary-*.json` | `{status, mode, root, config, steps[], totals:{cases,assertions}}` |
| `preflight.json` | `{status, checks[], source, duration_ms}` |
| `report.json` | `{status, totals, warnings, cases[], evidence[]}` |
| `flow.json` | `{status, phase, tier, summary, checks[]}` |
| `doctor.json` | `{status, root, workspace, strict, checks[]}` |

All readers accept UTF-8 with or without a BOM, matching PowerShell 5.1
output on Windows. agent_dag.py requires a schema-1 DAG plan; when creating
worktrees, --base is mandatory. Without --task, it prepares only the first
ready wave. A later dependent task must use --task <id> with a base commit
that already contains its integrated prerequisites.

`preflight.py` resolves relative paths against the containing git repository
root, falling back to the configuration file directory outside git.
`e2e_report.py --results-jsonl` accepts one case object per line; `--exclude`
(repeatable glob) omits matching evidence paths from the report index.

## Artifacts

- `baseline.md`: repository state, baseline verification, behavior contract,
  module whitelist, real-data probes.
- `plan.md`: goal, scope, frozen interfaces, task table, risks, manual
  acceptance; frontmatter `tier: 2`.
- `ledger.md`: task/commit/evidence table, review provenance (including the
  reviewer transcript), findings, deviations, metrics, open items.
- `tier1.md`: Tier 1 change, targeted verification, risk flags, behavior
  changes, test evidence, focused review (when flagged), review delta,
  risk/rollback, commit.

Use `flow_check.py --status` to see the current state and the next action.
For Tier 1, `--strict` treats a missing `## Risk flags`, an unfilled
`## Review` for a flagged change, or a missing `## Review delta` when the
review result is `fixed` as a failure. `flow_check.py` also runs
`git diff --check` and reports whitespace errors as a failure.

`flow_check.py --tier 1 --init` writes a `tier1.md` skeleton; `--archive`
moves finished artifacts into `.claude/ai/history/<stamp>-<slug>/`.
Tier 2 delivery also summarizes `behavior_diff.py` flags using
`--behavior-base` (default `origin/main`).

`verify.sh` stores step logs per run under `.claude/ai/logs/<stamp>/` so
earlier summaries keep valid log paths; summaries and step TSVs stay at the
`logs/` root. `auto` mode routes by the union of three path sets: committed
changes since the merge-base with `AUTO_BASE` (default `origin/main`),
uncommitted tracked changes, and untracked non-ignored files. An uncommitted
docs edit therefore cannot hide committed source changes, and a new file that
is not yet staged still counts. Paths are classified with `AUTO_LIB_PATHS`,
`AUTO_APP_PATHS` and `AUTO_TEST_PATHS`; only `docs/*`, `*.md` and `.claude/*`
changes yield SKIP. `auto` falls back to `full` when no prefix is configured
or when `AUTO_BASE` cannot be resolved (missing ref, unfetched remote, not a
git repository); it never reports "no build-affecting changes" in that case.
When a working tree has source changes but test cases/assertions did not grow
relative to the previous run, `verify.sh` prints a `note:` reminder.


The optional agent runtime stores an append-only `events.jsonl` as the source of truth and rebuilds `state.json` as a projection. Initialize from a schema-1 DAG plan, then use explicit transitions. A task becomes READY only after all prerequisites are COMPLETED. Starting requires an agent ID; completion requires a 40-character commit SHA; failure requires a reason. Heartbeats extend a bounded lease, and reconcile marks expired active tasks FAILED (it never silently retries them). The runtime uses an OS-level lock and atomic projection replacement. It does not launch agents, merge commits or dispatch dependent tasks.


The optional `agent_coordinator.py` dispatches one worker at a time. A worker
must create a commit and leave a clean worktree; paths outside its DAG-declared
write set fail the task. Worker success enters `REVIEWING`, not `COMPLETED`.
The `complete` command requires an APPROVED schema-1 review record and verifies
that the reviewed worker commit is contained in the integrated commit and
that the integrated commit is contained in the selected base.
