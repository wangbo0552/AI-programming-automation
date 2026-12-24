# Changelog

All notable changes to this project are documented here.

## 0.14.0 - 2026-12-24

### Added

- `scripts/agent_coordinator.py`: provider-neutral single-worker dispatch over
  the schema-1 DAG and durable Agent Runtime.
- Configurable argv-based CLI adapters (no shell execution), process/lease
  supervision, per-attempt logs and run reports.
- Task write-set enforcement; successful workers enter `REVIEWING` and do not
  unlock dependencies until explicit review approval and integrated commit
  ancestry are verified.
- `docs/AGENT_COORDINATOR.md` and an adapter configuration example.

### Fixed

- Runtime leases now cover active worker states `RUNNING` and `FIXING`, not
  `REVIEWING`; a long review wait no longer expires as a dead worker.
- Workspace initialization and Doctor now include the Coordinator script.

### Scope

- This increment dispatches one local worker at a time. Automatic review,
  branch merging, pushing, parallel worker pools and worktree cleanup remain
  explicit coordinator/operator responsibilities.

## 0.13.0 - 2026-12-24

### Added

- `scripts/agent_runtime.py`: durable task lifecycle management backed by an
  append-only `events.jsonl` log and a rebuildable atomic `state.json`
  projection.
- Explicit task state transitions, dependency completion gates, commit SHA
  provenance, retry attempts, start-time leases, heartbeats and stale-lease
  reconciliation.
- Cross-platform writer locking and runtime recovery tests, including
  concurrent task claims.
- Runtime workspace initialization/Doctor checks and
  `docs/AGENT_RUNTIME.md` operating guidance.

### Changed

- Bump plugin and marketplace metadata to `0.13.0`.
- Extend the shared contracts, CLI reference, architecture and README for the
  optional local Agent Runtime.

### Scope

- Agent dispatch, model adapters, automatic retries, branch merging and
  worktree cleanup remain explicit coordinator responsibilities.

## 0.12.0 - 2026-12-24

### Added

- `scripts/agent_dag.py`: schema-1 DAG validation, conservative write-set
  conflict grouping and Git worktree preparation. Only the first ready wave is
  created from a shared base; dependent tasks require an explicitly integrated
  base.
- `init_workspace.sh` now copies and version-checks `agent_dag.py` with the
  other project-local workflow scripts.

### Changed

- Bump plugin and marketplace metadata to `0.12.0`.

## 0.11.1 - 2026-12-23

### Fixed

- `scripts/session_status.py` SessionStart hook failed with
  `UnicodeEncodeError: 'gbk' codec can't encode character '\ufffd'` on Windows
  when the project had non-ASCII workspace artifacts. The hook forced UTF-8
  decoding on the `flow_check.py --status` child while Windows piped stdout
  defaults to the ANSI code page (GBK), turning GBK bytes into U+FFFD that the
  GBK stdout could not encode back. The hook now reconfigures its own stdio to
  UTF-8 and runs the child with `PYTHONIOENCODING=utf-8`/`PYTHONUTF8=1`.
- Tests: `HookTest` no longer injects `PYTHONIOENCODING=utf-8`, and a GBK-stdio
  case pins Chinese status output.
- `verify.sh auto` no longer fails open. Routed paths are the union of
  committed branch changes since `merge-base(AUTO_BASE, HEAD)`, uncommitted
  tracked changes and untracked non-ignored files. Previously an uncommitted
  docs edit hid committed source changes, a new source file that was not yet
  `git add`ed was invisible, and a missing `AUTO_BASE` ref (no `origin/main`,
  unfetched remote, non-git directory) silently printed "no build-affecting
  changes" and returned SKIP. An unresolvable `AUTO_BASE` now prints
  `cannot resolve AUTO_BASE ...; running full` and runs the full suite.
  `run_full_checks` replaces three duplicated full-run blocks.
- Tests: `VerifyShTest` fixtures now create a real `origin/main` ref, and new
  cases cover a committed source change behind a dirty docs file, an untracked
  new source file, and a missing baseline ref falling back to `full`.

### Changed

