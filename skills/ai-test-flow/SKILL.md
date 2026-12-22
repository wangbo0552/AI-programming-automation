---
name: ai-test-flow
description: 对已有功能、数据迁移、Windows C++/Qt 桌面 GUI、分析流水线或权限行为做系统化测试：定级、环境预检、沙箱、测试矩阵、执行、断言、证据、清理与回归；不用于实现或修改功能（用 ai-feature-flow），也不替代交付前的证据门禁（用 ai-verify）。Systematic testing workflow for existing features, migrations, desktop GUI and data pipelines: tiering, preflight, sandbox, test matrix, execution, assertions, evidence and cleanup; not for implementing features (ai-feature-flow) or replacing the delivery evidence gate (ai-verify).
---

# AI Test Flow

## 何时使用

- 用户要求“测一下/验收/回归/冒烟/黑盒测试/迁移验证/导入导出验证”。
- 功能已经存在，或改动完成但需要真实数据/真实环境验证。
- 涉及数据迁移、删除、引用、导入发布、桌面 GUI、AI/分析流水线、权限与角色。
- 与 `ai-feature-flow` 的分工：实现用 `ai-feature-flow`，验证行为用本技能；实现流程的 Phase 5 引用本技能。

小改动不必套完整流程；按下面分级决定仪式。

## 先分级

| 级别 | 判定 | 流程 |
|---|---|---|
| L0 | 冒烟：启动、登录、主页面、关键控件 | 预检 + 单页 smoke + 截图 |
| L1 | 定向：单模块、单 fixture、happy path + 1 个失败路径 | 预检 + 沙箱 + 用例执行 + 报告 |
| L2 | 完整 E2E：多模块、真实数据、往返、失败/恢复、破坏性操作 | 全流程 + 独立评审 + 回归基线 |

拿不准按 L2；L0/L1 不要写完整测试报告，但必须留证据。

测试层级用 `L0/L1/L2`，不要与 `ai-feature-flow` 的 `Tier 0/1/2` 混用：后者衡量改动风险，前者衡量测试深度。

## 流程与门禁

```text
Phase 0 测试计划
  → 门禁：范围、测试矩阵、期望结果、风险与清理方案齐备
Phase 1 环境预检
  → 门禁：preflight 全 PASS（或 BLOCKED 项有书面接受人）
Phase 2 沙箱与夹具
  → 门禁：备份/副本就绪；破坏性步骤已批准；恢复命令明确
Phase 3 执行
  → 门禁：每步有预期结果；预期失败显式声明；崩溃即产品失败
Phase 4 断言与证据
  → 门禁：数据断言 + UI 断言 + 工件校验 + 证据索引
Phase 5 清理
  → 门禁：测试数据、进程、端口、临时目录清理完成
Phase 6 报告与回归
  → 门禁：报告含 PASS/FAIL/SKIP/BLOCKED；与基线对比只列新增失败
```

## Phase 0 测试计划

测试矩阵至少覆盖：

| 类型 | 例子 | 期望 |
|---|---|---|
| happy path | 新数据导入、正常导出 | 成功，计数/哈希符合 |
| 边界 | 空目录、长路径、重复文件 | 明确成功或拒绝 |
| 失败路径 | 重复记录、引用冲突、包损坏、取消 | 预期错误/拦截，不崩溃 |
| 往返 | 导出 → 重新导入 → 对比 | 数据与清单一致 |
| 恢复 | 崩溃/中断后重启 | 无孤儿、可重试、幂等 |
| 环境阻塞 | 模型缺失、GPU 不兼容、权限不足 | BLOCKED(env)，不计产品失败 |

每个用例写清：`id`、层级、输入/动作、预期、失败分类、证据要求。模板见 `templates/e2e/test-plan.md` 与 `templates/e2e/cases.example.json`。

测试数据画像与规模差距：在计划中记录夹具的包数、记录数、文件数、总字节数，并与问题描述或验收声明宣称的规模对比。夹具规模明显不足时在计划与报告中显式登记差距，不把样本耗时直接外推为全量结论。

## Phase 1 环境预检

先用 `doctor.py` 确认工作区与插件版本一致；`.claude/ai/VERSION` 缺失或落后时，先运行
`bash <plugin>/scripts/init_workspace.sh <repo> --check`，按提示用 `--force` 初始化。
**前置脚本不存在时先修工作区，不得回退到手写 UIA 驱动、坐标点击或临时提权探针。**

