---
name: ai-verify
description: 在声称完成、修复或全绿之前，运行构建与测试并给出证据；不用于设计或执行 E2E 测试套件（用 ai-test-flow），也不替代整分支风险评审（用 ai-risk-review）。Evidence-based verification: no command output, no claim of pass; use before completion, commits or merges; not for designing or executing E2E suites (use ai-test-flow) or full-branch risk review (use ai-risk-review).
---

# AI Verify

## 规则

没有运行输出，不得说“通过”“已修复”“全绿”。证据先于结论。

## 命令入口

插件提供 `scripts/verify.sh`。复制到项目的 `.claude/ai/verify.sh`，并用 `.claude/ai/workflow.env` 配置命令：

```bash
bash .claude/ai/verify.sh full
bash .claude/ai/verify.sh quick
bash .claude/ai/verify.sh run
bash .claude/ai/verify.sh lib
bash .claude/ai/verify.sh gui
```

如果项目已有等价入口，直接使用项目命令，不要为了插件改构建体系。

退出码：`0`=PASS，`1`=FAIL，`2`=配置/用法错误，`3`=SKIP（没有任何已配置步骤被执行）。空配置不会报告 PASS；确需空跑时显式加 `--allow-empty`。每次运行都会在 `.claude/ai/logs/summary-*.md` 留下命令、退出码与结果的汇总证据。

## 交付门禁（Tier 2）

Tier 2 除构建/测试外，交付前运行：

```bash
python .claude/ai/flow_check.py --phase delivery
python .claude/ai/flow_check.py --phase delivery --check-git --check-review
```

它校验 `baseline.md`/`plan.md`/`ledger.md` 的基线字段、计划完成度、评审来源（实现者与评审者模型必须不同）与手工验收；`--check-git` 校验账本 commit，`--check-review` 读取 reviewer transcript 校验模型确实不同。`RESULT: FAIL` 时不得声称可交付。

Tier 1 交付前运行 `python .claude/ai/flow_check.py --tier 1`，只校验 `tier1.md` 的定向验证证据；带 `data`/`concurrency`/`contract`/`security` 风险标记时加 `--strict`，确保 `## Review` 已填写。

## 证据报告

```text
验证结果
- 命令: <command>
- 构建: exit=<0|1>
- 测试: exit=<0|1>
- 用例: <cases> / 断言: <assertions>
- 结论: PASS|FAIL
```

只写实际输出中的数字。失败时给出首个真实错误和日志路径。

## 已知红与新增失败

- 已知红必须在覆盖地图或 flaky 清单中登记。
- 未登记失败阻断交付。
- 合并主分支后只处理新增失败。

## 可选：个人测试体系

把测试工程与运行器放在不进主仓库的独立目录（例如 `.claude/personal/test/`），提供：

- `quick`：每任务定向回归
- `personal`：交付前全量
- `report`：JUnit 留档
- `regression`：与基线报告对比，只列新增失败
- `sync-check`：个人副本与主仓库的漂移检查

新增测试优先落个人测试目录，不改仓库既有测试；禁止为测试在生产代码加钩子。

## UI 冒烟与 E2E

改动触及界面渲染（布局、控件、文案）时必须补 UI 冒烟；未跑要写明原因与风险接受人。

E2E 的职责边界：`ai-test-flow` 负责设计、执行测试并产出 `report.json` + `evidence/`；本技能只消费该报告，负责最终证据门禁，不重新设计或重跑 E2E 套件。行为、数据迁移、分析流水线或权限测试使用 `ai-test-flow`；报告生成用 `.claude/ai/e2e_report.py`（插件源仓库为 `scripts/e2e_report.py`）。

- 退出码：`0`=PASS，`1`=FAIL，`2`=usage，`3`=BLOCKED（环境阻塞，无产品失败）或 SKIP（空用例 / 全部用例 skip；`--allow-empty`、`--allow-all-skip` 显式放行）。
- 每个用例必须分类：`pass/fail`、`skip(expected)`、`blocked(environment)`；未填时按 status 推导。
- 全 skip 不是通过；只有至少一个 `pass` 的报告才可能是 PASS。
- 崩溃按产品失败处理（除非专门测试崩溃恢复），附事件日志与转储。
- UI 驱动失败时保留失败截图与 `-Report` JSON；预期弹窗用 `expect_dialog`，不要用固定 sleep。
- 报告必须能追溯到 `evidence/` 下的截图、DB 快照、包哈希或事件日志。

## 失败处理

1. 读日志，定位第一个真实错误，不看后续级联错误。
2. 同一失败连续 3 次，停止重试；若环境提供 `systematic-debugging` 则转入，否则按“复现 → 最小化 → 假设 → 验证”自查。
3. 修复后重跑同一命令，不用“应该能过”代替输出。
4. 既有基线问题标注“非本次引入”，给出基线证据。

## 完成前检查

- [ ] 全量或计划指定的最小验证已运行
- [ ] 定向回归已运行
- [ ] 输出含实际用例数/断言数
- [ ] 已知红与新增失败已区分
- [ ] 改动触及界面时 UI 冒烟已运行
- [ ] 行为/E2E 测试已运行，或书面豁免并指定风险接受人
- [ ] E2E 报告区分 `fail(product)` 与 `blocked(environment)`，且不是全 skip
- [ ] Tier 2 交付前 `flow_check.py --phase delivery` 已通过
- [ ] 只格式化改动行
- [ ] 手工验收已回填或有风险接受
