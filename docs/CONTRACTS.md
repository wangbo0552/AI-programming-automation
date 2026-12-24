# Contracts

This file is the maintainers' single source of truth for the **machine
contracts** shared by the skills, the scripts and the artifact templates:
exit codes, shared vocabulary, failure classes, artifact schemas and JSON
fields. Skills remain self-contained at trigger time, but every shared constant
below must match this file; update the contract, the code and the tests in one
change.

Operative workflow rules (what the agent must do, and when) are a different
kind of contract. Each one is written once, in its owning `SKILL.md`; see
[section 7](#7-rule-ownership-single-source). This file only names the shared
vocabulary those rules use.

Schema version: **1**. A breaking change to an artifact format bumps it.

## 1. Exit codes

| Tool | 0 | 1 | 2 | 3 |
|---|---|---|---|---|
| `verify.sh` | PASS | FAIL | config/usage | SKIP (nothing ran) |
| `preflight.py` | PASS | FAIL | config/usage | SKIP (no blocking checks) |
| `e2e_report.py` | PASS | FAIL | usage | BLOCKED (environment) or SKIP (empty / all skip) |
| `flow_check.py` | PASS | FAIL | config/usage | not used |
| `doctor.py` | PASS | FAIL | usage | not used |
| `uia_to_cases.py` | OK | not used | usage/parse | not used |

Every tool uses `0` = PASS and `1` = FAIL; `2` is usage/config. Code `3`
means SKIP or BLOCKED, as noted per tool. Consumers that need to distinguish
`BLOCKED` from `SKIP` must read `report.json`'s `status`, not the exit code
alone. `flow_check.py --status` always exits 0 when the workspace is readable;
it is a status command, not a gate.

## 2. Risk tiers and test levels (shared vocabulary)

This section fixes the names only. Criteria, decision order, process, review
cadence and examples are rules owned by the skills; this file does not restate
them.

- Feature risk vocabulary (`ai-feature-flow`): `Tier 0`, `Tier 1`,
  `Tier 1 (risk flag)`, `Tier 2`. "Tier 1 (risk flag)" is not a fourth tier;
  it is Tier 1 with a focused review. Task risk flags are `data`,
  `concurrency`, `contract` and `security`. "More than 4 tasks" is only a
  warning for multi-session work; the hard trigger is that one session cannot
  finish and self-verify the change.
- Test depth vocabulary (`ai-test-flow`): `L0` smoke, `L1` targeted, `L2`
  full E2E. `Tier 0/1/2` measures change risk and `L0/L1/L2` measures test
  depth; they are different scales. Never write `T0/T1/T2` for test depth.

## 3. Test failure classification

| Status | Classification | Meaning |
|---|---|---|
| `pass` | `product` | expected result observed |
| `fail` | `product` | product defect; blocks delivery |
| `skip` | `expected` | expected rejection, known limit, intentionally not run |
| `blocked` | `environment` | permission/model/GPU/dependency/session issue |

When `classification` is omitted, `e2e_report.py` derives it from `status`.
`e2e_report.py --results-jsonl` reads one JSON case object per line; `--exclude`
accepts repeatable globs that omit evidence paths from the report index.
A crash is `fail(product)` unless the test is specifically about crash
recovery. A report with zero `pass` cases is `SKIP`, not `PASS`; use
`--allow-all-skip` only with a named acceptor.

## 4. Artifact schemas

All artifacts start with frontmatter:

```markdown
---
schema: 1
artifact: <baseline|plan|ledger|tier1>
---
```

`plan.md` additionally declares `tier: 2`; `tier1.md` declares `tier: 1`.
Templates under `templates/` carry the same frontmatter.

### `baseline.md`

Required sections and bullet labels:

- `## Baseline verification`: `Command`, `Exit code` (0 or 1),
  `Cases / assertions`, `Known red`, `Log path`.
- `## Behavior contract (must not change)`: at least one filled bullet.
- `## Module boundary whitelist`: at least one filled bullet.
- `## Real-data probes (read-only)`: recommended; missing produces a warning.

`## Repository state` should contain `Base ref / commit`; `--check-git`
verifies the hash exists.

### `plan.md`

Required sections:

- `## Goal`: non-placeholder content.
- `## Scope / non-goals`: `In scope` and `Non-goals` bullets.
- `## Frozen interfaces`: at least one filled bullet.
- `## Tasks`: a 4-column table (`#`, task, test/verification command, status);
  status is `todo`, `doing`, `done`, `blocked` or `skipped`. Delivery requires
  every task `done`.
- `## Manual acceptance`: checklist items; unchecked items need
  `accepted by` / `risk acceptor` / `风险接受` to count as closed.
- `## Risks`: recommended; empty produces a warning.

### `ledger.md`

Required sections:

- `## Tasks`: a 5-column table (`#`, task, commit, evidence, status); evidence
  and status must be filled.
- `## Review provenance`: `Implementer model / session`,
  `Reviewer model / session`, `Reviewer agent / transcript`, `Review date`,
  `Review input`. Record both models; a different reviewer model is
  recommended when available but not required. Independence comes from a
  separate context/session. `--check-review` reads the transcript and verifies
  it exists and matches the recorded reviewer model.
- `## Review findings`: a 5-column table (`#`, finding, severity, verified,
  disposition); every finding must be verified and disposed.
- `## Deviations`: any non-empty row needs an approver.
- `## Metrics (Phase 6)`: recommended; empty produces a warning.

`--check-git` verifies every commit hash recorded in the ledger.

### `tier1.md`

Required sections:

- `## Change`: what/why/files.
- `## Targeted verification`: `Command`, `Exit code`, `Cases / assertions`,
  `Log path`.
- `## Risk flags`: `data`, `concurrency`, `contract`, `security` each
  `yes`/`no`, plus `Notes`.
- `## Behavior changes`: recommended; user-visible contract/error-timing changes
  and compatibility impact.
- `## Test evidence`: recommended; report path and real-data coverage/scale gap.
- `## Review`: required when any risk flag is `yes`; `Reviewer / model`,
  `Findings`, `Result`.
- `## Review delta`: required when the review result is `fixed` or code changes
  after review; record `Changes after review`.
- `## Risk / rollback`: recommended.
- `## Commit`: commit hash or suggested message.

Missing `## Risk flags` on a legacy file is a warning; `--strict` turns
warnings into failures. A `yes` flag without a filled `## Review` is a warning,
and a failure under `--strict`. A `fixed` review result without a filled
`## Review delta` is also a warning (failure under `--strict`). `flow_check.py`
reports whitespace errors from `git diff --check` as a failure.

## 5. Machine-readable outputs

| Tool | Output |
|---|---|
| `verify.sh` | `summary-*.md` and `summary-*.json` under `.claude/ai/logs/`; per-run step logs under `.claude/ai/logs/<stamp>/` |
| `preflight.py` | `--json-out`: `{status, checks[], source, duration_ms}` |
| `e2e_report.py` | `report.json`: `{status, totals, warnings, cases[], evidence[]}` |
| `flow_check.py` | `--json-out`: `{status, phase, tier, summary, checks[]}` |
| `doctor.py` | `--json-out`: `{status, checks[]}` |

JSON is UTF-8; readers accept an optional BOM (PowerShell 5.1 output).
`preflight.py` resolves relative paths against the containing git repository
root, falling back to the configuration directory outside git.
`flow_check.py --tier 1 --init` writes a `tier1.md` skeleton; `--archive` moves
baseline/plan/ledger/tier1 into `.claude/ai/history/<stamp>-<slug>/`. Tier 2
delivery adds a `behavior.diff` check summarizing `behavior_diff.py` flags
against `--behavior-base` (default `origin/main`).

## 6. Skill boundaries

| Skill | Owns | Does not own |
|---|---|---|
| `ai-feature-flow` | phase order, gates, artifact handoffs | detailed review/test/verification rules (delegated) |
| `ai-test-flow` | test design, execution, evidence, cleanup | implementation; final delivery gate |
| `ai-verify` | build/test evidence gate | E2E design/execution; full-branch risk review |
| `ai-risk-review` | static risk checklist and findings | routine verification; implementing fixes |
| `ai-debug` | failure diagnosis: reproduction, root cause, minimal fix, regression evidence | tiering/gates, E2E design/execution, delivery verification, branch risk review |
| `ai-brainstorm` | product decision clarification and decision record | tiering, plan artifacts, implementation, testing |
| `ai-tdd` | red-green-refactor cycle and test validity (including assertion-first GUI fallback) | E2E design/execution; delivery gate; root-cause investigation |
| `ai-subagent-dev` | subagent task loop: task brief, implementer dispatch, independent task review, scoped fix loop | tiering, plan ownership, ledger ownership, final whole-branch review |

The E2E handoff is: `ai-test-flow` produces `report.json` + `evidence/`;
`ai-verify` consumes them; it does not re-design or re-run the suite.

The debugging handoff is: `ai-feature-flow`, `ai-test-flow` and `ai-verify`
hand off repeated or unclear failures to `ai-debug`; it returns a diagnosis
report (symptom/reproduction, root cause with `file:line`, evidence, minimal
fix, regression test/command). The calling flow remains responsible for
tiers, gates and artifacts; the diagnosis is recorded in `tier1.md`,
`ledger.md` or verification evidence as appropriate. `ai-debug` does not own
test classification: `blocked(environment)` from `ai-test-flow` is not a
product bug.

Method-skill handoffs:

- `ai-brainstorm` returns a decision record (goals, non-goals, constraints,
  confirmed decisions, recommended defaults, acceptance). `ai-feature-flow`
  writes confirmed decisions into `plan.md` (`Scope / non-goals`,
  `Frozen interfaces`, `Manual acceptance`) and records assumptions in risks
  or the ledger. It does not write artifacts or implement.
- `ai-feature-flow` Phase 2 and `ai-debug` Phase 4 call `ai-tdd` for behavior
  changes. It returns RED/GREEN command evidence to the calling flow; it does
  not own E2E suites or the delivery gate.
- The main session or `ai-feature-flow` Phase 2 uses `ai-subagent-dev` for
  frozen multi-task plans with independent tasks. Task briefs, implementer
  reports and review packages are files under `.claude/ai/subagent/`. The main
  session owns `ledger.md`, commit records and gates. Per-task reviews do not
  replace the `ai-risk-review` whole-branch final review; the reviewer
  model/session and transcript go into `ledger.md` `## Review provenance`.

## 7. Rule ownership (single source)

Operative rules are written once, in the file that owns them. Every other file
routes to the owner, links to it, or shows an example; it does not restate the
rule. If you need to change a rule, change only the owner and the tests that
pin it. `README.md`, `docs/METHODOLOGY.md`, `docs/TESTING.md` and
`templates/CLAUDE.snippet.md` are never authoritative for a rule owned by a
skill.

| Rule domain | Single owner |
|---|---|
| Always-on routing, precedence and non-negotiables | `templates/CLAUDE.snippet.md` (router only, at most 50 lines) |
| Feature tiers, task risk flags, phases, review cadence, session budget, feature delivery gates | `skills/ai-feature-flow/SKILL.md` |
| Test levels, test phases, sandbox, failure classification, defect loop, test evidence | `skills/ai-test-flow/SKILL.md` |
| Verification modes, evidence gate, verify.sh usage rules | `skills/ai-verify/SKILL.md` |
| Review independence, scope, budget, checklist, finding format, delta re-review | `skills/ai-risk-review/SKILL.md` |
| Product decision clarification and decision record | `skills/ai-brainstorm/SKILL.md` |
| Red-green-refactor and test-quality discipline | `skills/ai-tdd/SKILL.md` (+ `references/`) |
| Root-cause debugging, runtime evidence for UI symptoms, timebox | `skills/ai-debug/SKILL.md` (+ `references/`) |
| Subagent task loop, fix rounds, whole-branch handoff | `skills/ai-subagent-dev/SKILL.md` (+ `prompts/`) |
| Exit codes, vocabulary, failure classes, artifact schemas, JSON fields | `docs/CONTRACTS.md` + scripts + tests |
| CLI flags, environment variables, JSON shapes | `docs/REFERENCE.md` |
| Artifact section layout | `templates/baseline.md`, `plan.md`, `ledger.md`, `tier1.md` + `flow_check.py` |
| Windows UIA, preflight and Qt environment notes | `docs/TESTING.md` (technical appendix, non-normative) |
| Rationale, diagrams, anti-patterns, adoption | `docs/METHODOLOGY.md` (non-normative) |
| Overview, install, quick start | `README.md` (non-normative) |
| Derived copies: reviewer/subagent prompts, eval prompts and grader criteria | `templates/review-brief.md`, `skills/ai-subagent-dev/prompts/`, `evals/skill-routing/` — test oracles and instantiated prompts; they must be updated in the same change as their owner |

`RuleOwnershipTest` in `tests/test_scripts.py` enforces the router-only snippet
budget, the documentation budgets and the absence of copied rule bodies in
non-owner docs.

## 8. Change policy

Classify the change before editing:

- **Operative rule** (what the agent must do): edit only its owner in the
  table above, plus the tests that pin it. Do not copy the new wording into
  README, METHODOLOGY, TESTING or the CLAUDE snippet; link to the owner. If a
  pointer or summary became wrong, fix the pointer, not a second copy.
- **Shared constant or artifact field** (exit code, tier/level name,
  classification, artifact label, JSON field, schema): update this file, the
  script and its tests, the affected skills/templates, and CHANGELOG.
- **CLI flag or environment variable**: update `docs/REFERENCE.md`, the script,
  its tests and CHANGELOG; if it changes routing behavior, update the owning
  skill (`ai-verify` for `verify.sh`).

Then run `bash scripts/check.sh`; contract, template and rule-ownership tests
must pass.

## 9. Agent DAG plan and worktree contract

The optional agent_dag.py planner consumes a UTF-8 JSON file with this schema:

    {
      "schema": 1,
      "tasks": [
        {"id": "camera", "depends_on": [], "paths": ["src/camera/**"]},
        {"id": "storage", "depends_on": [], "paths": ["src/storage/**"]},
        {"id": "integration", "depends_on": ["camera", "storage"],
         "paths": ["src/app/**"]}
      ]
    }

- The root contains only schema and tasks; schema must equal 1.
- Each task contains id (unique stable identifier), optional depends_on, optional paths, and optional branch.
- depends_on must reference existing task IDs and must be acyclic.
- Each paths entry is a repository-relative write root. A trailing /* or /** is accepted and conservatively treated as the containing directory. Parent/child paths overlap; comparisons are case-folded for Windows safety. Unsupported glob forms, absolute paths and .. traversal are rejected.
- A task without paths has an unknown write set and is exclusive: it must not share an execution wave with any other task.
- Waves are scheduling groups, not proof that tasks have been executed or reviewed. A wave may share one base only because declared write sets are disjoint; inaccurate declarations can still cause real conflicts.

Worktree creation rules:

- worktree-root requires an explicit base that resolves to a commit.
- Without task, the command prepares only the first ready wave from that common base. It does not create downstream task worktrees from stale bases.
- Use task <id> for a later task only after its prerequisites have been integrated; pass the commit/ref that contains those integrated changes as base. The caller is responsible for verifying dependency integration.
- The primary repository must be clean before creation. A matching existing worktree path/branch is reused; an unrelated existing path or branch is rejected rather than overwritten.
- The planner never launches agents, merges branches, commits, pushes, deletes worktrees or resolves merge conflicts. Those actions remain explicit coordinator responsibilities.

## 10. Agent runtime event log

The optional `agent_runtime.py` uses schema 1 JSONL events as the authoritative history; `state.json` is a rebuildable projection and must never be edited as the source of truth.

- Event envelope: `schema`, monotonically increasing `seq`, unique `event_id`, `kind`, UTC `timestamp`; event-specific fields follow.
- Event kinds: `plan_created`, `task_created`, `transition`, `heartbeat`.
- Task states: `PENDING`, derived `READY`, `RUNNING`, `REVIEWING`, `FIXING`, `COMPLETED`, `FAILED`, `CANCELLED`.
- A task becomes `READY` only when every dependency is `COMPLETED`. `COMPLETED` requires a 40-character commit SHA. `FAILED` requires a reason. Retry is explicit: `FAILED|CANCELLED -> READY -> RUNNING`.
- Active states use a lease. Expired leases are reconciled to `FAILED`; no automatic retry or agent relaunch occurs.
- The event log is append-only. A malformed or discontinuous log fails closed. The projection is atomically replaced after each event and can be rebuilt from the log.
- Runtime locking is advisory and local-filesystem scoped. Do not share one state directory across hosts or network filesystems.
