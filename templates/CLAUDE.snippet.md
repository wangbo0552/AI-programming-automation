# AI workflow rules

Merge this snippet into your project's `CLAUDE.md`. Keep project-specific
module names, paths and commands in the project file; this snippet is the
portable part.

## Tiering

- Tier 0: Q&A, code lookup, one-line edit — do it directly.
- Tier 1: ≤4 tasks, single module, no deletion/concurrency/persistence — inline implementation + targeted verification.
- Tier 2: cross-module, >4 tasks, deletion/recovery/locks/transactions — baseline + plan + batched implementation + independent final review + baseline audit.

## Before implementation

- Freeze the behavior contract: public API, directory layout, error codes, deletion semantics, message language.
- Write the module boundary whitelist: existing modules allowed to change + new files. Anything outside needs a recorded reason.
- Probe real data or real configuration read-only before design sign-off.

## Implementation

- Test first: write the failing test, implement, watch it pass.
- Batch review every 3–4 tasks; review deletion/recovery/lock/transaction tasks individually.
- Run the behavior diff against the main branch once per batch.
- Record task, commit, test evidence, rulings and deviations in a ledger.

## Verification

- No command output, no claim of “pass”, “fixed” or “all green”.
- Run the full build and tests before delivery; add a UI smoke check when the change touches rendering.
- Format changed lines only; no whole-repository reformatting.

## Review

- Final review uses a separate context and a model different from the implementer.
- Findings need `file:line`, a concrete failure scenario and a fix suggestion.

## Session budget

- Split work by phase or module. When a session exceeds the configured cost, turn or context budget, write the ledger, close the session and resume in a new one.
- Do not carry a multi-day session through repeated compaction.

## Retrieval

- Use code-intelligence tools for symbol, call-chain and impact questions.
- Delegate broad reading to subagents; keep conclusions only.
- Use grep for literal text.