用 `preflight.py` 配置化检查，示例见 `templates/e2e/preflight.example.json`。
插件源仓库中的脚本位于 `scripts/`；初始化到项目后位于 `.claude/ai/`，下面按项目工作区书写。

```bash
python .claude/ai/doctor.py
python .claude/ai/preflight.py --config .claude/ai/preflight.json --json-out .claude/ai/test-runs/<run>/preflight.json
```

至少覆盖：

- 构建新鲜度：可执行文件不旧于源码；
- 运行时：Qt/依赖库/模型/运行时路径；
- 权限：数据库可写、目标目录可写、是否需要提权；
- 数据：数据库/包/备份存在，磁盘空间足够；
- 进程与端口：无残留实例，端口可用；
- 会话：桌面已解锁（GUI 测试）；
- 提权：GUI 测试用 `elevation_match` 比较驱动与目标进程的完整性级别；驱动低于目标时
  `BLOCKED(env)`，提示用 `uia_smoke.ps1 -Elevate` 一次性提权（只弹一次 UAC）。
- 权限与自动模式：被测数据/配置目录对当前会话可读可写；Claude 自动模式或沙箱会拦截的仓库外目录，提前加入项目 `.claude/settings.local.json` 的 `permissions.allow` 或一次性请求用户授权，避免执行到 Phase 2 才 `BLOCKED(environment)`。

预检失败先修环境，不要靠重试掩盖。预检结果写入 run 目录，作为报告证据。

GUI 测试补充规则：

- 登录凭据必须由用户在计划阶段确认或来自批准的本地测试配置；禁止从应用数据库读取、提取或尝试猜测客户端账号密码，凭据不得写入计划、报告或日志。
- 项目专属 UIA/CLI/DB 适配器固定放在项目自己的测试目录并复用同一入口、等待策略与清理命令；公开插件不保存项目选择器。

## Phase 2 沙箱与夹具

- 默认沙箱：复制数据库/存储/配置到测试根，测试只操作副本。
- 就地测试必须登记：备份路径、恢复步骤、风险接受人、清理命令。
- 破坏性步骤（删除、改引用、覆盖导入、发布）单独批准，并在账本记录。
- 夹具用真实数据的脱敏副本，优先真实路径与真实配置。
- 数据库/服务类备份优先使用一致性快照；恢复时先确认被测进程已退出，再恢复并校验哈希，恢复失败不得视为清理成功。
- 测试结束必须清理测试创建的子树；清理要幂等。

## Phase 3 执行

- GUI：从 `templates/ui-smoke/` 起步；驱动支持 `wait_for`、`assert_text`、`expect_dialog`、`dismiss_dialog`、`process_alive`、`crash_check`、`click_at`、`refresh`。
- 目标应用提权时用 `uia_smoke.ps1 -Elevate`；驱动启动会自检 `ELEVATION_MISMATCH`，不兼容直接 `BLOCKED(env)`（退出 3），不要用“重试点击”掩盖。
- UI 冒烟用 `-Report` 写出 step JSON，再用 `uia_to_cases.py` 转成 `cases.json`，最后交给 `e2e_report.py`。
- 非 GUI：CLI/HTTP/SDK/DB 适配器，统一输出 step/assert 结果。
- 每步设置超时；预期弹窗必须声明，不得用固定 sleep 猜。
- 应用主窗口/进程消失立即判定崩溃，抓事件日志与转储。
- 同一失败连续 3 次停止并转入 `ai-debug`；环境阻塞（如 `ELEVATION_MISMATCH`）先按 `blocked(environment)` 分类，不当作产品 bug 调试。
- 缺陷回环：用例出现 `FAIL(product)` 时停止该路径，转入 `ai-debug`/修复后复跑同一用例；保留首轮失败与复跑通过两份证据，并在报告 `notes` 记录根因与修复。
- 时间证据分开记录：库/SDK 操作耗时记 `operation_ms`，从 UI 动作到状态可见的耗时记 `ui_visible_ms`（含自动化 invoke/轮询开销），不要把自动化延迟当成产品耗时。

### 适配器接口

```text
launch/reset → navigate → act → read_state → assert → evidence → cleanup
```

只让用例依赖接口，不依赖具体模块；GUI、CLI、HTTP、DB 各实现一套适配器。

## Phase 4 断言与证据

断言分层：

