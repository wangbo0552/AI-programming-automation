---
schema: 1
artifact: ledger
---

# Ledger — `<task>`

Keep this file under `<repo>/.claude/ai/ledger.md`. It is the only recovery
source after a session restart or compaction.

`flow_check.py --phase delivery` reads `## Review provenance` and
`## Review findings`; keep the bullet labels and table columns. Record both
models; a different reviewer model is recommended when available but not
required. Every finding must be verified before delivery. `--check-git`
verifies commit hashes; `--check-review` reads the reviewer transcript and
verifies it matches the recorded reviewer model.

## Tasks

| # | Task | Commit | Evidence | Status |
|---|---|---|---|---|
| 1 | `<task>` | `<sha>` | `<command + result>` | `<todo/doing/done>` |

Carry the plan's risk flag in the task name, e.g. `[data] import publish`.

## Baseline contracts

- Public API: `<what must not change>`
- Directory layout: `<what must not change>`
- Error codes / deletion semantics / message language: `<what must not change>`

## Deviations

| File | Change | Reason | Approved by |
|---|---|---|---|
| `<path>` | `<what changed>` | `<why the reference could not be followed>` | `<user/self>` |

## Review provenance

- Implementer model / session: `<model / session id>`
- Reviewer model / session: `<model / new session id>`
- Reviewer agent / transcript: `<path to the reviewer subagent transcript>`
- Review date: `<YYYY-MM-DD>`
- Review input: `<branch diff + new files + baseline.md + plan.md>`

Independent review means a separate context/session from the implementer.
A different model is recommended when available but is not required; record
both models here. Same-session self-review does not satisfy the gate.

## Review findings

| # | Finding | Severity | Verified | Disposition |
|---|---|---|---|---|
| 1 | `<path:line summary>` | `<Critical/Important/Minor>` | `<yes/no + evidence>` | `<fixed/accepted/rolled back>` |

## Metrics (Phase 6)

- Builds per task: `<builds / implementation tasks>`
- Review findings per 1k changed lines: `<findings / kloc>`
- Post-completion fix ratio: `<review+fix time / total time>`
- Manual acceptance closure: `<executed / checklist items>`
- Escaped defects: `<defects found after merge or in the next release>`
- Tier 1 lead time: `<median hours from change start to delivery>`
- Rework ratio: `<reopened tasks / total tasks>`
- Token/cost note: `<tokens by model; cost-state missing if applicable>`

## Open items

- `<next action>` — `<owner>`
