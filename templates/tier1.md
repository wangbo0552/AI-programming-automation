---
schema: 1
artifact: tier1
tier: 1
---

# Tier 1 change — `<short title>`

Use this file for Tier 1 work: ≤4 tasks, single module, no deletion,
concurrency or persistence. Do not create `baseline.md`, `plan.md` or
`ledger.md` unless the change crosses module boundaries.

## Change

- What: `<one or two sentences>`
- Why: `<user-visible reason>`
- Files: `<paths>`

## Targeted verification

- Command: `<targeted test command>`
- Exit code: `<0 | 1>`
- Cases / assertions: `<n> / <n>`
- Log path: `<path>`

## Risk / rollback

- Risk: `<what could break>`
- Rollback: `<revert commit / restore command>`

## Commit

- Commit: `<sha or suggested commit message>`
