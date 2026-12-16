---
schema: 1
artifact: tier1
tier: 1
---

# Tier 1 change — `<short title>`

Use this file when the change fits one session and is revertible, with no
irreversible change to persisted data/format, public contract or concurrency
semantics. Cross-module additive wiring is allowed. Do not create
`baseline.md`, `plan.md` or `ledger.md` for Tier 1.

If any risk flag is `yes`, fill the `## Review` section and run a focused
review of this diff; a failure-path test is required. A risk-flagged Tier 1
change is still Tier 1, not Tier 2.

## Change

- What: `<one or two sentences>`
- Why: `<user-visible reason>`
- Files: `<paths>`

## Targeted verification

- Command: `<targeted test command>`
- Exit code: `<0 | 1>`
- Cases / assertions: `<n> / <n>`
- Log path: `<path>`

## Risk flags

- data: `no`
- concurrency: `no`
- contract: `no`
- security: `no`
- Notes: `none`

## Behavior changes

- Behavior: `<none | user-visible contract, error timing or error-code change>`
- Compatibility: `<impact on existing data, packages or old versions>`

## Test evidence

- Report path: `<test-runs/.../report.md, or n/a>`
- Real-data coverage: `<yes/no + fixture scale vs claimed scenario, or n/a>`

## Review

Required when any risk flag above is `yes`.

- Reviewer / model: `<name / model>`
- Findings: `<none | finding + file:line>`
- Result: `<pass | fixed>`

## Review delta

Required when code changes after the focused review.

- Changes after review: `<none | change + file:line + delta review result>`

## Risk / rollback

- Risk: `<what could break>`
- Rollback: `<revert commit / restore command>`

## Commit

- Commit: `<sha or suggested commit message>`
