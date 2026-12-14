---
schema: 1
artifact: baseline
---

# Baseline — `<task>`

Keep this file under `<repo>/.claude/ai/baseline.md`. It is the Phase 0 output:
do not start design sign-off or implementation without it.

`flow_check.py --phase delivery` reads the `## Baseline verification` labels
and the contract/whitelist bullets; keep those labels when filling the file.

## Repository state

- Base ref / commit: `<origin/main @ sha>`
- Worktree clean: `<yes | no + exceptions>`
- Branch: `<branch>`

## Baseline verification

- Command: `<build/test command>`
- Exit code: `<0 | 1>`
- Cases / assertions: `<n> / <n>`
- Known red: `<list or none>`
- Flaky: `<list or none>`
- Log path: `<path>`

A baseline failure is not a regression of this change, but it must be listed.

## Behavior contract (must not change)

- Public API: `<signatures/semantics>`
- Directory layout: `<paths>`
- Error codes: `<codes>`
- Deletion / recovery semantics: `<rules>`
- Message language: `<language and tone>`

## Module boundary whitelist

- Existing modules allowed to change: `<path>` — `<reason>`
- New files: `<path>` — `<purpose>`

Changes outside this whitelist need a recorded deviation and approval.

## Real-data probes (read-only)

- Configuration authority: `<file actually read at runtime>`
- Probes run: `<naming / metadata / permissions / long paths / empty dirs / shared dirs>`
- Findings: `<facts that affect the design>`

## Open questions

- `<question>` — `<owner>`
