# AI workflow rules

Merge this snippet into your project's `CLAUDE.md`. Keep project-specific
module names, paths and commands in the project file; this snippet is the
portable part.

## Workflow precedence

- Non-trivial software changes (new features, ports/clones, data migrations, cross-module refactors, risky fixes) use the `ai-feature-flow` skill as the primary workflow.
- Testing an existing feature, migration, desktop GUI, analysis pipeline or permission behavior uses `ai-test-flow`: plan → preflight → sandbox → execute → evidence → cleanup → report.
- Brainstorming (`ai-brainstorm`) is only for unresolved product decisions: do not ask what code or docs can answer, ask unresolved decisions in one batch with recommended defaults, and do not let it replace the baseline, gates or ledger.
- Method skills: `ai-brainstorm` (unresolved product decisions), `ai-tdd` (behavior changes), `ai-debug` (failure diagnosis), `ai-subagent-dev` (independent multi-task execution). Workflow skills own phases, artifacts and delivery gates; method skills own techniques and technique-level discipline and return results.
- On first use in a repository, initialize the workspace: `bash <plugin-root>/scripts/init_workspace.sh . --with-skeletons --profile auto` (the flags are optional; `--with-skeletons` adds `baseline.md`, `plan.md`, `ledger.md` and `tier1.md`, `--profile` generates C++/Qt build/test commands).
- If the project forbids automatic builds, ask once in Phase 0 for build authorization covering both the baseline and delivery.
- When the user asks for a plan/assessment ("先给方案", "评估", "是否可行") and code may change, decide the Tier and record it in `tier1.md` or `plan.md` before editing source; assessment phases are read-only.

## Skill boundaries

- Implement or change behavior: `ai-feature-flow`.
- Test an existing feature, GUI, migration or data pipeline: `ai-test-flow`.
- Verify before claiming done or committing: `ai-verify`.
- Final risk review of a branch or risky change: `ai-risk-review`.
- Clarify unresolved product decisions before building: `ai-brainstorm`.
- Write or change behavior test-first: `ai-tdd`.
- Diagnose a bug, failing test, crash or unexpected behavior: `ai-debug`.
- Execute a frozen multi-task plan with subagents: `ai-subagent-dev`.
- A request that mixes implementation and testing is split into phases; one skill does not replace another.

## Tiering

- Tier 0: Q&A, code lookup, behavior-neutral one-line edit — do it directly.
- Tier 1: one session, revertible, no irreversible change to persisted data/format, public contract or concurrency semantics — inline implementation + targeted verification in `tier1.md`; cross-module additive wiring is allowed; no baseline/plan/ledger.
- Tier 1 with a risk flag: Tier 1 scale and revertible, but touches data/concurrency/contract/security — add a focused review and a failure-path test; still no baseline/plan/ledger.
- Tier 2: irreversible data/format/contract/concurrency change, or multi-session/unreviewable diff, or whole-branch final review — baseline + plan + ledger + batched implementation + independent final review + baseline audit.
- Quick self-check: touching config schema, persisted user data, deletion/recovery, concurrency/locks, public interfaces or error codes is not a plain Tier 1 change — use a risk flag or Tier 2.
- "More than 4 tasks" is a warning for multi-session work, not a hard trigger; the hard trigger is "cannot finish and self-verify in one session".
- Task risk flags are `data`, `concurrency`, `contract`, `security`. A flagged task is reviewed individually and needs a failure-path test; unflagged tasks are batch-reviewed every 3–4 tasks.
- These tiers apply to Windows C++/Qt desktop projects and other cross-module work; data migration is one optional test scenario, not a prerequisite.
- Test depth is a separate scale: `L0` smoke, `L1` targeted, `L2` full E2E (`ai-test-flow`). Do not confuse `L0/L1/L2` with feature `Tier 0/1/2`.

## Before implementation

- Freeze the behavior contract: public API, directory layout, error codes, deletion semantics, message language.
- Write the module boundary whitelist: existing modules allowed to change + new files. Anything outside needs a recorded reason.
- Probe real data or real configuration read-only before design sign-off.
- Data-migration and path-safety changes must probe real data covering in-place-modified files/packages, missing files/directories, nested junctions/symlinks and manifest/digest changes before delivery.
- Profile fixture scale (packages/records/files/bytes) against the claimed scenario and record any gap in the test plan and report.
- When the same configuration exists in several files, confirm which one the runtime actually reads before trusting it.
- Use `ai-brainstorm` when product decisions are unresolved; skip it when the user says to follow the workflow directly and record assumptions instead.

## Implementation

- Test first (`ai-tdd`): write the failing test, confirm it fails for the right reason, implement minimally, watch it pass, then refactor under test protection; use assertion-first GUI/UIA checks when unit tests are impractical.
- Batch review every 3–4 tasks; review tasks carrying `data`/`concurrency`/`contract`/`security` risk flags individually.
- For a frozen plan with independent tasks, use `ai-subagent-dev`: task brief → fresh implementer subagent (`ai-tdd`) → independent task reviewer (spec compliance + code quality, separate context; a different model when available) → scoped fix loop (max 3 rounds) → final whole-branch review by `ai-risk-review`. The main session owns the ledger and does not fix review findings itself.
- Run the behavior diff against the main branch once per batch.
- Record task, commit, test evidence, rulings and deviations in a ledger.

## Debugging

