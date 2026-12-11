# Changelog

All notable changes to this project are documented here.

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