- Rules are single-sourced. Operative rules live only in their owning
  `skills/*/SKILL.md`; the ownership table and change policy are in
  `docs/CONTRACTS.md` sections 7 and 8 and `docs/ARCHITECTURE.md`.
- `templates/CLAUDE.snippet.md` slimmed from 108 lines / 12.0 KB to 48 lines /
  2.6 KB: always-on routing table, non-negotiables and pointers only; detailed
  tiering, review cadence, budgets and commands were removed and are loaded
  with the owning skill instead.
- `README.md` (408 -> 227 lines), `docs/METHODOLOGY.md` (267 -> 195 lines)
  and `docs/TESTING.md` (214 -> 109 lines) now give overviews, rationale and
  environment notes that link to the owning skill instead of restating its
  rules. `docs/TESTING.md` is explicitly the technical appendix of
  `ai-test-flow`.
- `docs/CONTRACTS.md` section 2 keeps only the shared tier/level vocabulary;
  `templates/plan.md`, `tier1.md` and `ledger.md` point to the owning skills
  for review cadence, review requirements and finding verification.
- `ai-verify`, `docs/REFERENCE.md`, `templates/workflow.env.example` and
  README describe the fixed `auto` routing behavior.
- Tests: `RuleOwnershipTest` enforces the router-only snippet budget (<= 50
  lines, <= 3500 bytes), long-form doc budgets, the ownership table, links to
  owning skills and the absence of copied rule parameters in non-owner docs.
- Version 0.11.1.

## 0.11.0 - 2026-12-22

### Added

- `hooks/hooks.json` + `scripts/session_status.py`: plugin SessionStart hook
  injects `flow_check.py --status` when the project has `.claude/ai` artifacts
  (silent otherwise).
- `verify.sh auto` mode routes by changed paths via `AUTO_LIB_PATHS`,
  `AUTO_APP_PATHS`, `AUTO_TEST_PATHS` (falls back to `full` when unset); step
  logs are written per run under `.claude/ai/logs/<stamp>/` so older summaries
  keep valid log paths; prints a `note:` when source changed but test
  cases/assertions did not grow vs the previous run.
- `flow_check.py --tier 1 --init` creates a `tier1.md` skeleton; `--archive`
  moves workspace artifacts into `history/<stamp>-<slug>/`; tier 2 delivery
  summarizes `behavior_diff.py` public-api/header/large/base-changed flags
  (`--behavior-base`, default `origin/main`).
- `doctor.py` checks `CLAUDE.md` for workflow triggers (`ai-feature-flow`,
  `ai-debug`, `ai-verify`, `ai-test-flow`) and warns when the snippet is
  missing; `--prune-runs <days>` cleans `test-runs/`; `--prune-logs` also
  removes per-run log directories.
- `ai-debug`: real-symptom trigger words (失效/不生效/没反应/不弹窗/不显示/卡死),
  runtime-observation-first rule for UI symptoms, and a troubleshooting timebox
  (2 falsified hypotheses or 10 minutes).
- `ai-feature-flow` / `ai-verify` / `ai-subagent-dev` / `ai-risk-review`:
  Tier 1 init hint + 5-second self-check, archive step, batch-vs-per-task
  review clarification, stronger reviewer model preference.
- `ai-test-flow`: permission/auto-mode preflight check for test data directories.
- Eval `skill-routing/debug-symptom` using real UI-symptom phrasing; tightened
  skill descriptions.

### Tests

- `VerifyShTest`: per-run log isolation, auto routing (lib/app/docs/unconfigured),
  test-growth note.
- `FlowCheckTest`: tier1 init, archive, behavior diff summary warning.
- `DoctorTest`: CLAUDE.md trigger warning, run-dir pruning, `--prune-runs`.
- `HookTest`: hooks manifest and session_status output.

### Changed

- Version 0.11.0.

## 0.10.0 - 2026-12-15

### Added

- `preflight.py`: relative paths resolve against the containing git repository
  root (config directory fallback outside git), so `.claude/ai/preflight.json`
  can use normal project-relative paths.
- `e2e_report.py`: `--results-jsonl` consumes one case object per line;
  repeatable `--exclude GLOB` omits private/backup evidence from the index.
