# Architecture

The plugin has three layers. The boundary between them is the reason the
workflow stays testable instead of becoming one large prompt.

```text
policy        skills/ + docs/ + templates/CLAUDE.snippet.md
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
| Core protocol | `init_workspace.sh`, `project_profile.py`, `verify.sh`, `preflight.py`, `e2e_report.py`, `uia_to_cases.py`, `db_snapshot.py`, `package_verify.py`, `flow_check.py`, `doctor.py`, `check.sh` | command-driven; usable across projects |
| C/C++ adapters | `behavior_diff.py` (include/tests layout), `format_changed.py` (clang-format, VS 2022 search) | replace or configure for another toolchain |
| Claude Code adapter | `session_metrics.py` (transcript JSONL, subagents), `hooks/hooks.json` + `session_status.py` (SessionStart status injection) | tied to the Claude Code transcript and hook format |
| Windows UI adapter | `templates/ui-smoke/uia_smoke.ps1` | Windows UI Automation only |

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
skills) and a dozen scripts. A
`core/` + `adapters/` directory split would express the table above more
strongly, but it would also churn every copy path, test and README. The current
compromise is an explicit core/adapter table and a documented contract; revisit
the split if the script count grows or a second platform adapter is added.

## Change policy

Shared constants (exit codes, tiers, levels, failure classes, artifact labels,
JSON fields) live in [`CONTRACTS.md`](CONTRACTS.md). A change to one of them
must update the contract, the script and its tests, the skills, the templates
and the CHANGELOG in the same commit.
