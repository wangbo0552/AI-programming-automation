---
name: ai-subagent-dev
description: 用独立上下文子代理执行已冻结计划，支持串行或可选 DAG 并行：生成任务 brief、独立评审、限定范围修复，并由独立上下文做整分支终审；DAG 模式要求明确写入范围和隔离 worktree；不用于制定计划（ai-feature-flow）、单任务或强耦合内联实现、整分支风险评审（ai-risk-review）或测试执行（ai-test-flow）。Execute frozen plans with serial or opt-in DAG-parallel subagents, independent reviews, scoped fixes and whole-branch final review; DAG mode requires declared write sets and isolated worktrees; not for planning, single/tightly-coupled tasks, whole-branch review or test execution.
---

# AI Subagent Dev

## 核心原则

- **每任务新实现子代理 + 独立任务评审**：子代理不继承主会话历史，只拿到构造好的输入文件。
- **输入输出走文件**：task brief、报告文件、review package diff 文件；大段 diff 和子代理报告不贴进主会话。
- **主会话只做协调**：写账本、生成评审包、派发子代理、裁决冲突；不亲自修评审发现。
- **没有评审不算完成**：每任务必须同时通过规格符合与代码质量两项结论；修复后必须限定范围复审。
- **账本是唯一恢复依据**：上下文压缩或重启后，以账本（`ledger.md`）和 `git log` 为准，不凭记忆重派已完成任务。
- **执行模式二选一**：本模式是逐任务评审（一任务一实现子代理 + 一独立评审子代理）；`ai-feature-flow` 的“每 3~4 个任务批量评审”只适用于内联执行模式，使用本技能时不再叠加批量评审。

## 何时使用与边界

适用：

- 已有冻结的 `plan.md` 与任务清单（任务可拆成自包含 brief）；
- 多数任务相互独立、不共享文件或状态，或冲突已在计划阶段裁决；
- 有多个需要各自实现、测试与评审的任务（通常 ≥2 个）。

不适用/交回：

- 还没有计划、计划自相矛盾或任务强耦合：先回到 `ai-feature-flow` Phase 1；
- 单任务或顺序强依赖的小改动：默认内联执行，不为此派子代理；
- 整分支终审：任务评审不能替代 `ai-risk-review` 的整分支独立终审；
- 测试套件设计与 E2E 执行：`ai-test-flow`；最终验证门禁：`ai-verify`；根因不明：`ai-debug`。

调用关系：

- `ai-feature-flow` Phase 2 选择本技能作为独立多任务的执行模式；
- 实现子代理每个任务遵循 `ai-tdd`；
- 同一失败连续 3 次或根因不明转 `ai-debug`；
- 全部任务完成后仍必须调用 `ai-risk-review` 做整分支终审。

## 环境约束与回退

- **单模型**：允许。评审仍必须是新会话/子代理，不能共享实现上下文；记录实际模型即可。
- **没有子代理工具**：退回 `ai-feature-flow` Phase 2 内联执行；不要伪造独立评审。可在账本注明“未使用子代理”，整分支终审仍由 `ai-risk-review` 在独立会话完成。
- **没有独立会话/模型且任务不可内联**：停止并询问用户；同一会话自评不计为独立评审。

## 准备

1. **确认隔离工作区**：在功能分支或 worktree 中工作；不要在 main/master 上直接实现（除非用户明确同意）。确认干净起点与 BASE。
2. **读计划一次**：目标、全局约束、冻结接口、行为契约、模块白名单、任务表与风险标记；需要时读 `baseline.md`。
3. **计划冲突扫描**（任务 1 之前）：
   - 任务之间共享的文件/接口：一方产出与另一方消费是否一致；
   - 任务与全局约束/冻结接口是否矛盾；
   - 每个任务自身描述是否自洽（测试要求与实现要求、创建文件与后续修改文件）。
   发现冲突先裁决并写入 `ledger.md`（`Ruling: 决定 — 理由 — 出错成本`）；无法裁决且每条路都是猜测时停下来问用户。
4. **准备任务 brief 与目录**：
   - 临时工作文件放 `.claude/ai/subagent/`（已随 `.claude/ai/` 被本地排除，不提交）：
     `task-<N>.md`、`task-<N>-report.md`、`task-<N>-review.diff`、`task-<N>-fix-<R>.diff`；
   - task brief 必须自包含：目标、范围/文件白名单、冻结接口、验收标准、测试与验证命令、失败路径要求、依赖、禁止事项。可从 `plan.md` 任务行和 `templates/port-task-brief.md` 提炼；
   - 在 `ledger.md` 的 `## Tasks` 中写入任务行（状态 `doing`），并记录派发前 `BASE=$(git rev-parse HEAD)`。

## 可选 DAG 并行模式

默认仍使用下方串行任务循环。只有在计划已冻结、任务边界清晰且写入路径可声明时，才可选择 DAG 并行模式：