- `tier1.md`: `## Behavior changes`, `## Test evidence` and `## Review delta`
  sections for user-visible changes, real-data coverage and post-review edits.
- `flow_check.py`: `git diff --check` whitespace gate; warns when a `fixed`
  review result has no filled `## Review delta`.
- `ai-feature-flow`: plan-first tiering for "plan/assessment" requests, a
  minimum real-data probe checklist for data/path-safety changes, and
  post-review delta rules.
- `ai-test-flow`: fixture data profile/scale-gap recording, defect loop
  (`fail(product)` -> `ai-debug` -> rerun same case with both evidence sets),
  GUI credential sourcing and project adapter rules, and `operation_ms` vs
  `ui_visible_ms` timing evidence.
- Templates/docs (`templates/e2e/test-plan.md`, data-migration playbook,
  `docs/TESTING.md`, `docs/REFERENCE.md`, `docs/CONTRACTS.md`,
  `docs/METHODOLOGY.md`, `templates/CLAUDE.snippet.md`) document the new rules.

### Changed

- `doctor.py` uses the same clang-format discovery order as
  `format_changed.py` (env, Visual Studio 2022, PATH), removing false warnings.
- Version 0.10.0.

### Tests

- `PreflightTest` covers git-root relative path resolution.
- `E2EReportTest` covers JSONL input and evidence `--exclude` globs.
- `FlowCheckTest` covers the `git diff --check` gate and `## Review delta`
  warning for fixed reviews.
- `DoctorTest` covers `CLANG_FORMAT` detection.

## 0.9.0 - 2026-12-14

### Changed

- Review independence is now defined by a separate context/session and a
  reviewer transcript, not by a different model. Single-model environments can
  pass delivery gates; model diversity is recorded and recommended when
  available.
- `flow_check.py`: the same implementer/reviewer model is allowed instead of
  failing; `--check-review` verifies the transcript exists and matches the
  ledger reviewer model instead of requiring a different model.
- `ai-subagent-dev` documents fallbacks when subagent tools or a second model
  are unavailable.
- `docs/ARCHITECTURE.md` distinguishes workflow gates from method-level
  discipline; `ai-feature-flow` states the Tier 1 task-count guidance as
  advisory (`通常 ≤4`), matching README and CONTRACTS.

### Fixed

- README eval example now uses `--case skill-routing/test-flow`, matching
  `evals/README.md`.
- `.gitignore` ignores local worktrees under `.claude/worktrees/`.

### Tests

- `FlowCheckTest` accepts same-model provenance and rejects a transcript that
  does not match the ledger reviewer model.
- `DocsConsistencyTest` checks skill lists, the release tag, and eval case
  assets across README, INSTALL_TEST and the CLAUDE snippet.

## 0.8.0 - 2026-12-14

### Added

- `ai-brainstorm` skill: clarifies unresolved product decisions (goals, non-goals, scope, priorities, compatibility and UX trade-offs), asks unresolved decisions in one batch with recommended defaults, and returns a decision record without writing artifacts or implementing.
- `ai-tdd` skill: red-green-refactor workflow with a mandatory failing-test gate, Qt/QTest practices, GUI assertion-first fallback and `references/writing-good-tests.md`.
- `ai-subagent-dev` skill: task-by-task execution with file-based task briefs, fresh implementer subagents (`ai-tdd`), independent task reviewers (spec compliance + code quality), a three-round scoped fix loop, ledger ownership in the main session, and a mandatory whole-branch `ai-risk-review` final review.
- `ai-subagent-dev` prompt templates: `prompts/implementer.md`, `prompts/task-reviewer.md`, `prompts/re-review.md`.
- Eval cases: `skill-routing/brainstorm`, `skill-routing/tdd`, `skill-routing/subagent-dev`.

### Changed

