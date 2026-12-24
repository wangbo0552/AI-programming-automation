# Architecture

The plugin has three layers. The boundary between them is the reason the
workflow stays testable instead of becoming one large prompt.

```text
policy        skills/*/SKILL.md (authoritative rules) + router-only
              templates/CLAUDE.snippet.md
              what to do, which gate applies, when to hand off
                          │
                          ▼
execution     scripts/ (standalone CLIs)
              deterministic checks, exit codes, JSON evidence
                          │
                          ▼
artifacts     baseline.md, plan.md, ledger.md, tier1.md,
              test-runs/, logs/, report.json
              the interfaces between sessions and scripts
```

## Dependency direction

- Skills reference scripts and artifacts by path; scripts never know about
  skills.
- A skill may keep on-demand references next to its `SKILL.md` (for example
  `skills/ai-debug/references/`); those files belong to that skill and never
  change artifact schemas or gate semantics.
- Workflow skills (`ai-feature-flow`, `ai-test-flow`, `ai-verify`,
  `ai-risk-review`) own phase order, artifact gates and delivery gates. Method
  skills (`ai-brainstorm`, `ai-tdd`, `ai-debug`, `ai-subagent-dev`) own
  techniques and technique-level discipline (for example, a failing test
  before production code or a root cause before a fix) and may define local
  handoff files; they do not define feature tiers, artifact schemas or
  delivery gates.
- Scripts do not import each other. They communicate through files, stdout
  and exit codes.
- `init_workspace.sh` copies scripts into the target project; after that the
  plugin is not a runtime dependency.
- `flow_check.py` is the one cross-artifact gate: it reads baseline/plan/ledger
  (or tier1) and validates them. This is deliberate producer/consumer
  coupling, versioned by the `schema:` frontmatter described in
  [`CONTRACTS.md`](CONTRACTS.md).

## Core vs adapters

| Kind | Files | Portability |
|---|---|---|
| Core protocol | `init_workspace.sh`, `project_profile.py`, `verify.sh`, `preflight.py`, `e2e_report.py`, `uia_to_cases.py`, `db_snapshot.py`, `package_verify.py`, `flow_check.py`, `doctor.py`, `agent_dag.py`, `agent_runtime.py`, `agent_coordinator.py`, `check.sh` | command-driven; usable across projects |
| C/C++ adapters | `behavior_diff.py` (include/tests layout), `format_changed.py` (clang-format, VS 2022 search) | replace or configure for another toolchain |
| Claude Code adapter | `session_metrics.py` (transcript JSONL, subagents), `hooks/hooks.json` + `session_status.py` (SessionStart status injection) | tied to the Claude Code transcript and hook format |
| Windows UI adapter | `templates/ui-smoke/uia_smoke.ps1` | Windows UI Automation only |

agent_dag.py is an optional orchestration utility: it validates task DAGs,
computes conservative execution waves and prepares Git worktrees; it does not
dispatch model agents or integrate branches.

Keeping adapters as standalone files means a toolchain change touches one
script, not the workflow.

## Template categories

| Category | Files | Purpose |
|---|---|---|
| Artifacts | `baseline.md`, `plan.md`, `ledger.md`, `tier1.md` | machine-checked process state |
| Briefs | `review-brief.md`, `port-task-brief.md` | instructions for a specific task/reviewer |
| Playbooks | `e2e/`, `data-migration/`, `personal-test/` | scenario-level guidance; adapt or ignore |
| Driver | `ui-smoke/` | runnable Windows UI Automation smoke driver |

Data migration is one playbook, not the default path. The generic E2E example
is a desktop settings smoke; migration cases live under `templates/data-migration/`.

## Why the directories are still flat

The repository has one plugin, eight skills (four workflow and four method
skills) and fourteen scripts. A
`core/` + `adapters/` directory split would express the table above more
strongly, but it would also churn every copy path, test and README. The current
compromise is an explicit core/adapter table and a documented contract; revisit
the split if the script count grows or a second platform adapter is added.

## Rule ownership

The policy layer has one authoritative home per rule:

- **Operative rules** (what the agent must do, and when) live in the owning
  `skills/*/SKILL.md` only. The four method skills own technique-level
  discipline; the four workflow skills own phases, artifacts and gates.
- `templates/CLAUDE.snippet.md` is the always-loaded **router**: precedence,
  one row per skill, and the few non-negotiables that must hold even when no
  skill is loaded. It has a hard size budget and must not copy rule bodies.
- `README.md` (overview), `docs/METHODOLOGY.md` (rationale, diagrams,
  anti-patterns) and `docs/TESTING.md` (Windows/Qt technical appendix) are
  non-normative. They link to the owning skill instead of restating its rules.
- **Machine contracts** (exit codes, vocabulary, failure classes, artifact
  schemas, JSON fields) live in [`CONTRACTS.md`](CONTRACTS.md) and in the
  scripts/tests that implement them. The ownership table is
  [`CONTRACTS.md`](CONTRACTS.md) section 7.

This split is what keeps an always-loaded context small: a consumer project
pays for the router on every session and loads a skill's full rules only when
that skill triggers.

## Change policy

- Changing an operative rule: edit only its owner plus the tests that pin it.
- Changing a shared constant (exit code, tier/level name, failure class,
  artifact label, JSON field): update [`CONTRACTS.md`](CONTRACTS.md), the
  script and its tests, the affected skills/templates, and the CHANGELOG.
- Do not add a second copy of a rule to README, METHODOLOGY, TESTING or the
  CLAUDE snippet. `RuleOwnershipTest` enforces the snippet budget, the
  documentation budgets and the ownership table.


## Agent runtime (optional)

The parallel subagent path is split into two explicit primitives:

- `agent_dag.py`: validates dependencies/write sets and prepares isolated worktrees; it does not dispatch agents or integrate branches.
- `agent_runtime.py`: records lifecycle events in an append-only log and rebuilds a state projection under a cross-platform writer lock. Leases make abandoned active tasks detectable; retries remain explicit.

The event log is the runtime source of truth; the JSON projection is disposable. Agent adapters, dispatch, global concurrency limits and merge orchestration are intentionally not part of this increment. See [AGENT_DAG.md](AGENT_DAG.md) and [AGENT_RUNTIME.md](AGENT_RUNTIME.md).


## Agent coordinator (0.14.0)

`agent_coordinator.py` is the orchestration boundary between the declarative
DAG, durable Runtime and a provider-specific command adapter. It launches one
local worker at a time using an argv template and `shell=False`, supervises
its process and lease, captures a run report and enforces declared task write
paths. It uses the existing DAG and Runtime CLIs rather than duplicating their
state machines.

Worker success is not task completion: the coordinator enters `REVIEWING`.
An explicit independent-review record plus verified integration ancestry is
required before Runtime enters `COMPLETED`. Automatic review, branch merges,
pushes and worktree cleanup remain out of scope.