1. 在 `.claude/ai/agent-plan.json` 声明任务 `id`、`depends_on`、`paths`；`paths` 是任务写入范围，不是参考文件清单。
2. 计划必须使用 schema 1，并声明 paths 写入范围；每个路径表示文件或目录写入根，支持末尾 /* / **，父子目录重叠视为冲突。运行 `python .claude/ai/agent_dag.py .claude/ai/agent-plan.json` 预览执行 wave。脚本只负责依赖校验、拓扑分 wave 和保守冲突串行化，不会启动模型 Agent。
3. 创建工作区时必须显式提供 --base。默认命令 `python .claude/ai/agent_dag.py .claude/ai/agent-plan.json --repo . --base HEAD --worktree-root .claude/ai/worktrees` 只创建首个 ready wave，避免下游任务从不含上游提交的旧 Base 创建。依赖任务必须等上游任务集成后，使用 `--task <id> --base <集成后的 commit>` 单独创建 Worktree。
4. 每个任务仍必须执行本技能的 brief、实现、独立评审、修复复审和账本记录；wave 结束后检查任务报告，再进入下一 wave。
5. 所有任务完成后仍执行整分支 `ai-risk-review` 和 `ai-verify` / `flow_check.py` 交付门禁。

安全边界：未声明 paths 的任务按未知写集处理并单独串行；共享接口、生成文件、构建配置或写入范围重叠的任务不得并行。创建前主工作区必须干净；已存在的匹配 Worktree 可复用，但不会覆盖其他路径或已有分支。脚本不会自动合并分支、删除 worktree、推送或创建 PR。若工具不支持真正并发子代理，按 wave 顺序逐个执行，不得声称已并行。

## 任务循环

默认串行模式一次只派一个实现子代理，避免同一工作区冲突；DAG 模式仅在上述隔离条件满足时允许同一 wave 的任务并行。

### 1. 派实现子代理

使用 `prompts/implementer.md` 作为提示词模板，并显式指定模型：

| 任务特征 | 模型档位 |
|---|---|
| 1~2 个文件、规格完整、机械改动 | 快速/低成本模型 |
| 多文件集成、需要判断 | 标准模型 |
| 架构/设计判断、大范围理解 | 最强模型 |

不指定模型会继承主会话模型（可能最贵且不符合任务需要）。评审子代理必须使用独立上下文/新会话；能指定与实现者不同的模型或更强档位时优先指定（单模型允许；环境提供 Pro 档位时，评审优先用更强档位），风险标记任务必须保留 reviewer transcript 路径。

派发时必须给子代理：

- task brief 文件路径（唯一需求来源）；
- 报告输出文件路径；
- 前序任务的报告或必要的接口文件路径；
- 与任务相关的全局约束（冻结接口、行为契约、禁止事项）；
- 工作目录与提交要求。

不要把主会话历史贴给子代理。实现子代理的职责：

- 有疑问先问清再开工；不猜测需求；
- 按 `ai-tdd` 先写失败测试再实现；只做任务范围内改动；
- 运行定点测试与任务要求的验证命令，提交任务 commit；
- 自审 diff（完整性、质量、YAGNI、测试是否真实），不派生子代理，也不自己找评审；
- 写完整报告文件：实现内容、TDD RED/GREEN 证据（命令与输出）、修改文件、自审发现、风险/顾虑；
- 返回短报告（≤15 行）：状态 + commit SHA + 测试摘要 + 顾虑 + 报告路径。

状态处理：

- **DONE**：生成 review package，派任务评审；
- **DONE_WITH_CONCERNS**：先读顾虑；影响正确性或范围的问题先处理后评审；观察类记录到账本并继续；
- **NEEDS_CONTEXT**：补充上下文后重派，不忽略；
- **BLOCKED**：判断原因（上下文不足/能力不足/任务过大/计划有误），补上下文、换更强模型、拆分任务或裁决计划修正后重派；不要用同一模型无变化地重复重试。

### 2. 生成评审包并派任务评审

使用派发前的 BASE 和当前 HEAD 生成单文件评审包（不要 `HEAD~1`，会截断多 commit 任务）：

```bash
{
    echo "# Commits"; git log --oneline "$BASE"..HEAD
    echo; echo "# Stat"; git diff --stat "$BASE"..HEAD
    echo; echo "# Diff"; git diff -U10 "$BASE"..HEAD
} > .claude/ai/subagent/task-<N>-review.diff
```

使用 `prompts/task-reviewer.md` 派独立评审子代理，提供：

- task brief 路径、实现报告路径、review package 路径、BASE/HEAD、全局约束；
- 评审者只读，不修改工作区/索引/HEAD/分支；
- 不重跑整套测试（实现者报告即测试证据；只有具体怀疑时跑聚焦单点测试）；
- 不派生子代理。

评审必须给出两项结论：

1. **规格符合**：Missing / Extra / Misunderstood，带 `file:line`；无法从 diff 判断的标 `⚠️` 由主会话核对（主会话核对为真缺口则进入修复循环）；
2. **代码质量**：Critical / Important / Minor，每条带 `file:line`、失败场景与修复建议；以及 `Task quality: Approved | Needs fixes`。

检查实现者报告中的测试证据是否完整；警告/噪音也是发现。不要把实现者自述当作证据，以 diff 与输出为准。

### 3. 修复循环（最多 3 轮）

触发条件：规格 `❌`、任一 Critical/Important、或主会话确认的 `⚠️` 缺口。

- **Minor 不进循环**：记录到账本，留给终审统一分诊。
- **与计划冲突的发现**：主会话对照计划裁决，记录 `Ruling`，不得静默丢弃，也不得未经裁决做违背计划的修复。
- **第 1~2 轮**：把未解决发现原文交给原实现子代理（无法续聊则重派新实现者并带上 brief、报告文件与发现）；实现者修复、重跑覆盖测试、追加修复报告并提交 commit。
- **第 3 轮**：换更强模型/新实现者，携带 brief、原报告、未解决发现与之前尝试摘要。
- **每轮后必须限定范围复审**：只包含上次评审看到的 HEAD 到当前 HEAD 的 fix diff，使用 `prompts/re-review.md`；逐条给出 ADDRESSED / NOT ADDRESSED，只检查 fix diff 引入的新破坏；范围外观察记录到账本供终审，不延长循环。
- **每轮记录账本**：任务、commit、轮次、已解决/未解决项。

3 轮后仍有 Critical/Important 时，主会话逐条裁决并写入账本：

- 评审有误或可争议：记录保留理由，交终审复核；
- 真实但不阻塞下游：记录延后项，交终审分诊；
- 真实且阻塞下游：记录最小修正决策并带入后续任务；若每条前进路径都是猜测，停止并询问用户。

禁止静默丢弃任何发现；未裁决的阻塞项不得进入下一任务。

### 4. 完成任务

评审通过（或 3 轮后已裁决）后：

- 更新 `ledger.md` 的 `## Tasks`：commit SHA、测试/评审证据、状态 `done`；
- 记录任务评审者模型与结果（在任务证据或账本备注；风险标记任务记录评审者 transcript 路径）；
- 再进入下一个任务。

主会话不得亲自修评审发现（避免绕过评审并污染协调上下文）；修复一律回到实现子代理并由复审验证。

## 最终整分支评审

所有任务完成后：

1. 生成整分支评审包（`git merge-base main HEAD` 到 HEAD 的 log/stat/diff）；
2. 调用 `ai-risk-review`，使用独立上下文/新会话（不同模型可选）；按 `ai-feature-flow` Phase 3 与 `templates/review-brief.md` 的预算执行；
3. 输入：整分支 diff、新增文件清单、`baseline.md`、`plan.md`、延后的 Minor 与所有 `Ruling` 记录；
4. 将评审者模型/会话/transcript 路径写入 `ledger.md` 的 `## Review provenance`，发现写入 `## Review findings`；`flow_check.py --phase delivery --check-review` 会校验 transcript 存在且与账本评审者模型一致；
5. 终审发现：派**一个**实现子代理统一修复（不要每个发现各派一个），随后做一次限定范围复审；残留发现按裁决规则处理并记录；仍有阻塞项交用户决定；
6. 逐任务评审不能替代本次终审，也不能替代 `ai-verify` 与 `flow_check.py --phase delivery` 交付门禁。

## 停止条件

只有以下情况停下来问用户，其余冲突用记录裁决的方式继续推进：

- 不可逆或破坏性操作；
- 安全敏感操作；
- 工作区外副作用（合并、推送共享分支、发布）；
- 计划存在结构性错误，每条前进路径都是猜测。

## 常见合理化与事实

| 借口 | 事实 |
|---|---|
| "规格差不多符合就行" | 评审发现规格缺口就是未完成；修复、裁决或停止 |
| "这个修复很小，跳过复审" | 未复审的修复是回归入口；每轮修复都要限定范围复审 |
| "我自己改更快" | 协调者直接改会污染上下文并绕过评审；恢复实现者或重派 |
| "再来一轮肯定收敛" | 3 轮不收敛说明假设或结构有问题；裁决并上报 |
| "评审说错了，直接丢掉" | 裁决只能在达到轮次上限后做，并且必须写入账本 |
| "让实现者自己起个评审更保险" | 同 diff 重复评审浪费成本且不满足独立性；评审由主会话派发 |
| "账本记录太麻烦" | 账本是压缩/重启后唯一恢复依据，靠记忆会重派已完成任务 |
| "评审者顺便重跑全套测试" | 实现者报告是测试证据；评审只在有具体怀疑时跑聚焦测试 |

## 参考

- `prompts/implementer.md`
- `prompts/task-reviewer.md`
- `prompts/re-review.md`
- `templates/plan.md`
- `templates/ledger.md`
- `templates/review-brief.md`
- `templates/port-task-brief.md`
- `skills/ai-risk-review/SKILL.md`
- `skills/ai-tdd/SKILL.md`
- `skills/ai-debug/SKILL.md`
- `skills/ai-feature-flow/SKILL.md`
- `docs/CONTRACTS.md`