- `ai-feature-flow`: Phase 1 uses `ai-brainstorm`; Phase 2 uses `ai-tdd` per task and `ai-subagent-dev` for independent multi-task plans. Removed the last external plugin reference.
- `ai-debug`: Phase 4 references `ai-tdd` for the failing-test procedure.
- `templates/CLAUDE.snippet.md`, README, CONTRACTS, METHODOLOGY, ARCHITECTURE and INSTALL_TEST document the three new method skills and the workflow/method skill split.
- Version 0.8.0. Brainstorming, TDD, debugging and subagent execution methods are inspired by Superpowers (MIT), rewritten for this plugin's contracts and Windows C++/Qt context. The plugin has no runtime dependency on external skill plugins.

### Tests

- `PluginManifestTest` expects eight skills, checks the new skill assets and prompts, verifies routing handoffs, and asserts that skills and the CLAUDE snippet contain no external plugin references.
- `DocsConsistencyTest` includes the three new method skills in the description boundary check.

## 0.7.0 - 2026-12-14

### Added

- `ai-debug` skill: systematic debugging workflow with four phases (root-cause investigation, pattern analysis, hypothesis testing, minimal fix with regression proof), red flags, rationalization checks and a diagnosis report contract (`file:line`, evidence, minimal fix, regression command).
- `ai-debug` references: `root-cause-tracing.md`, `defense-in-depth.md`, `condition-based-waiting.md`.
- `ai-feature-flow`, `ai-test-flow` and `ai-verify` hand repeated or unclear failures to `ai-debug`; the calling flow still owns tiers, gates, artifacts and test failure classification.
- Eval case `skill-routing/debug`.

### Changed

- Version 0.7.0. Debugging method inspired by Superpowers (MIT) `systematic-debugging`, rewritten for this plugin's contracts and Windows C++/Qt context.
- `templates/CLAUDE.snippet.md`, README, CONTRACTS, METHODOLOGY, ARCHITECTURE and INSTALL_TEST document `ai-debug` boundaries and handoffs.

### Tests

- `PluginManifestTest` expects five skills and checks the `ai-debug` skill, its references and the handoffs from the other skills.
- `DocsConsistencyTest` includes `ai-debug` in the skill description boundary check.

## 0.6.0 - 2026-12-14

### Added

- `preflight.py`: `elevation_match` compares the driver and target process tokens (elevation + integrity RID) and fails with a `-Elevate` hint when UIPI would block input or UIA.
- `uia_smoke.ps1`: startup elevation self-check (`ELEVATION_MISMATCH` -> `BLOCKED(environment)`, exit 3), `-Elevate` one-shot UAC relaunch, and `environment.driverElevation/targetElevation/elevationCount` in `-Report`.
- `uia_smoke.ps1`: `click_at` and `refresh` actions for controls without UIA children and for stale frames after programmatic page switches.
- `uia_to_cases.py`: `BLOCKED -> blocked(environment)` plus a synthetic blocked case when the report is blocked without a blocked step.
- `ai-test-flow`: Phase 1 now requires the `doctor.py`/VERSION workspace check and `elevation_match`, and forbids hand-rolling a UIA driver when the workspace scripts are missing.
- `templates/ui-smoke/README.md`, `docs/TESTING.md`: Qt table-cell/tristate/stale-frame/native folder picker caveats and the one-UAC elevation workflow.

### Changed

- `templates/e2e/preflight.example.json` uses `elevation_match` for the GUI elevation check.
- `templates/CLAUDE.snippet.md`, `README.md`: elevation/UIPI delivery rules.

### Tests

- `PreflightTest` covers `elevation_match` on Windows and the non-Windows error.
- `UiToCasesTest` covers `BLOCKED` mapping and the synthetic block.
- `PluginManifestTest` checks the new UI smoke actions and elevation strings.

## 0.5.0 - 2026-12-14

### Changed

- Tiering separates feature-level Tier from task-level risk flags. Tier 1 covers one-session, revertible changes, including cross-module additive wiring; `data`/`concurrency`/`contract`/`security` flags trigger a focused review without baseline/plan/ledger.
- Tier 2 is reserved for irreversible changes, multi-session or unreviewable diffs, and whole-branch final review. "More than 4 tasks" is a multi-session warning, not a hard trigger.
- `tier1.md` adds `## Risk flags` and `## Review`; `flow_check.py` warns when a flagged change lacks a review, fails under `--strict`, and shows the risk flags in `--status`.
- `ai-risk-review` can review a Tier 1 risk-flagged diff without baseline/plan; `ai-verify` points to `--strict` for flagged Tier 1 delivery.
- README, METHODOLOGY, CONTRACTS, REFERENCE and the CLAUDE snippet describe the two-level model.

