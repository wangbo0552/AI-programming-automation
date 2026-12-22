---
name: ai-feature-flow
description: 用分级、门禁和账本编排一次非平凡软件变更：新功能、功能移植、跨模块重构与高风险修复优先使用；不用于对已有功能做系统化测试（用 ai-test-flow）或仅需构建/测试证据（用 ai-verify）。Tiered, gated workflow for non-trivial changes (new features, ports, cross-module refactors, high-risk fixes) with baseline contracts, planning, batched implementation, independent review and delivery gates; not for testing an existing feature (ai-test-flow) or evidence-only verification (ai-verify).
---

# AI Feature Flow

## 何时使用与流程优先级

- 新功能、功能移植/克隆、数据迁移、跨模块重构、涉及删除/并发/持久化的事务型修复：**先用本技能判定 Tier，再按级执行**；Tier 2 才走完整流程，Tier 0/1 不套完整仪式。
- 单会话、可逆的小改动可以是 Tier 1，跨模块的纯新增接线也可以；不要因为“是新功能”就跳过判级。
- 产品决策不明确时调用 `ai-brainstorm` 澄清并采用其决策记录；能用代码或文档回答的不要问，brainstorm 不能替代本流程的基线与门禁。
- 用户明确说“用 ai-feature-flow / 按工作流做”时，跳过 brainstorm，直接判定 Tier 并进入对应阶段。
- 用户说“先给方案 / 评估 / 是否可行”且后续可能改代码时，也必须先判定 Tier 并把 Tier 决策写入 `tier1.md` 或 `plan.md`；方案阶段只读调研，未完成判级前不得编辑源码。

## 先分级

分级分两层：**功能级 Tier** 决定工件和会话结构，**任务级风险标记** 决定评审深度。不要用任务级风险反推整个功能的 Tier。

| 级别 | 判定 | 流程 |
|---|---|---|
| Tier 0 | 问答、查代码、不改变行为的单行修改 | 直接做 |
| Tier 1 | 同时满足：① 单会话可完成并自证（通常 ≤4 个 commit-sized 任务，diff 可一次审完，通常 ≤400 行有效改动）；② revert 可恢复，且不会不可逆地改变已落盘数据/格式、公共接口/错误码、并发语义；③ 不需要整分支独立终审 | 内联实现 + 定向验证（`tier1.md`） |
| Tier 1（风险标记） | 满足 Tier 1 的规模且可 revert，但触及 `data`/`concurrency`/`contract`/`security` 风险面 | `tier1.md` + 该变更单独评审 + 失败路径测试；仍然不建 `baseline.md`/`plan.md`/`ledger.md` |
| Tier 2 | 任一：① 不可逆（用户数据、持久化格式、配置 schema、公共契约、并发语义）；② 单会话做不完或 diff 一次审不完；③ 需要整分支独立终审 | 下面的完整流程 |

判定顺序：

1. **可逆性**：改坏了能不能只靠 revert 恢复？会不会不可逆地改变用户数据、持久化格式、配置 schema、公共接口/错误码或并发语义？不可逆 → Tier 2；可 revert 但触及风险面 → Tier 1（风险标记）。
2. **会话规模**：一个会话能否做完并自证？不能 → Tier 2。
3. 其余 → Tier 1。

边界说明：

- 跨模块的纯新增文件/接口/信号接线、删除死代码、构建登记、局部加锁（不改锁顺序）→ Tier 1；只有修改既有接口或共享行为才按跨模块风险处理。
- `>4 个任务` 是“可能跨会话”的预警，不是硬阈值；硬阈值是“一个会话做不完”。`commit-sized 任务` 指一个可独立验证的行为变化，通常 ≤150 行有效改动。
- “删除/恢复/锁/事务”按语义判断：删除/覆盖用户数据、崩溃恢复/回滚、锁的持有范围或顺序、事务边界 → 风险标记；删除死代码或临时文件不算。
- Tier 1（风险标记）不是第四级，仍是 Tier 1，只是多一次聚焦评审。
- 数据迁移或路径安全类改动交付前必须跑一次最小真实数据探针：覆盖就地修改过的包/文件（manifest 元数据与磁盘实际不一致）、缺目录与缺单文件、嵌套 junction/symlink、manifest/摘要改动；发现问题走 `ai-debug` / `ai-test-flow` 回环。

## 任务级风险标记

Tier 1 的风险评审和 Tier 2 的 Phase 2 使用同一套标记：

| 标记 | 触发 |
|---|---|
| `data` | 删除/覆盖/恢复/迁移/事务/持久化 |
| `concurrency` | 锁的持有范围/顺序、跨线程、原子变量 |
| `contract` | 公共 API/错误码/序列化/配置 schema/旧数据兼容 |
| `security` | 路径、权限、外部引用 |

- 有标记 → 该任务单独评审 + 失败路径测试；无标记 → 每 3~4 任务批量评审。
- Tier 1 的标记和评审结果写入 `tier1.md` 的 `## Risk flags` / `## Review`；Tier 2 写入 `plan.md` 任务行或 `ledger.md`。
- 拿不准是否不可逆时按 Tier 2；但不要给 Tier 1 套完整仪式。Tier 1 用 `templates/tier1.md` 记录变更、定向验证、风险与 commit，不需要 `baseline.md`/`plan.md`/`ledger.md`；Tier 2 才使用三个工件。可用 `python .claude/ai/flow_check.py --tier 1 --init` 生成 `tier1.md` 骨架。
- 5 秒自检：改到配置 schema、持久化/用户数据、删除/恢复、并发/锁、公共接口或错误码 → 不是纯 Tier 1，按风险标记或 Tier 2 处理。

