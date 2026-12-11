# Personal test suite (optional pattern)

This folder is a skeleton, not a universal runner. Copy it to a directory the
product repository does not track (for example `.claude/personal/test/`) and
adapt the paths and commands to your build system.

## Why

Product repositories often have slow or incomplete test entry points. A
personal suite lets the AI workflow run targeted regressions on every task
without modifying the product's tests or adding hooks to production code.

## Layout

```text
personal/test/
├── run.sh                  # quick | personal | report | regression | sync-check
├── project/                # your own test project(s)
├── fixtures/               # real-data fixtures or generators
├── reports/                # JUnit or text reports per run
├── flaky.md                # known-flaky tests and why
├── coverage-map.md         # risk → test case mapping
└── test-plan-template.md   # per-feature plan
```

## Modes

| Mode | When | Behavior |
|---|---|---|
| `quick` | every task | build and run the fast unit tests |
| `personal` | end of each batch / before delivery | run the full personal suite |
| `report` | before delivery | write a JUnit report for the baseline/regression comparison |
| `regression <baseline>` | after merging the main branch | list only new failures |
| `sync-check` | end of each batch | detect drift between the personal copy and the product repo |

## Rules

- Use real storage paths and clean up the subtree the test created.
- Do not add environment-variable hooks to production code just for tests.
- New tests go in the personal suite; do not modify the product repository's existing tests.
- Register known-red and flaky tests explicitly. A baseline failure is not a regression, but it must be listed.
- Attach the command, case count and assertion count to the task ledger.