### Added

- Eval cases: `tier1-cross-module`, `tier1-risk-review`, `tier2-contract`.

### Tests

- `FlowCheckTest` covers flagged-review warnings, strict failures and legacy `tier1.md`; `TemplateContractTest` fills the real `tier1.md` template.

## 0.4.0 - 2026-12-14

### Added

- `project_profile.py`: `auto|cmake-qt|qmake-qt|msbuild-qt|generic` profiles generate a starting `workflow.env` and `preflight.json`; generated env files are source-tested.
- `doctor.py`: checks Python/bash/git, workspace scripts, config, git exclude, logs, version and optional tools; `--prune-logs <days>` removes old `.log/.md/.json` evidence files.
- `uia_to_cases.py`: converts `uia_smoke.ps1 -Report` step JSON into `cases.json`; a failed report with no failed step gets a synthetic failure.
- `flow_check.py`: `--status` (current state and next action), `--tier 1` (`tier1.md`), `--check-git` (commit hashes), `--check-review` (reviewer transcript model), artifact frontmatter schema checks.
- `templates/tier1.md`: Tier 1 fast path (change, targeted verification, risk/rollback, commit).
- Artifact frontmatter (`schema: 1`, `artifact`) with contract tests against the real templates.
- `docs/CONTRACTS.md`, `docs/ARCHITECTURE.md`, `docs/REFERENCE.md`.
- `evals/skill-routing/`: plugin eval suite for the four skills plus a Tier 0 negative case; the first `test-flow` run scored 1.00 vs 0.00 baseline (Δ +1.00).
- `verify.sh`: `TEST_CMDS`, `TEST_CASES_REGEX`, `TEST_ASSERTIONS_REGEX`, `summary-*.json` and `--json-out`.
- `init_workspace.sh`: `--profile`, `--check`, `VERSION`, and copies `doctor.py`/`uia_to_cases.py`.
- `templates/data-migration/cases.example.json`; the generic E2E example is now a desktop settings smoke.

### Changed

- `ai-feature-flow` delegates detailed review/verification rules to `ai-risk-review`/`ai-verify`, adds a resume step via `flow_check --status`, and uses `tier1.md` for Tier 1.
- `ai-verify` explicitly consumes `ai-test-flow` evidence and supports `--check-git --check-review`.
- `ai-test-flow` documents the UIA report -> cases -> report chain.
- `ai-risk-review` records the reviewer transcript in the ledger.
- Ledger Phase 6 metrics add escaped defects, Tier 1 lead time and rework ratio.
- README, METHODOLOGY, TESTING, INSTALL_TEST and the CLAUDE snippet describe the new gates and profiles.
- `templates/personal-test/` is declared an independent example; `verify.sh` is the repository evidence runner.

### Fixed

- `flow_check.py` detects schema drift and can verify commit hashes and the reviewer transcript instead of trusting ledger strings.
- `verify.sh` records cases/assertions in machine-readable evidence instead of only printing them.
- Profile-generated `workflow.env` quoting is covered by a bash source test.

## 0.3.0 - 2026-12-14

### Added

- `scripts/flow_check.py`: Tier 2 delivery gate for `baseline.md`, `plan.md` and `ledger.md` (baseline fields, closed tasks and manual acceptance, independent review provenance, verified findings); supports `--phase plan|delivery`, `--json-out` and `--strict`.
- `e2e_report.py --allow-all-skip`: explicit acceptance of a run with zero passed cases.
- `init_workspace.sh` copies `flow_check.py`; install checklist covers its expected FAIL on empty skeletons.

### Changed

