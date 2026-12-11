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
- `ai-verify`
- `ai-risk-review`

## 3. Smoke-test the scripts

```bash
git clone https://github.com/wangbo0552/AI-programming-automation.git
cd your-project
bash ../AI-programming-automation/scripts/init_workspace.sh .
# edit .claude/ai/workflow.env for your build system
bash .claude/ai/verify.sh full
```

Expected: `RESULT: PASS` once commands are configured, or `RESULT: SKIP`
(exit 3) while the workspace is still empty. It must not report
`missing config`. The run also writes a summary under `.claude/ai/logs/`.

## 4. Trigger each skill

- `用 ai-feature-flow 规划这个跨模块改动`
- `按 ai-verify 验证一下`
- `用 ai-risk-review 终审这个分支`

Confirm each skill loads and follows its checklist.

## 5. Record the result

| Check | Date | Result | Notes |
|---|---|---|---|
| Marketplace install | | | |
| Three skills listed | | | |
| `verify.sh` smoke | | | |
| `ai-feature-flow` trigger | | | |
| `ai-verify` trigger | | | |
| `ai-risk-review` trigger | | | |
