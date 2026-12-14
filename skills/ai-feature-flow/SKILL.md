---
name: ai-feature-flow
description: 用分级、门禁和账本编排一次非平凡软件变更；Windows C++/Qt 桌面应用的新功能、功能移植、跨模块重构与高风险修复优先使用；不用于对已有功能做系统化测试（用 ai-test-flow）或仅需构建/测试证据（用 ai-verify）。Orchestrate non-trivial changes with tiering, baseline contracts, planning, batched implementation, independent review and delivery gates; use for new features, ports, cross-module or high-risk work on Windows C++/Qt desktop apps; not for testing an existing feature (use ai-test-flow) or evidence-only verification (use ai-verify).
---

# AI Feature Flow

## 何时使用与流程优先级

- 新功能、功能移植/克隆、数据迁移、跨模块重构、涉及删除/并发/持久化的事务型修复：**先用本技能判定 Tier，再按级执行**；Tier 2 才走完整流程，Tier 0/1 不套完整仪式。
- 单模块小改动可以是 Tier 1；不要因为“是新功能”就跳过判级。
- 若环境提供 `superpowers:brainstorming`，只在产品决策不明确时使用；它的会话启动钩子可能先触发，但不能替代本流程的基线与门禁。
- 用户明确说“用 ai-feature-flow / 按工作流做”时，跳过 brainstorm，直接判定 Tier 并进入对应阶段。

## 先分级

| 级别 | 判定 | 流程 |
|---|---|---|
| Tier 0 | 问答、查代码、单行修改 | 直接做 |
| Tier 1 | ≤4 任务、单模块、无删除/并发/持久化 | 内联实现 + 定向验证 |
| Tier 2 | 跨模块、>4 任务、涉及删除/恢复/锁/事务 | 下面的完整流程 |

拿不准按 Tier 2，但不要给 Tier 1 套完整仪式。

## 会话预算

默认：单会话估算成本 ≤ $60、≤300 轮、上下文 ≤150k。任一超限时：

1. 把当前任务、commit、未决事项、下一步写入账本；
2. 关闭会话；
3. 新会话按账本恢复。

阶段即会话边界：基线/计划、每个实现模块、终审、基线审计各用独立会话。跨天靠账本交接，不靠连续压缩。

## 流程

### Phase 0 基线（Tier 2 必须）

- 首次在新仓库使用时，先初始化工作台：`bash <plugin-root>/scripts/init_workspace.sh <repo>`。`<plugin-root>` 是本 skill 加载时给出的 base directory 的上两级。它会把 `verify.sh`、`behavior_diff.py`、`format_changed.py`、`session_metrics.py` 与 `workflow.env` 落到 `<repo>/.claude/ai/`，并只把 `.claude/ai/` 加入 `.git/info/exclude`；加 `--with-skeletons` 可同时生成 `baseline.md`、`plan.md`、`ledger.md` 骨架。
- fetch 最新主分支，确认起点。
- 在干净基线运行现有测试，记录命令、用例数、断言数与已知失败。
- 登记已知红与 flaky；基线失败不等于本次失败，但必须有清单。
- 若项目规则禁止自动构建，用一次提问换取“基线 + 交付”全流程构建授权，避免每阶段重复确认。
- 写出“本次不能改变”的行为契约：公共 API、目录布局、错误码、删除语义、消息语言。
- 写出模块边界白名单：允许修改的既有模块 + 新增文件清单。白名单外改动必须登记理由。
- 用真实数据或真实配置跑只读探针：命名、元数据、权限、长路径、空目录、共享目录。
- 建立测试环境预检：构建新鲜度、运行时/模型/算力、数据目录写权限、残留进程/端口、桌面会话与提权级别；项目工作区用 `.claude/ai/preflight.py`（插件源仓库为 `scripts/preflight.py`）。
- 为数据/迁移类改动登记工件不变量（清单、哈希、DB 快照、导出包结构），作为后续 E2E 断言。
- 同一配置存在多份时，先确认权威来源（哪个文件被运行时代码实际读取），不要按文件名猜。
- 若项目声明了代码智能工具但索引不存在，先提示初始化或改用子代理宽读，不要假装索引可用。
- 产出 `baseline.md`。

没有基线结果，不进入设计定稿。

### Phase 1 规格与计划

- 只在产品决策不明确时 brainstorm；能用代码或文档回答的不要开会。
- 需要用户拍板的决策一次问清。
- 计划必须包含：目标、范围/非目标、基线契约、模块边界、任务清单（每任务含测试与验证命令）、风险登记、手工验收清单。
- 涉及行为、数据或 UI 的改动，计划必须带测试矩阵与预期失败路径（可引用 `templates/e2e/test-plan.md`）。
- 冻结公共接口、错误码、状态机；冻结后改动登记偏差。
- 主计划只写约束与接口；逐行代码放任务 brief，避免执行者读长计划。
- 移植/克隆类任务使用 `templates/port-task-brief.md`：参考文件清单 → 复制 → 逐文件 diff → 适配点 → 编译。

### Phase 2 实现