- Test levels are now `L0/L1/L2` (smoke/targeted/full E2E), separated from the feature `Tier 0/1/2`; README, skills, METHODOLOGY, TESTING and templates updated.
- Skill descriptions declare boundaries: `ai-feature-flow` (not testing/evidence), `ai-test-flow` (not implementation/delivery gate), `ai-verify` (not E2E design/risk review), `ai-risk-review` (not routine verification/fixes).
- README and METHODOLOGY state the default scope is Windows C++/Qt desktop apps; data migration is an optional scenario.
- `flow_check.py --phase delivery` is wired into `ai-feature-flow` Phase 5, `ai-verify`, the CLAUDE snippet, METHODOLOGY and the install checklist.

### Fixed

- `e2e_report.py`: a run with zero passed cases now reports `SKIP` (exit 3) instead of `PASS`; `--allow-all-skip` is required to accept it.
- `e2e_report.py`: `classification` defaults now follow the status (`blocked -> environment`, `skip -> expected`, `pass/fail -> product`), and JSON records `classification_source`.
- JSON and Markdown readers accept a UTF-8 BOM, matching PowerShell 5.1 output on Windows.

## 0.2.0 - 2026-12-11

### Added

- `skills/ai-test-flow`: a standalone testing workflow for existing features, migrations, desktop GUI and data pipelines (T0/T1/T2 tiering; plan → preflight → sandbox → execute → evidence → cleanup → report gates).
- `scripts/preflight.py`: config-driven environment checks (files, disk, writability, SQLite write probe, build freshness, processes, ports, commands, env, elevation) with JSON evidence and `0/1/2/3` exit codes.
- `scripts/e2e_report.py`: merge case results and evidence into `report.md`/`report.json`; separates product failures, expected skips and environment blocks.
- `scripts/db_snapshot.py`: SQLite snapshot/diff with row digests and optional full-row added/removed detection.
- `scripts/package_verify.py`: SHA-256 manifest generation/verification for file bundles.
- `templates/e2e/`: test plan, case schema, preflight example and run layout.
- `templates/data-migration/`: migration test playbook, plan and case examples (import/export, duplicate, reference conflict, round-trip, post-import analysis).
- `docs/TESTING.md`: evidence pyramid, preflight checklist, sandbox contract, failure taxonomy, desktop GUI/UIPI notes and anti-patterns.
- `templates/ui-smoke/uia_smoke.ps1`: `wait_for`, `assert_text`, `expect_dialog`, `dismiss_dialog`, `toggle`, `get_state`, `process_alive`, `crash_check`, `keys`, optional failure screenshot and per-step JSON report.
- `templates/personal-test/personal-test.env.example` and a runnable `run.example.sh` with preflight/cleanup/regression modes.

### Changed

- `ai-verify` documents E2E evidence and the `fail(product)` / `blocked(environment)` / `skip(expected)` classification.
- `ai-feature-flow` Phase 0 adds environment preflight and artifact invariants; Phase 5 routes behavior/data/UI tests through `ai-test-flow`.
- `ai-risk-review` adds a test-execution safety checklist.
- `templates/CLAUDE.snippet.md` documents the test-flow trigger and E2E evidence rule.
- `init_workspace.sh` copies the four new helper scripts.
- README, METHODOLOGY, INSTALL_TEST and the marketplace manifest describe the four skills and the new test flow.

## 0.1.2 - 2026-12-11

### Added

- `scripts/check.sh`: single local/CI check entry (shell syntax, shellcheck, Python compile, unit tests, plugin validation; optional tools skip with a notice).
- `templates/baseline.md` and `templates/plan.md`; `init_workspace.sh --with-skeletons` generates the baseline, plan and ledger skeletons.
- `verify.sh`: per-run summary artifact under `.claude/ai/logs/summary-*.md`, configurable `ERROR_PATTERN`, and `--allow-empty` for intentional no-op runs.
- Ledger review provenance (implementer/reviewer model and session).
- CI matrix: Python 3.10/3.12 on Ubuntu plus a Windows job.

### Changed

- `verify.sh` now runs configured commands from the repository root and reports `RESULT: SKIP` (exit 3) when no step is configured; `RESULT: PASS` requires at least one executed step.
- `format_changed.py` covers staged changes (`git diff HEAD`) and accepts `--base <ref>` for branch-wide checks.
- Skills document the optional `superpowers` fallback, the new `verify.sh` exit codes and `--with-skeletons`.
- README, CLAUDE snippet and examples describe the new check entry and error pattern.