## 会话预算

默认：单会话估算成本 ≤ $60、≤300 轮、上下文 ≤150k。任一超限时：

1. 把当前任务、commit、未决事项、下一步写入账本；
2. 关闭会话；
3. 新会话按账本恢复。

阶段即会话边界：基线/计划、每个实现模块、终审、基线审计各用独立会话。跨天靠账本交接，不靠连续压缩。

## 恢复会话

新会话先运行 `python .claude/ai/flow_check.py --status`，再读 `ledger.md` 的未完成项与偏差；不要重新通读整个仓库。`--status` 会给出当前 Tier、计划进度、评审来源和下一步。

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

- 产品决策不明确时调用 `ai-brainstorm` 澄清并采用其决策记录；能用代码或文档回答的不要开会。
- 需要用户拍板的决策一次问清。
- 计划必须包含：目标、范围/非目标、基线契约、模块边界、任务清单（每任务含测试与验证命令）、风险登记、手工验收清单。
- 涉及行为、数据或 UI 的改动，计划必须带测试矩阵与预期失败路径（可引用 `templates/e2e/test-plan.md`）。
- 冻结公共接口、错误码、状态机；冻结后改动登记偏差。
- 主计划只写约束与接口；逐行代码放任务 brief，避免执行者读长计划。
- 移植/克隆类任务使用 `templates/port-task-brief.md`：参考文件清单 → 复制 → 逐文件 diff → 适配点 → 编译。

### Phase 2 实现

- 默认内联；任务独立且多时使用 `ai-subagent-dev`（任务 brief → 实现子代理 → 独立任务评审 → 限定范围修复循环，仅返回报告与记录）。
- 每任务按 `ai-tdd` 先写失败测试并确认失败原因，再最小实现；定向测试通过才进入下一任务。
- 每 3~4 个任务批量评审；带 `data`/`concurrency`/`contract`/`security` 标记的任务单独评审（见「任务级风险标记」）。
- 每轮批量评审固定四项检查：diff 面是否在白名单内、死代码、重复造轮、测试证据。
- 每批跑一次与主分支的行为差异审计（`behavior_diff.py`；`flow_check.py --phase delivery` 也会汇总其 public-api/header/large/base-changed 标记）。
- 账本记录：任务、commit、测试证据、裁决、偏差。
- 同一失败连续 3 次，停止重试并转入 `ai-debug`；根因未明确前不得继续叠补丁；连续 3 次修复无效时由 `ai-debug` 触发架构质疑并与用户讨论。

### Phase 3 整分支终审

- 调用 `ai-risk-review`：输入是整分支 diff + 新增文件清单 + `baseline.md` + `plan.md`；按该技能的评审范围、预算与严重度门禁执行。
- 移植/克隆先做机械 fidelity diff，再做风险评审；两类问题不要混在一起。
- 先验证发现再修；接受的风险写入账本并注明接受人。
- 评审后如再修改代码（含评审修复或真实数据发现），在 `tier1.md` 的 `## Review delta` 或账本记录变更与增量复核结论；带风险标记的改动需重跑聚焦评审。
- 评审 brief 使用 `templates/review-brief.md`，评审来源写入 `ledger.md`（含 reviewer transcript）。

### Phase 4 基线审计

- 对主分支做行为差异审计，列出公共 API、共享文件、大改动。
- 对共享文件查调用方，判断行为变化是必需还是顺手改坏。
- 非必需变化默认回退；必需变化写入行为变化矩阵并请用户确认。

### Phase 5 验证与交付

- 调用 `ai-verify`：全量构建/测试、UI 冒烟与证据门禁；没有输出不得声称通过。
- 行为、数据迁移、分析流水线或权限测试走 `ai-test-flow`；E2E 证据由它产出，用 `scripts/e2e_report.py` 汇总。
- 只格式化改动行，确认没有范围外文件被修改；回填手工验收。
- 交付前运行 `flow_check.py` 时会附加 `git diff --check`，空白/冲突标记错误阻断交付。
- 交付前运行 `.claude/ai/flow_check.py --phase delivery`；需要更强证据时加 `--check-git --check-review`（校验账本 commit，并校验 reviewer transcript 与账本评审者模型一致）；`RESULT: FAIL` 时不得交付。
- Tier 1 交付前运行 `.claude/ai/flow_check.py --tier 1`。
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
- Tier 2 交付前 `flow_check.py --phase delivery` 必须 PASS；Tier 1 用 `--tier 1`；门禁不通过时不得声称可交付。
- 带风险标记的 Tier 1 改动，`tier1.md` 的 `## Review` 未填写不得声称可交付；`flow_check.py --tier 1 --strict` 会将其视为失败。
- 检索优先代码智能工具；宽范围阅读派子代理，主会话只收结论；grep 只用于字面文本。

## 参考

- `scripts/init_workspace.sh`
- `scripts/flow_check.py`
- `scripts/doctor.py`
- `templates/tier1.md`
- `docs/CONTRACTS.md`
- `skills/ai-test-flow/SKILL.md`
- `skills/ai-brainstorm/SKILL.md`
- `skills/ai-tdd/SKILL.md`
- `skills/ai-debug/SKILL.md`
- `skills/ai-subagent-dev/SKILL.md`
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