1. 工件/清单：大小、SHA-256、版本、必填字段；
2. 数据：SQLite 快照/diff（`scripts/db_snapshot.py`）；
3. 行为：UI 状态、错误文案、计数、状态机；
4. 环境：事件日志、崩溃转储、进程存活。

证据金字塔：清单/哈希 → DB → UI → 事件日志。先做便宜的断言，再上 GUI。

证据统一放 run 目录：

```text
.claude/ai/test-runs/<timestamp>/
├── plan.md
├── preflight.json
├── cases.json
├── evidence/
├── report.md
└── report.json
```

## Phase 5 清理

- 删除测试记录/包/临时数据库；恢复就地测试的备份。
- 关闭测试应用，确认无残留进程/端口/模态框。
- 清理失败要记录并给出可重试命令，不得静默忽略。

## Phase 6 报告与回归

用 `e2e_report.py` 合并结果：

```bash
python .claude/ai/uia_to_cases.py --report evidence/uia-report.json --out cases.json --evidence evidence/01-main.png
python .claude/ai/e2e_report.py --results cases.json --out-dir .claude/ai/test-runs/<run> --evidence-dir evidence
# 也可以直接消费一行一个用例的 JSONL；用 --exclude 排除备份/私有证据
python .claude/ai/e2e_report.py --results-jsonl evidence/results.jsonl --out-dir .claude/ai/test-runs/<run> --evidence-dir evidence --exclude "gui-backup/*"
```

`uia_to_cases.py` 把 UI 冒烟步骤映射为 `pass/skip/fail/blocked`；报告整体 FAIL 但没有失败步骤、或 BLOCKED 但没有阻塞步骤时，会补一条合成用例，避免把失败/阻塞运行转成通过。

退出码：`0 PASS`、`1 FAIL`、`2 usage`、`3 BLOCKED(env)` 或 `SKIP`。空用例默认 `SKIP`（退出 3），全部用例 skip 也默认 `SKIP`；确需空跑时加 `--allow-empty`，确需接受全 skip 时加 `--allow-all-skip`。报告必须区分：

- `FAIL(product)`：产品缺陷；
- `BLOCKED(environment)`：环境/权限/模型/算力问题；
- `SKIP(expected)`：预期拦截或已知限制。

未显式填写 `classification` 时按 status 推导：`blocked → environment`、`skip → expected`、`pass/fail → product`。不要把所有跳过都当成通过。

与基线报告对比，只列新增失败；已知红与 flaky 单独登记。测试度量（预检阻塞率、预期失败覆盖率、清理成功率、UAC/提权次数）写入账本。

## 与其他技能的关系

- `ai-feature-flow`：实现流程；Phase 0 增加预检与工件不变量，Phase 5 引用本技能。
- `ai-verify`：证据门禁；本技能产出 E2E 证据，`ai-verify` 负责“没有输出不得声称通过”。
- `ai-risk-review`：终审清单；新增“测试执行安全”检查项。
- `ai-debug`：失败根因诊断；本技能保留测试设计、执行、证据与失败分类，环境阻塞不按产品缺陷调。

## 硬规则

- 默认不碰生产数据；就地测试必须备份 + 批准 + 清理。
- 先预检，再执行；预检失败不得开始测试。数据目录的读写权限与自动模式放行属于预检项，不要执行中才发现被拦截。
- 工作区前置脚本缺失或版本不一致时先初始化，不得手写 UIA 驱动/坐标点击代替。
- GUI 提权不兼容（`ELEVATION_MISMATCH`）是 `BLOCKED(env)`，不得用重试掩盖；用 `-Elevate` 一次性提权。
- 预期失败是收益最高的用例，必须显式声明。
- 崩溃是产品失败（除非专门测试崩溃恢复），必须留证据。
- 全 skip 不是通过；只有至少一个用例 `pass`，报告才可能是 PASS。
- 没有落盘的证据，等同于没有测试。
- 不把项目专属的选择器/路径/数据写入公开插件；它们留在项目仓库的测试适配器里。
- 工件走文件：计划、用例、预检、报告、日志、截图都在 run 目录。

## 参考

- `scripts/preflight.py`
- `scripts/doctor.py`
- `scripts/e2e_report.py`
- `scripts/uia_to_cases.py`
- `scripts/db_snapshot.py`
- `scripts/package_verify.py`
- `templates/e2e/`
- `templates/data-migration/`
- `templates/ui-smoke/`
- `templates/personal-test/`
- `skills/ai-debug/SKILL.md`
- `docs/TESTING.md`
