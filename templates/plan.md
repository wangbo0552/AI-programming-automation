---
schema: 1
artifact: plan
tier: 2
---

# Plan — `<task>`

Keep this file under `<repo>/.claude/ai/plan.md`. It is the Phase 1 output:
freeze interfaces before implementation; later changes are recorded as
deviations.

`flow_check.py --phase delivery` reads the `## Tasks` table and the
`## Manual acceptance` checklist; keep the columns and checkbox format.

## Goal

`<one paragraph: the user-visible result>`

## Scope / non-goals

- In scope: `<...>`
- Non-goals: `<...>`

## Baseline contract

- Reference: `<repo>/.claude/ai/baseline.md`
- Contract items that must not change: `<summary>`

## Module boundaries

- Existing modules allowed to change: `<path>`
- New files: `<path>`

## Frozen interfaces

- Public API: `<signatures>`
- Error codes: `<codes>`
- State machine / lifecycle: `<states and transitions>`

## Tasks

| # | Task | Test / verification command | Status |
|---|---|---|---|
| 1 | `<task>` | `<command>` | `<todo/doing/done>` |

Each task starts with a failing test and ends with targeted evidence. Prefix a
task name with `[data]`, `[concurrency]`, `[contract]` or `[security]` when it
carries that risk flag. Flagged tasks are reviewed individually and need a
failure-path test; the rest are batch-reviewed every 3–4 tasks.

## Risks

| Risk | Trigger | Mitigation |
|---|---|---|
| `<risk>` | `<when it fires>` | `<guard/test>` |

## Manual acceptance

- [ ] `<user-visible check>`
- [ ] `<failure/cancel/recovery check>`

Unperformed items need a reason and a named risk acceptor before delivery.