- On any bug, test failure, crash, unexpected behavior or flaky test, use `ai-debug` before proposing fixes: no root-cause investigation, no fix.
- Read the full error, reproduce it, check recent changes, collect evidence at component boundaries and trace the data flow to the source; one hypothesis and one minimal change at a time.
- For UI/interaction symptoms (no popup, button does nothing, menu item invisible, frozen app), collect runtime evidence first (launch the app, UIA smoke, screenshot, event log, temporary logging) before reasoning from code alone.
- Timebox: after 2 falsified hypotheses or 10 minutes without progress, stop and report excluded causes plus the single piece of information you need; keep progress replies short.
- Write a failing regression test before the fix; after the fix rerun the same command and quote evidence.
- After 3 failed fix attempts, stop and question the architecture with the user.
- `ai-debug` owns diagnosis only; the active flow (`ai-feature-flow`, `ai-test-flow`, `ai-verify`) keeps tiers, gates and artifacts. Record the diagnosis (`file:line`, evidence, minimal fix, regression command) in `tier1.md`, `ledger.md` or verification evidence. `blocked(environment)` is not a product bug.

## Verification

- No command output, no claim of “pass”, “fixed” or “all green”.
- An unconfigured workspace reports `SKIP` (exit 3), not `PASS`; use `--allow-empty` only for an intentional no-op run.
- `verify.sh` writes `.claude/ai/logs/summary-*.md` and `summary-*.json`, with per-run step logs under `.claude/ai/logs/<stamp>/`; quote both summary paths and step log paths as evidence.
- Choose the verification mode by change surface: `auto` routes by git diff using `AUTO_LIB_PATHS`/`AUTO_APP_PATHS`/`AUTO_TEST_PATHS`, or pick `full`/`lib`/`quick` explicitly; do not rerun `full` repeatedly for the same change.
- When source files changed but test cases/assertions did not grow, `verify.sh` prints a `note:` reminding you to add or update tests for behavior changes.
- Run the full build and tests before delivery; add a UI smoke check when the change touches rendering.
- For behavior, data-migration or permission tests, use `ai-test-flow` and `.claude/ai/e2e_report.py` (`--results-jsonl` and `--exclude` supported); convert `uia_smoke.ps1 -Report` output with `uia_to_cases.py`. A crash is a product failure unless the test is about crash recovery.
- On `fail(product)`, fix through `ai-debug` and rerun the same case; keep first-failure and rerun-pass evidence. Record `operation_ms` and `ui_visible_ms` separately when timing matters.
- An all-skip E2E report is `SKIP`, not `PASS`; use `--allow-all-skip` only with a named acceptor.
- Before Tier 2 delivery, run `.claude/ai/flow_check.py --phase delivery`; add `--check-git --check-review` to verify commits and the reviewer transcript. Delivery also summarizes `behavior_diff.py` flags (public-api/header/large/base-changed); pass `--behavior-base` if the baseline ref is not `origin/main`. Tier 1 uses `--tier 1`. A `FAIL` blocks delivery.
- A Tier 1 change with a risk flag needs a filled `## Review` in `tier1.md` before delivery; `flow_check.py --tier 1 --strict` enforces it. Code changed after review needs `## Review delta` / a delta re-review; `flow_check.py` also runs `git diff --check` and blocks on whitespace errors.
- Create a missing Tier 1 record with `.claude/ai/flow_check.py --tier 1 --init`; after delivery run `.claude/ai/flow_check.py --archive` to move baseline/plan/ledger/tier1 into `history/` so the next task does not read a stale ledger.
- A new session starts with `.claude/ai/flow_check.py --status` (the plugin's SessionStart hook also injects it automatically), then the ledger's open items.
- For native desktop clients, start from `templates/ui-smoke/`; keep any generated smoke script and test cases under `.claude/ai/tests/`.
- GUI tests must match driver and target integrity: use `preflight.py` `elevation_match`, and `uia_smoke.ps1 -Elevate` for an elevated target. `ELEVATION_MISMATCH` is `BLOCKED(environment)`, not a product failure; if `.claude/ai` scripts are missing, initialize the workspace instead of hand-rolling a driver.
- GUI login credentials must come from the user or an approved local test configuration; never extract them from the application database or write them into plans/reports/logs. Keep project-specific UI adapters in the project test directory.
- Before GUI or real-data tests, confirm the test data directory is writable and allowed by the current permission mode (add it to the project `.claude/settings.local.json` permissions allow list or ask the user once); a blocked directory is `BLOCKED(environment)`, not a product failure.
- Format changed lines only; no whole-repository reformatting.

## Review

- Final review uses a separate context/session from the implementer; a different model is recommended when available but is not required. Record both models/sessions and the reviewer transcript in the ledger; `flow_check --check-review` verifies the transcript exists and matches the recorded reviewer model.
- Feed the reviewer the branch diff, new-file list, baseline and plan — not the whole repository.
- Findings need `file:line`, a concrete failure scenario and a fix suggestion.
- Review budget: cover at most the changed files plus their direct callers (≤20 files) and report at most 15 findings; list what is still uncovered and stop.
- Out of scope for the reviewer: third-party library internals and pre-existing limits of the reference implementation. Record those in the ledger instead.
- Report Critical/Important findings individually; collapse Minor findings to one line each.

## Session budget

- Split work by phase or module. When a session exceeds the configured cost, turn or context budget, write the ledger, close the session and resume in a new one.
- Do not carry a multi-day session through repeated compaction.

## Retrieval

- Use code-intelligence tools for symbol, call-chain and impact questions.
- Delegate broad reading to subagents; keep conclusions only.
- Use grep for literal text.