### Fixed

- Build commands could run in the caller's directory instead of the repository root.
- Changed-line formatting silently ignored staged and already-committed branch changes.

## 0.1.1 - 2026-12-11

### Added

- `scripts/init_workspace.sh`: one-command workspace bootstrap that copies the helper scripts, creates `workflow.env` from the template and adds only the generated `.claude/ai/` to the repository-local git exclude. Idempotent; `--force` overwrites scripts, `--force-config` overwrites `workflow.env`. The script checks every copy/write and fails with a non-zero exit code.
- `templates/review-brief.md`: independent review brief with input trimming, two-stage review, out-of-scope rules, budget and severity gate.
- `templates/port-task-brief.md`: port/clone task brief (reference inventory, copy + targeted diff, adaptation table, fidelity checklist).
- `templates/ledger.md`: ledger skeleton covering tasks, deviations, review findings and the four Phase 6 metrics.
- `templates/ui-smoke/`: generic Windows UI Automation smoke driver (step JSON, element discovery dump, screenshots) plus usage notes.
- Phase 6 metric definitions in `ai-feature-flow`.

### Changed

- `ai-feature-flow` and `ai-risk-review`: review input is limited to the branch diff, new-file list, baseline and plan; two-stage review; third-party internals and pre-existing reference limits are explicitly out of scope; the review budget is observable (changed files + direct callers, ≤20 files, ≤15 findings, list uncovered items); Critical/Important findings are reported individually.
- `ai-feature-flow` description now covers new features, ports, migrations and risky fixes; `templates/CLAUDE.snippet.md` adds workflow precedence so brainstorming hooks cannot replace the workflow gates.
- Phase 0 documents workspace initialization, one-shot build authorization, configuration-authority probes and a code-intelligence fallback.
- `session_metrics.py`: build detection splits commands on newlines/separators (quote-aware), strips env assignments and wrappers, and recognizes `msbuild`, `cmake --build`, `ninja`, `make`, `mingw32-make`, `gmake`, `nmake` and `jom`; subagent transcripts under `<session>/subagents/agent-*.jsonl` (and legacy root-level `agent-*.jsonl`) are included; token counts, cache creation and a subagent table are reported.
- `templates/ui-smoke/uia_smoke.ps1`: DPI awareness, window-title matching and retry, element enabled/offscreen checks, `.png`-only screenshots with disposal, stderr failures and empty-step validation.

### Fixed

- `session_metrics.py` counted `where msbuild`, grep patterns and log reads as builds (one real session reported 10 builds for 4 actual `msbuild` invocations).
- Subagent token and tool usage was invisible to the metrics (one review run used 165 tool calls and ~387k output tokens without appearing in the report).
- Sessions without `cost-state` events no longer imply a zero cost; the report labels the cost as main-session-only and prints token counts instead.

## 0.1.0 - 2026-12-11

### Added

- `ai-feature-flow`: tiered feature workflow with baseline contracts, planning, batched implementation, independent review and delivery gates.
- `ai-verify`: evidence-based verification discipline for builds, tests and UI smoke checks.
- `ai-risk-review`: risk checklist for data safety, crash recovery, concurrency, transactions and path handling.
- Generic helper scripts: `verify.sh`, `behavior_diff.py`, `format_changed.py`, `session_metrics.py`.
- Templates: `workflow.env.example`, `CLAUDE.snippet.md`, personal-test skeleton.
- `docs/METHODOLOGY.md`: a project-independent description of the workflow with diagrams.
- Marketplace metadata so the repository can be installed as a Claude Code plugin.
- GitHub Actions validation: shell syntax, shellcheck, Python compile, unit tests and plugin validation.
- Unit tests for `verify.sh`, `behavior_diff.py`, `session_metrics.py`, `format_changed.py` and the plugin manifest.
- Minimal example configuration under `examples/minimal/`.
- Configurable test-summary regex (`TEST_RESULT_REGEX`) and configurable audit heuristics.
- Bilingual skill descriptions for public discoverability.
- End-to-end install checklist under `docs/INSTALL_TEST.md`.
