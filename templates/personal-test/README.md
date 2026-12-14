# Personal test suite

Copy this directory to a path the product repository does not track (for
example `.claude/personal/test/`), copy `personal-test.env.example` to
`personal-test.env`, and adapt the commands to your build system.

The runner is intentionally small: it gives the AI workflow a stable
`quick / personal / preflight / report / regression / cleanup / sync-check`
entry without modifying the product repository's tests or adding hooks to
production code.

This directory is an independent example for a personal suite outside the
product repository. For repo build/test evidence, use `.claude/ai/verify.sh`
(including `TEST_CMDS` and `summary-*.json`); do not evolve two runners in
parallel unless the personal suite genuinely needs its own lifecycle.

## Why

Product repositories often have slow or incomplete test entry points. A
personal suite lets the AI workflow run targeted regressions on every task,
a preflight gate before expensive E2E work, and a baseline comparison after
merging the main branch.

## Layout

```text
personal/test/
├── run.sh                  # the runner (copy of run.example.sh)
├── personal-test.env       # commands for your project (copy the example)
├── project/                # your own test project(s)
├── fixtures/               # real-data fixtures or generators
├── reports/                # per-run logs / JUnit / text reports
├── baseline/               # stable reports used by the regression mode
├── flaky.md                # known-flaky tests and why
├── coverage-map.md         # risk -> test case mapping
└── test-plan-template.md   # per-feature plan
```

## Modes

| Mode | When | Behavior |
|---|---|---|
| `quick` | every task | preflight (if configured) + fast unit tests |
| `personal` | end of batch / before delivery | preflight + full personal suite |
| `preflight` | before any E2E run | environment checks only; blocks on failure |
| `report` | before delivery | list the latest reports |
| `regression <baseline>` | after merging main | compare stable report files; list only new changes |
| `cleanup` | after a test run | delete test data/processes |
| `sync-check` | end of each batch | run the configured drift check |

Exit codes: `0 PASS`, `1 FAIL`, `2 usage/config`, `3 SKIP` (nothing executed).

## Configuration

`personal-test.env` (see `personal-test.env.example`):

```bash
WORK_ROOT=""  # default: the git repository root
PREFLIGHT_CMD="python .claude/ai/preflight.py --config .claude/ai/preflight.json"
QUICK_CMD="ctest --output-on-failure -L quick"
PERSONAL_CMD="ctest --output-on-failure"
CLEANUP_CMD="rm -rf fixtures/tmp"
SYNC_CHECK_CMD="diff -r project ../tests/project"
REGRESSION_PATTERN="*.junit.xml"
```

All commands run from `WORK_ROOT` (default: the git repository root), so
relative paths in `CLEANUP_CMD` cannot accidentally target the caller's
working directory.

Use real storage paths and clean up the subtree the test created. Do not add
environment-variable hooks to production code just for tests.

## Rules

- New tests go in the personal suite; do not modify the product repository's
  existing tests.
- Register known-red and flaky tests explicitly. A baseline failure is not a
  regression, but it must be listed.
- Attach the command, case count and assertion count to the task ledger.
- A preflight failure blocks the test steps; do not retry around it.
- Cleanup must be idempotent and must run even when a test fails.
