# AI workflow rules

Merge this snippet into the project's `CLAUDE.md`. It is the always-loaded
router; the owning skill is the single source of truth for each rule. Keep
project-specific modules, paths and commands in the project file.

## Routing

| Request | Skill (authoritative rules live in its `SKILL.md`) |
|---|---|
| New feature, port/clone, migration, cross-module refactor, risky fix | `ai-feature-flow` — primary workflow; decides Tier 0/1/2 and delegates |
| Test, regress or accept an existing feature, migration, GUI, pipeline or permission behavior | `ai-test-flow` |
| Claim done / fixed / ready to commit or merge | `ai-verify` |
| Whole-branch or risk-flagged final review | `ai-risk-review` |
| Unresolved product decisions before building (skip when the user says to follow the workflow) | `ai-brainstorm` |
| Writing or changing behavior code | `ai-tdd` |
| Bug, failing or flaky test, crash, UI symptom (no popup, no response, frozen) | `ai-debug` |
| Execute a frozen multi-task plan with subagents | `ai-subagent-dev` |

Tier 0 (Q&A, code lookup, behavior-neutral one-line edit) is done directly with
no artifacts; do not invent a heavier process than the tier requires. A request
that mixes implementation and testing is split into phases. When the user names
a skill, follow it directly. On first use in a repository, run the plugin's
`init_workspace.sh` (see the plugin README).

## Non-negotiables (apply even when no skill is loaded)

- No command output, no claim of "pass", "fixed" or "all green". An
  unconfigured verifier reports SKIP, never PASS.
- No fix before root-cause investigation; for UI symptoms collect runtime
  evidence before reasoning from code alone.
- No production code without a failing test first; exceptions need explicit
  user consent.
- Review runs in a separate context from the implementer. A different model is
  recommended when available and never required; same-session self-review does
  not count.
- Follow the active skill's gates and artifact formats before delivery. If the
  project already has an equivalent build/test entry point, use it; do not
  change the build system for this plugin.

## Details live in the owning skill

Tiering, risk flags, phases, review cadence and session budget: `ai-feature-flow`.
Verification modes and the evidence gate: `ai-verify`. Review checklist and
budget: `ai-risk-review`. Test levels and failure classes: `ai-test-flow`.
Shared constants and artifact schemas: `docs/CONTRACTS.md`; CLI flags:
`docs/REFERENCE.md`; rationale and anti-patterns: `docs/METHODOLOGY.md`;
Windows GUI specifics: `docs/TESTING.md`.
