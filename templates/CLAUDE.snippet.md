# AI workflow rules

Merge this snippet into your project's `CLAUDE.md`. Keep project-specific
module names, paths and commands in the project file; this snippet is the
portable part.

## Workflow precedence

- Non-trivial software changes (new features, ports/clones, data migrations, cross-module refactors, risky fixes) use the `ai-feature-flow` skill as the primary workflow.
- Testing an existing feature, migration, desktop GUI, analysis pipeline or permission behavior uses `ai-test-flow`: plan → preflight → sandbox → execute → evidence → cleanup → report.
- Brainstorming is only for unresolved product decisions. A brainstorming session hook firing first does not replace the baseline, gates or ledger.
- On first use in a repository, initialize the workspace: `bash <plugin-root>/scripts/init_workspace.sh . --with-skeletons` (the flag is optional; it adds `baseline.md`, `plan.md` and `ledger.md` skeletons).
- If the project forbids automatic builds, ask once in Phase 0 for build authorization covering both the baseline and delivery.

## Skill boundaries

- Implement or change behavior: `ai-feature-flow`.
- Test an existing feature, GUI, migration or data pipeline: `ai-test-flow`.
- Verify before claiming done or committing: `ai-verify`.
- Final risk review of a branch or risky change: `ai-risk-review`.
- A request that mixes implementation and testing is split into phases; one skill does not replace another.

## Tiering

- Tier 0: Q&A, code lookup, one-line edit — do it directly.
- Tier 1: ≤4 tasks, single module, no deletion/concurrency/persistence — inline implementation + targeted verification.
- Tier 2: cross-module, >4 tasks, deletion/recovery/locks/transactions — baseline + plan + batched implementation + independent final review + baseline audit.
- These tiers apply to Windows C++/Qt desktop projects and other cross-module work; data migration is one optional test scenario, not a prerequisite.
- Test depth is a separate scale: `L0` smoke, `L1` targeted, `L2` full E2E (`ai-test-flow`). Do not confuse `L0/L1/L2` with feature `Tier 0/1/2`.

## Before implementation

- Freeze the behavior contract: public API, directory layout, error codes, deletion semantics, message language.
- Write the module boundary whitelist: existing modules allowed to change + new files. Anything outside needs a recorded reason.
- Probe real data or real configuration read-only before design sign-off.
- When the same configuration exists in several files, confirm which one the runtime actually reads before trusting it.

## Implementation

- Test first: write the failing test, implement, watch it pass.
- Batch review every 3–4 tasks; review deletion/recovery/lock/transaction tasks individually.
- Run the behavior diff against the main branch once per batch.
- Record task, commit, test evidence, rulings and deviations in a ledger.

## Verification

- No command output, no claim of “pass”, “fixed” or “all green”.
- An unconfigured workspace reports `SKIP` (exit 3), not `PASS`; use `--allow-empty` only for an intentional no-op run.
- `verify.sh` writes a per-run summary under `.claude/ai/logs/summary-*.md`; quote it as evidence.
- Run the full build and tests before delivery; add a UI smoke check when the change touches rendering.
- For behavior, data-migration or permission tests, use `ai-test-flow` and `.claude/ai/e2e_report.py`; a crash is a product failure unless the test is about crash recovery.
- An all-skip E2E report is `SKIP`, not `PASS`; use `--allow-all-skip` only with a named acceptor.
- Before Tier 2 delivery, run `.claude/ai/flow_check.py --phase delivery`; a `FAIL` blocks delivery.
- For native desktop clients, start from `templates/ui-smoke/`; keep any generated smoke script and test cases under `.claude/ai/tests/`.
- Format changed lines only; no whole-repository reformatting.

## Review

- Final review uses a separate context and a model different from the implementer. Record both models and sessions in the ledger.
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