- 默认内联；任务独立且多时才派子代理。
- 每任务先写失败测试，再实现；定向测试通过才进入下一任务。
- 每 3~4 个任务批量评审；删除、恢复、锁、事务任务单独评审。
- 每轮批量评审固定四项检查：diff 面是否在白名单内、死代码、重复造轮、测试证据。
- 每批跑一次与主分支的行为差异审计。
- 账本记录：任务、commit、测试证据、裁决、偏差。
- 同一失败连续 3 次，停止重试；若环境提供 `systematic-debugging` 则转入，否则按“复现 → 最小化 → 假设 → 验证”自查。

### Phase 3 整分支终审

- 独立上下文 + 与实现不同的模型；禁止同上下文、同模型自评。
- 输入裁剪：整分支 diff（`git diff --unified=3 <base>...HEAD`）+ 新增文件清单 + `baseline.md` + `plan.md` + 参考实现路径。不要把整个仓库或参考项目全量喂给评审者。
- 分两步评审：
  1. 机械 fidelity diff（仅移植/克隆类）：逐文件对照参考实现，只报漏逻辑、错信号、错状态机。
  2. 风险评审：按 `ai-risk-review` 清单，只关注并发、生命周期、数据安全、回滚与路径。
- 明确 out of scope：第三方库内部实现、参考实现既有设计限制。后者只登记到账本，不计为本次缺陷。
- 可观测预算：覆盖文件不超过“变更文件 + 直接调用方”且 ≤ 20 个；发现输出 ≤ 15 条；每阶段列出已覆盖/未覆盖项。超出即交回已有发现，不要继续扩读。
- 严重度门禁：Critical/Important 逐条，每条必须有 `file:line`、失败场景、修复建议；Minor 不必逐条，末尾汇总即可。
- 先验证发现再修；接受的风险写入账本并注明接受人。
- 评审 brief 可直接使用 `templates/review-brief.md`。

### Phase 4 基线审计

- 对主分支做行为差异审计，列出公共 API、共享文件、大改动。
- 对共享文件查调用方，判断行为变化是必需还是顺手改坏。
- 非必需变化默认回退；必需变化写入行为变化矩阵并请用户确认。

### Phase 5 验证与交付

- 跑全量验证并保留输出：构建、测试、相关回归。
- 改动触及界面渲染时补 UI 冒烟；行为、数据迁移、分析流水线或权限测试走 `ai-test-flow`（预检 → 沙箱 → 矩阵 → 执行 → 证据 → 清理 → 报告）。Windows 原生客户端从 `templates/ui-smoke/` 起步；测试脚本保存到 `.claude/ai/tests/`，不要只在会话里跑一次。
- E2E 证据用 `scripts/e2e_report.py` 汇总；`fail(product)` 阻断交付，`blocked(environment)` 需指定负责人和下一步。
- 只格式化改动行，确认没有范围外文件被修改。
- 回填手工验收清单；未执行项写明原因与风险接受人。
- 交付前运行 `.claude/ai/flow_check.py --phase delivery`，校验 `baseline.md`/`plan.md`/`ledger.md` 的计划完成度、评审来源与手工验收；`RESULT: FAIL` 时不得交付。
- 提交建议按模块分组，提交前给用户预审。

### Phase 6 复盘

- 运行 `session_metrics.py`（含 `<session>/subagents/agent-*.jsonl` 子代理转录），用 `templates/ledger.md` 记录四项指标：
  - 每任务构建次数 = 构建次数 / 任务数；
  - 评审发现密度 = 发现数 / 改动千行；
  - 完成后修复成本占比 = 评审 + 修复耗时 / 总耗时；
  - 手工验收关闭率 = 已执行项 / 清单项。
- 成本字段缺失时（如非 Anthropic 模型无 `cost-state`），用 token 与工具调用数代替，不要用 $0 下结论。
- 只把跨会话仍然成立的结论写进项目规则或 memory。

## 硬规则

- 开闭原则：新功能通过新增文件或新接口接入，不改既有模块内部。
- YAGNI：不写投机抽象、死代码、未使用接口。
- 复用优先：先查既有 API 能否承接。
- 颗粒度对齐：新代码与所在模块的函数/类颗粒度、抽象层级、命名风格一致。
- 不顺手改既有行为；必要变化登记偏差。
- 工件走文件：计划、brief、账本、评审报告、验证证据都落盘。
- Tier 2 交付前 `flow_check.py --phase delivery` 必须 PASS；门禁不通过时不得声称可交付。
- 检索优先代码智能工具；宽范围阅读派子代理，主会话只收结论；grep 只用于字面文本。

## 参考

- `scripts/init_workspace.sh`
- `scripts/flow_check.py`
- `skills/ai-test-flow/SKILL.md`
- `skills/ai-verify/SKILL.md`
- `skills/ai-risk-review/SKILL.md`
- `scripts/preflight.py`
- `scripts/e2e_report.py`
- `scripts/db_snapshot.py`
- `scripts/package_verify.py`
- `templates/workflow.env.example`
- `templates/CLAUDE.snippet.md`
- `templates/review-brief.md`
- `templates/port-task-brief.md`
- `templates/ledger.md`
- `templates/ui-smoke/`
- `templates/e2e/`
- `templates/data-migration/`
- `docs/TESTING.md`
- `docs/METHODOLOGY.md`
