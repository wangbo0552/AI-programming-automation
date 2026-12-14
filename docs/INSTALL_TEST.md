# End-to-end install test

Run this after pushing to GitHub. It is the gate local validation cannot
cover.

## 1. Install from the marketplace

In a clean Claude Code session:

```text
/plugin install ai-workflow --marketplace wangbo0552/AI-programming-automation
```

Choose the user scope. Confirm the plugin appears as `ai-workflow`.

## 2. Confirm the skills are available

Ask the session to list the available skills, or use the skills UI where
available. Expect:

- `ai-feature-flow`
- `ai-brainstorm`
- `ai-tdd`
- `ai-debug`
- `ai-subagent-dev`
- `ai-test-flow`
- `ai-verify`
- `ai-risk-review`

## 3. Smoke-test the scripts

```bash
git clone https://github.com/wangbo0552/AI-programming-automation.git
cd your-project
bash ../AI-programming-automation/scripts/init_workspace.sh . \
    --with-skeletons --profile auto
python .claude/ai/doctor.py
# edit .claude/ai/workflow.env for your target names
bash .claude/ai/verify.sh full
```

Expected: `RESULT: PASS` once commands are configured, or `RESULT: SKIP`
(exit 3) while the workspace is still empty. It must not report
`missing config`. The run writes `summary-*.md` and `summary-*.json` under
`.claude/ai/logs/`. `init_workspace.sh --profile cmake-qt|qmake-qt|msbuild-qt`
must generate a plausible `workflow.env` and `preflight.json`; `--check` must
report script drift after a local edit.

Smoke-test the helpers (copy `templates/e2e/preflight.example.json` into
`.claude/ai/preflight.json` and edit its paths first):

```bash
python .claude/ai/preflight.py --config .claude/ai/preflight.json
python .claude/ai/e2e_report.py --help
python .claude/ai/db_snapshot.py --help
python .claude/ai/package_verify.py --help
python .claude/ai/flow_check.py --help
python .claude/ai/flow_check.py --status
python .claude/ai/flow_check.py --tier 1
python .claude/ai/uia_to_cases.py --help
python .claude/ai/project_profile.py --help
```

`preflight.py` may report `FAIL` for placeholder paths; that is expected. It
must not crash or report `missing config` when pointed at a real file.
`flow_check.py --phase delivery` must report `FAIL` on unfilled skeletons;
that is expected until `baseline.md`, `plan.md` and `ledger.md` are complete.
`--status` must exit 0 and print the next action even when the gates are not
ready.

## 4. Trigger each skill

- `用 ai-feature-flow 规划这个跨模块改动`
- `用 ai-brainstorm 澄清这个新功能的需求边界`
- `按 ai-tdd 实现这个行为改动`
- `按 ai-debug 排查这个测试失败的根因`
- `用 ai-subagent-dev 按计划执行这些独立任务`
- `用 ai-test-flow 测一下这个导入导出功能`
- `按 ai-verify 验证一下`
- `用 ai-risk-review 终审这个分支`

Confirm each skill loads and follows its checklist.

## 5. Record the result

| Check | Date | Result | Notes |
|---|---|---|---|
| Marketplace install | | | |
| Eight skills listed | | | |
| `init_workspace.sh --profile` + `--check` | | | |
| `doctor.py` healthy workspace | | | |
| `verify.sh` smoke and `summary-*.json` | | | |
| `preflight.py` / `e2e_report.py` / `db_snapshot.py` / `package_verify.py` help | | | |
| `flow_check.py --help` and expected FAIL on empty skeletons | | | |
| `flow_check.py --status` exit 0 with next action | | | |
| `flow_check.py --phase delivery` PASS on a complete Tier 2 workspace | | | |
| `flow_check.py --tier 1` PASS on a complete `tier1.md` | | | |
| `uia_to_cases.py` converts a report | | | |
| Skill routing eval (`evals/README.md`) | | | |
| `ai-feature-flow` trigger | | | |
| `ai-brainstorm` trigger | | | |
| `ai-tdd` trigger | | | |
| `ai-debug` trigger | | | |
| `ai-subagent-dev` trigger | | | |
| `ai-test-flow` trigger | | | |
| `ai-verify` trigger | | | |
| `ai-risk-review` trigger | | | |
