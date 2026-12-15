# Reference

Command-line and output reference. Shared constants and artifact fields are in
[`CONTRACTS.md`](CONTRACTS.md).

## Scripts

| Command | Key flags | Exit codes |
|---|---|---|
| `init_workspace.sh [repo]` | `--force`, `--force-config`, `--with-skeletons`, `--profile auto|cmake-qt|qmake-qt|msbuild-qt|generic`, `--check` | 0/1/2 |
| `project_profile.py` | `--root`, `--profile`, `--out-env`, `--out-preflight`, `--json` | 0/1/2 |
| `verify.sh [mode]` | modes `full|quick|run|lib|gui`; `--allow-empty`, `--json-out` | 0 PASS / 1 FAIL / 2 config / 3 SKIP |
| `doctor.py` | `--root`, `--dir`, `--strict`, `--prune-logs <days>`, `--json-out` | 0/1/2 |
| `preflight.py` | `--config`, `--json-out`, `--only` | 0/1/2/3 |
| `e2e_report.py` | `--results` or `--results-jsonl`, `--out-dir`, `--evidence-dir`, `--exclude`, `--title`, `--allow-empty`, `--allow-all-skip` | 0/1/2/3 |
| `uia_to_cases.py` | `--report`, `--out`, `--title`, `--evidence` | 0/2 |
| `db_snapshot.py snapshot` | `--db`, `--out`, `--tables`, `--full` | 0/2 |
| `db_snapshot.py diff` | `--before`, `--after`, `--out` | 0 same / 1 different / 2 usage |
| `package_verify.py` | `--root`, `--manifest`, `--generate`, `--include`, `--exclude`, `--strict-extra`, `--json-out` | 0/1/2 |
| `flow_check.py` | `--dir`, `--phase plan|delivery`, `--tier 1|2` (default: auto-detect), `--status`, `--check-git`, `--check-review`, `--strict`, `--json-out` | 0/1/2; `--status` exits 0 when readable |
| `behavior_diff.py` | `--base`, `--include-dir`, `--test-prefix`, `--large-threshold`, `--out` | 0/2 |
| `format_changed.py` | `--dry-run`, `--all`, `--base` | 0/1/2 |
| `session_metrics.py` | `--root`, `--since`, `--until`, `--out` | 0/2 |
| `check.sh` | none | 0/1 |

## Environment variables

| Variable | Used by | Meaning |
|---|---|---|
| `WORKFLOW_ENV` | `verify.sh` | alternate `workflow.env` path |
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
output on Windows.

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
