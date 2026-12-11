# E2E test template

Use this folder with `ai-test-flow` for black-box tests of an existing feature.
Copy the files into the project's `.claude/ai/e2e/` (or any untracked test
directory) and replace the placeholders.

## Files

| File | Purpose |
|---|---|
| `test-plan.md` | Phase 0 plan: scope, tier, matrix, expected failures, cleanup |
| `cases.example.json` | Case result format consumed by `scripts/e2e_report.py` |
| `preflight.example.json` | Preflight checks consumed by `.claude/ai/preflight.py` (source: `scripts/preflight.py`) |

## Recommended run layout

```text
.claude/ai/test-runs/<timestamp>/
├── plan.md            # copy of test-plan.md, filled in
├── preflight.json     # preflight.py --json-out
├── cases.json         # case results written by the harness
├── evidence/          # screenshots, logs, DB snapshots, package hashes
├── report.md          # e2e_report.py output
└── report.json
```

## Flow

In a project workspace the helper scripts live under `.claude/ai/` (the plugin
repository keeps their source under `scripts/`).

```bash
# 1. preflight
python .claude/ai/preflight.py \
    --config .claude/ai/e2e/preflight.json \
    --json-out .claude/ai/test-runs/<run>/preflight.json

# 2. execute the project harness; it writes cases.json and evidence/

# 3. report
python .claude/ai/e2e_report.py \
    --results .claude/ai/test-runs/<run>/cases.json \
    --out-dir .claude/ai/test-runs/<run> \
    --evidence-dir .claude/ai/test-runs/<run>/evidence
```

Exit codes: `0 PASS`, `1 FAIL`, `2 usage`, `3 BLOCKED(environment)`; an
empty case list is `SKIP` (exit 3) unless `--allow-empty` is passed.

## Case statuses

- `pass`: expected result observed.
- `fail`: product defect; must include expected vs actual and evidence.
- `skip`: expected rejection, known limitation, or intentionally not run.
- `blocked`: environment/permission/model/GPU issue. Use
  `classification: "environment"` and record the owner.

A crash is a `fail(product)` unless the test is specifically about crash
recovery. Capture the event log and any crash dump under `evidence/`.

## Safety

- Default to a sandbox copy of the database/storage; never test destructive
  paths on production data.
- If in-place testing is unavoidable, record the backup, restore command, risk
  acceptor and cleanup steps in `test-plan.md`.
- Delete the test subtree and close test processes at the end.
