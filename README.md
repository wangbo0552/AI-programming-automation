# AI Programming Automation

![validate](https://github.com/wangbo0552/AI-programming-automation/actions/workflows/validate.yml/badge.svg)

一个面向 Claude Code 的 AI 编程工作流插件：把“分级、门禁、证据、会话预算”固化成可复用的技能、脚本与模板。

> 本仓库是公开的通用版本，刻意不包含任何具体项目的代码、文档、路径、凭据、内网地址或业务数据。项目专属适配请留在项目自己的仓库里。

默认适配 Windows C++/Qt 桌面应用，也可用于其他跨模块项目；数据迁移只是其中一个可选的测试场景，不是使用前提。首次接入可用 `init_workspace.sh --profile cmake-qt|qmake-qt|msbuild-qt` 生成 C++/Qt 起始配置，再用 `doctor.py` 检查工作区。

## 这是什么

`ai-workflow` 是一个 Claude Code 插件，包含：

| 类型 | 内容 |
|---|---|
| Skills | `ai-feature-flow`、`ai-brainstorm`、`ai-tdd`、`ai-debug`、`ai-subagent-dev`、`ai-test-flow`、`ai-verify`、`ai-risk-review` |
| Scripts | `verify.sh`、`flow_check.py`、`doctor.py`、`project_profile.py`、`preflight.py`、`e2e_report.py`、`uia_to_cases.py`、`db_snapshot.py`、`package_verify.py`、`behavior_diff.py`、`format_changed.py`、`session_metrics.py`、`session_status.py` |
| Hooks | `hooks/hooks.json`：SessionStart 自动注入 `flow_check.py --status`（仅项目存在 `.claude/ai` 工件时） |
| Templates | `workflow.env.example`、`CLAUDE.snippet.md`、`tier1.md`、`ui-smoke/`、`e2e/`、`data-migration/`、个人测试体系 |
| Docs | `docs/METHODOLOGY.md`、`docs/TESTING.md`、`docs/CONTRACTS.md`、`docs/ARCHITECTURE.md`、`docs/REFERENCE.md`，含 Mermaid 图解 |
| Marketplace | 仓库根目录同时是 marketplace，可直接安装 |

设计目标只有一个：**让“完成”有证据，让“评审”有独立性，让长任务不再靠一个会话硬撑。**

## 安装

在 Claude Code 终端中：

```text
/plugin install ai-workflow --marketplace wangbo0552/AI-programming-automation
```

或从 shell：

```bash
claude plugin install ai-workflow --marketplace wangbo0552/AI-programming-automation
```

安装后，八个技能按描述按需加载；不会常驻上下文。

## 快速开始

1. 初始化工作台（推荐，一条命令完成脚本复制、配置生成与本地 git 排除）：

   ```bash
   git clone https://github.com/wangbo0552/AI-programming-automation.git
   bash AI-programming-automation/scripts/init_workspace.sh /path/to/your/repo \
       --with-skeletons --profile auto
   ```

   脚本可重复执行：已有文件默认保留；`--force` 覆盖脚本，`--force-config` 覆盖 `workflow.env`/`preflight.json`，`--with-skeletons` 额外生成 `baseline.md`、`plan.md`、`ledger.md` 与 `tier1.md` 骨架；`--profile cmake-qt|qmake-qt|msbuild-qt|generic` 生成对应的构建/测试命令；`--check` 对比工作区脚本与插件版本，报告缺失/过期。它只把生成的 `.claude/ai/` 加入仓库本地 git 排除，不会隐藏 `.claude/` 下的其他配置。

2. 配置构建与测试命令：

   编辑 `/path/to/your/repo/.claude/ai/workflow.env`，填入项目自己的构建命令、测试可执行文件或 `TEST_CMDS`。`--profile` 只是起点，target 名称仍要按项目调整。

3. 合并规则片段：

   把 `templates/CLAUDE.snippet.md` 的通用规则并入项目 `CLAUDE.md`，保留项目专属的模块名、路径和命令。

4. 跑一次验证：

   ```bash
   bash .claude/ai/verify.sh full
   ```

   配置好命令后应得到 `RESULT: PASS`；尚未配置任何步骤时会得到 `RESULT: SKIP`（退出码 3），不会被误报为通过。

5. 先拿一个 Tier 1 任务试点（`tier1.md`），再用一个 Tier 2 任务验证整套门禁；交付前运行 `python .claude/ai/flow_check.py --phase delivery`，新会话先用 `--status` 恢复上下文。
6. 用 `python .claude/ai/doctor.py` 检查工作区脚本、配置、git exclude 与可选工具；`--check` 可发现插件升级后的脚本漂移。

## 技能

### `ai-feature-flow`

按风险分级编排一次非平凡变更：基线契约、计划、批量实现、独立终审、基线审计、验证与复盘。

- Tier 0：问答/查代码/不改变行为的单行修改，直接做；
- Tier 1：单会话可完成、可 revert、不会不可逆地改持久化/公共契约/并发语义；跨模块纯新增也算 Tier 1，用 `tier1.md` 记录；
- Tier 1（风险标记）：规模仍属 Tier 1 且可 revert，但触及 `data`/`concurrency`/`contract`/`security` 时，加一次聚焦评审和失败路径测试；
- Tier 2：不可逆、单会话做不完/一次审不完，或需要整分支终审，走完整流程；
- 分级看功能，评审看任务；`>4 个任务` 只是跨会话预警，硬阈值是“一个会话做不完”；
- Tier 2 交付前运行 `flow_check.py --phase delivery`（`--check-git --check-review` 校验 commit，并校验 reviewer transcript 与账本评审者模型一致；同时汇总 `behavior_diff.py` 的 public-api/header/large/base-changed 标记，`--behavior-base` 可改基线），Tier 1 用 `--tier 1`；计划、账本、评审来源或手工验收未闭合时阻断交付；
- Tier 1 可用 `flow_check.py --tier 1 --init` 生成 `tier1.md` 骨架；5 秒自检：改到配置 schema、持久化/用户数据、删除/恢复、并发/锁、公共接口或错误码就不是纯 Tier 1；
- 用户说“先给方案/评估”且后续可能改代码时先判级并落 `tier1.md`/`plan.md` 再动源码；数据/路径安全改动交付前必须有最小真实数据探针；评审后改代码需记录 `## Review delta`；交付完成运行 `flow_check.py --archive` 把工件移入 `history/`，避免旧账本串任务；

触发示例：`用 ai-feature-flow 做这个跨模块功能`、`把参考项目的这个功能移植过来`、`实现这个新功能`。

### `ai-brainstorm`

产品决策不明确时澄清目标、非目标、范围、优先级与兼容性/交互取舍，并输出可落盘的决策记录。

- 能查代码/文档回答的事实先自查，不拿来问用户；
- 只问必须由用户拍板且会改变方向的产品决策：一轮集中提问，每条给推荐项与影响；
- 未确认关键决策前不实现、不写工件；用户说“你定/按工作流做”时把假设写入决策记录并交回流程；
- 输出决策记录，由 `ai-feature-flow` 写入 `plan.md` 的 Scope/Non-goals、Frozen interfaces 与 Manual acceptance。

触发示例：`用 ai-brainstorm 澄清这个新功能的需求边界`、`先别写代码，帮我理清这个需求的范围和取舍`。

### `ai-tdd`

编写或修改行为代码时强制先写失败测试，再最小实现，最后在测试保护下重构。

- 铁律：没有先失败过的测试，不写生产代码；后补测试不算 TDD；
- RED（写一个行为测试并运行，确认因预期原因失败）→ GREEN（最小实现，通过且回归干净）→ REFACTOR（测试保护下重构）；
- Qt/QTest 实践：`QSignalSpy`、`QTRY_VERIFY`/`QTRY_COMPARE`、`_data()` 数据驱动、`QTemporaryDir`；
- GUI 不可单元测试时的断言先行替代：逻辑下沉 + UIA 冒烟/可观察断言先失败再修复；
- 按需参考 `references/writing-good-tests.md`（命名要捕获的破坏、独立推导期望值、mock 规则、变异检查）；
- 由 `ai-feature-flow` Phase 2 与 `ai-debug` Phase 4 调用；不替代测试设计与交付证据门禁。

触发示例：`按 ai-tdd 实现这个行为改动`、`先写失败测试再修复这个 bug`。

### `ai-debug`

遇到 bug、测试失败、崩溃、flaky 或意外行为时，先复现并定位根因，再给出最小修复与回归证据。

- 铁律：没有完成根因调查，不得提出修复方案或修改生产代码；
- 四阶段：根因调查（完整错误、稳定复现、最近改动、多组件边界证据、回溯数据流）→ 模式分析 → 单假设最小验证 → 失败测试 + 最小修复 + 回归验证；
- UI/交互症状（失效、不生效、没反应、不弹窗、不显示、卡死）先用运行态观测取证（启动应用/UIA/截图/事件日志/临时日志），只靠读代码的假设不算 Phase 1 证据；
- 排查时间盒：连续 2 个假设被证伪或 10 分钟无进展，停下汇报已排除项并请求一个关键信息；用户催进度时先给结论与下一步；
- 一次只改一个变量；修复无效先回 Phase 1，连续 3 次修复无效时停止并质疑架构，与用户讨论后再继续；
- 诊断报告契约：症状与复现、根因（含 `file:line`）、证据、影响范围、最小修复、回归测试与验证命令、未确认项；
- 只负责诊断与验证修复：`ai-feature-flow` 保留 Tier/门禁/工件，`ai-test-flow` 保留测试设计与 `blocked(environment)` 分类，`ai-verify` 保留交付证据门禁，`ai-risk-review` 保留静态风险评审；
- 按需参考：`references/root-cause-tracing.md`、`references/defense-in-depth.md`、`references/condition-based-waiting.md`。

触发示例：`帮我排查这个崩溃的根因`、`按 ai-debug 查一下这个偶发失败的测试`。

### `ai-subagent-dev`

用独立上下文的子代理逐任务执行已冻结的多任务计划：任务 brief → 实现子代理 → 独立任务评审 → 限定范围修复循环 → 整分支终审。

- 主会话只协调：写账本、生成评审包、派发子代理、裁决冲突；不亲自修评审发现；
- 所有交接走文件（`.claude/ai/subagent/`）：task brief、实现报告、单文件 review package；子代理不继承主会话历史；
- 每任务独立实现子代理遵循 `ai-tdd`；任务评审必须给出规格符合 + 代码质量两项结论；
- 修复循环最多 3 轮，每轮后做限定范围复审；Minor 延后到终审，与计划冲突的发现由主会话裁决并记入账本；
- 评审者在独立上下文/新会话中工作；能指定不同模型或更强档位时优先指定（模型不同是加分项，不是硬性条件）；风险标记任务必须保留 reviewer transcript；
- 本模式逐任务评审；`ai-feature-flow` 的“每 3~4 任务批量评审”只用于内联执行模式，二者不叠加；
- 全部任务完成后仍调用 `ai-risk-review` 做整分支终审并写入 `ledger.md` Review provenance；不替代 `ai-verify` 与 `flow_check.py --phase delivery`；
- 配套提示词：`prompts/implementer.md`、`prompts/task-reviewer.md`、`prompts/re-review.md`。

触发示例：`用 ai-subagent-dev 按计划执行这些独立任务`、`用子代理逐任务实现并评审`。

调试、TDD、头脑风暴与子代理执行方法参考 Superpowers (MIT) 思路，按本插件的契约与 Windows C++/Qt 场景重写。

### `ai-test-flow`

对已有功能、数据迁移、桌面 GUI、分析流水线或权限行为做系统化测试。

- L0/L1/L2 分级：冒烟、定向、完整 E2E（与 feature 的 Tier 0/1/2 是两套刻度）；
- 阶段门禁：计划 → 环境预检 → 沙箱 → 执行 → 断言/证据 → 清理 → 报告；
- 默认沙箱：复制数据库/存储，不直接操作生产数据；
- 区分 `fail(product)`、`blocked(environment)`、`skip(expected)`；崩溃按产品失败处理；
- 证据金字塔：清单/哈希 → DB → UI → 事件日志；
- 测试数据画像与规模差距：记录夹具包数/记录数/文件数/字节数并与宣称规模对比；
- 缺陷回环：`fail(product)` 转入 `ai-debug`/修复后复跑同一用例，保留首轮失败与复跑通过证据；
- GUI 登录凭据由用户确认或批准的本地测试配置提供，禁止从应用数据库提取；项目专属适配器固定在项目测试目录；
- 时间证据分开记录 `operation_ms`（库/SDK）与 `ui_visible_ms`（含自动化开销）；
- 桌面 GUI 从 `templates/ui-smoke/` 起步，支持等待、文本断言、预期弹窗、崩溃检测；`uia_to_cases.py` 把 `-Report` 的 step JSON 转成 `cases.json`，接入 `e2e_report.py`（支持 `--results-jsonl` 与 `--exclude`）。

触发示例：`用 ai-test-flow 测一下导入导出`、`验收这个迁移功能`、`回归一下桌面客户端`。

### `ai-verify`

在声称完成、修复或全绿之前，运行构建与测试并给出证据。

- 没有运行输出，不得说“通过”；
- 报告必须含命令、退出码、用例数/断言数；`verify.sh` 同时写 `summary-*.json`，步骤日志按 run 存于 `.claude/ai/logs/<stamp>/`，不被后续运行覆盖；
- 按改动面选 `verify.sh` 模式：`auto` 按 `AUTO_LIB_PATHS`/`AUTO_APP_PATHS`/`AUTO_TEST_PATHS` 路由，或显式 `full`/`lib`/`quick`，同一改动不要反复跑 `full`；源码有改动但用例数未增长时输出 `note:` 提醒补测试；
- 已知红与新增失败分开处理；
- Tier 2 交付前用 `flow_check.py --phase delivery --check-git --check-review` 校验计划、账本、commit、评审来源、手工验收并汇总 `behavior_diff.py` 标记，FAIL 不得交付；Tier 1 用 `--tier 1`，缺失记录用 `--tier 1 --init` 生成，交付后 `--archive` 归档；
- 改动触及界面渲染时补 UI 冒烟；Windows 原生客户端可从 `templates/ui-smoke/` 起步。

触发示例：`按 ai-verify 验证一下`。

### `ai-risk-review`

整分支或高风险改动终审清单：数据安全、崩溃窗口、并发锁、事务、路径安全、既有行为、侵入性、测试覆盖、线程与 UI。

- 独立上下文/新会话；当前实现会话不能自评；能使用不同模型时优先使用，单模型不阻塞；
- 输入只给分支 diff、新增文件清单、基线契约与计划，不喂全仓；
- 评审来源（模型/会话/reviewer transcript）写入账本，`flow_check --check-review` 校验 transcript 存在且与账本评审者模型一致；
- 每条发现必须有 `file:line`、失败场景与修复建议；
- 评审预算用可观测口径（覆盖文件 ≤ 20 个、发现 ≤ 15 条、列出未覆盖项）；第三方库内部与参考实现既有局限不计为本次缺陷；
- 先验证发现，再修复。

触发示例：`用 ai-risk-review 终审这个分支`。

## 脚本

| 脚本 | 用途 |
|---|---|
| `scripts/init_workspace.sh` | 一次性初始化项目工作台：复制脚本、生成 `workflow.env`、写入本地 git 排除；`--with-skeletons` 生成 `baseline.md`/`plan.md`/`ledger.md`/`tier1.md`，`--profile` 生成 C++/Qt 起始配置，`--check` 报告脚本漂移 |
| `scripts/project_profile.py` | 按 `CMakeLists.txt`/`*.pro`/`*.sln` 自动生成 `workflow.env` 与 `preflight.json` 起点 |
| `scripts/verify.sh` | 配置驱动的构建/测试运行器，支持 `TEST_EXES`/`TEST_CMDS` 与 `full\|quick\|run\|lib\|gui\|auto` 模式（`auto` 按改动路径路由），输出 Markdown + JSON 证据与退出码（0 PASS / 1 FAIL / 2 配置错误 / 3 SKIP）；步骤日志按 run 目录隔离，源码改动但用例数未增长时输出 `note:` |
| `scripts/doctor.py` | 检查工作区脚本、配置、git exclude、日志目录/数量、版本、CLAUDE.md 触发条款与可选工具（clang-format/PowerShell/shellcheck/claude）；`--prune-logs <days>` 清理旧日志，`--prune-runs <days>` 清理旧测试 run |
| `scripts/preflight.py` | 测试环境预检：文件/磁盘/写权限/SQLite 写探针/构建新鲜度/进程/端口/命令/环境变量/提权级别；`elevation_match` 比较驱动与目标进程的完整性级别；相对路径按 git 仓库根解析 |
| `scripts/e2e_report.py` | 合并 JSON/JSONL 用例结果与证据为 `report.md`/`report.json`，区分产品失败、预期跳过与环境阻塞；`--exclude` 排除私有证据；全 skip 默认 `SKIP`，不冒充 PASS |
| `scripts/uia_to_cases.py` | 把 `uia_smoke.ps1 -Report` 的 step JSON 转成 `cases.json`；整体 FAIL/BLOCKED 但没有对应步骤时补合成用例 |
| `scripts/db_snapshot.py` | SQLite 快照与 diff（行数、摘要、可选全行增删） |
| `scripts/package_verify.py` | 文件包的 SHA-256 清单生成与校验 |
| `scripts/flow_check.py` | 交付门禁：校验 `baseline.md`/`plan.md`/`ledger.md` 或 `tier1.md`；`--status` 给下一步，`--check-git` 校验 commit，`--check-review` 校验 reviewer transcript，Tier 2 交付汇总 `behavior_diff.py` 标记（`--behavior-base`）；`--tier 1 --init` 生成 `tier1.md` 骨架，`--archive` 把工件移入 `history/` |
| `scripts/session_status.py` | 插件 `SessionStart` hook 入口：项目存在 `.claude/ai` 工件时输出 `flow_check.py --status`，否则静默 |
| `scripts/check.sh` | 本地与 CI 共用的单一检查入口 |
| `scripts/behavior_diff.py` | 与主分支的差异审计：公共 API、测试、文档、大改动、共享文件 |
| `scripts/format_changed.py` | 只格式化 git 改动行（含暂存区与 `--base` 分支差异），避免全仓重排 |
| `scripts/session_metrics.py` | 从会话转录统计成本、时长、工具调用、构建/测试次数、token 与子代理开销 |

`verify.sh` 通过 `.claude/ai/workflow.env` 配置：

```bash
BUILD_LIB_CMD=""
BUILD_APP_CMD=""
BUILD_TESTS_CMD=""
TEST_EXES=()
TEST_CMDS=()
TEST_RESULT_REGEX="test cases:|assertions:"
TEST_CASES_REGEX="test cases:[[:space:]]*([0-9]+)"
TEST_ASSERTIONS_REGEX="assertions:[[:space:]]*([0-9]+)"
ERROR_PATTERN="error (C|LNK|MSB)[0-9]+|error:|错误"
GUI_SMOKE_CMD=""
AUTO_LIB_PATHS=""
AUTO_APP_PATHS=""
AUTO_TEST_PATHS=""
AUTO_BASE="origin/main"
```

没有任何已配置步骤被执行时，`verify.sh` 报告 `RESULT: SKIP` 并以 3 退出；只有实际执行了至少一个步骤才会出现 `RESULT: PASS`。确需空跑时加 `--allow-empty`。每次运行在 `.claude/ai/logs/` 写入 `summary-*.md` 与 `summary-*.json`，步骤日志写入按 run 隔离的 `.claude/ai/logs/<stamp>/`，后续运行不会覆盖历史证据；JSON 含每步命令、退出码、日志、用例数与断言数，可用 `--json-out` 指定路径。`auto` 模式按 `AUTO_LIB_PATHS`/`AUTO_APP_PATHS`/`AUTO_TEST_PATHS` 路由改动；源码有改动而用例数/断言数相对上次未增长时输出 `note:` 提示补测试。

`behavior_diff.py` 的 `public-api`/`test`/`header` 默认值面向 C/C++ 布局，可用 `--include-dir`、`--test-prefix`、`--large-threshold` 覆盖。

## 模板

| 模板 | 用途 |
|---|---|
| `templates/workflow.env.example` | `verify.sh` 的配置样例 |
| `templates/CLAUDE.snippet.md` | 可并入项目 `CLAUDE.md` 的通用规则（含流程优先级） |
| `templates/baseline.md` | Phase 0 基线骨架：契约、白名单、真实数据探针 |
| `templates/plan.md` | Phase 1 计划骨架：目标、冻结接口、任务与验收 |
| `templates/review-brief.md` | 独立评审 brief：输入裁剪、两阶段评审、预算与严重度门禁 |
| `templates/port-task-brief.md` | 移植/克隆任务 brief：参考清单、复制 + 定向 diff、保真检查表 |
| `templates/tier1.md` | Tier 1 快车道：变更、定向验证、风险标记、行为变化、测试证据、评审与增量复核、回滚与 commit |
| `templates/ledger.md` | 账本骨架：任务、偏差、评审来源（含 reviewer transcript）与发现、Phase 6 指标 |
| `templates/ui-smoke/` | Windows UIA 冒烟/行为驱动（等待、文本断言、预期弹窗、崩溃检测、失败截图、JSON 报告） |
| `templates/e2e/` | E2E 测试计划、用例结果格式、预检配置与 run 目录约定 |
| `templates/data-migration/` | 迁移测试 playbook：包清单/哈希、DB 快照、重复/引用冲突/往返/分析阻塞 |
| `templates/personal-test/` | 个人测试体系：可运行 `run.sh`、preflight/cleanup/regression、覆盖地图与测试计划 |

测试流程的完整说明见 [`docs/TESTING.md`](docs/TESTING.md)：证据金字塔、预检清单、沙箱契约、失败分类、桌面 GUI/UIPI 注意事项与反模式。

## 示例

`examples/minimal/` 是一个假项目的配置示例，展示 `workflow.env` 与 `verify.sh` 的接线方式；不要把里面的命令直接用于真实项目。

## 方法论

完整说明见 [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md)，接口与共享常量见 [`docs/CONTRACTS.md`](docs/CONTRACTS.md)，分层说明见 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)，CLI/JSON 参考见 [`docs/REFERENCE.md`](docs/REFERENCE.md)。METHODOLOGY 包含：

- 三层结构：策略 / 方法 / 执行；
- 分级决策树；
- 阶段与门禁；
- 会话预算与切分；
- 检索纪律；
- 工件与证据链；
- 评审独立性；
- 常见反模式。

一句话总结：**用分级决定仪式轻重，用门禁保证证据，用账本跨会话续命，用会话预算控制成本。**

## 设计原则

- **分级**：小改动不套重流程，高风险改动不省门禁。
- **门禁**：基线、接口冻结、测试证据、独立终审、交付验证；能脚本化的门禁就脚本化。
- **契约**：退出码、分级、失败分类、工件字段集中在 `docs/CONTRACTS.md`，脚本与技能共同遵守。
- **证据**：工件走文件；没有落盘的证据等同于没有发生。
- **账本**：任务、commit、测试证据、裁决、偏差，跨会话可恢复。
- **会话预算**：单会话超过成本/轮次/上下文阈值就落账本、换会话。
- **独立评审**：独立上下文/新会话；不同模型是推荐项，不是硬性条件。
- **检索纪律**：符号问题走代码智能工具，宽读派子代理，grep 只用于字面文本。

## 仓库结构

```text
.
├── .claude-plugin/
│   ├── plugin.json
│   ├── marketplace.json
│   └── icon.png
├── .github/workflows/validate.yml
├── hooks/
│   └── hooks.json
├── skills/
│   ├── ai-feature-flow/SKILL.md
│   ├── ai-brainstorm/SKILL.md
│   ├── ai-tdd/
│   │   ├── SKILL.md
│   │   └── references/writing-good-tests.md
│   ├── ai-debug/
│   │   ├── SKILL.md
│   │   └── references/
│   │       ├── root-cause-tracing.md
│   │       ├── defense-in-depth.md
│   │       └── condition-based-waiting.md
│   ├── ai-subagent-dev/
│   │   ├── SKILL.md
│   │   └── prompts/
│   │       ├── implementer.md
│   │       ├── task-reviewer.md
│   │       └── re-review.md
│   ├── ai-test-flow/SKILL.md
│   ├── ai-verify/SKILL.md
│   └── ai-risk-review/SKILL.md
├── scripts/
│   ├── init_workspace.sh
│   ├── verify.sh
│   ├── check.sh
│   ├── preflight.py
│   ├── e2e_report.py
│   ├── db_snapshot.py
│   ├── package_verify.py
│   ├── flow_check.py
│   ├── doctor.py
│   ├── uia_to_cases.py
│   ├── project_profile.py
│   ├── behavior_diff.py
│   ├── format_changed.py
│   ├── session_metrics.py
│   └── session_status.py
├── templates/
│   ├── workflow.env.example
│   ├── CLAUDE.snippet.md
│   ├── baseline.md
│   ├── plan.md
│   ├── ledger.md
│   ├── tier1.md
│   ├── review-brief.md
│   ├── port-task-brief.md
│   ├── ui-smoke/
│   ├── e2e/
│   ├── data-migration/
│   └── personal-test/
├── evals/
│   └── skill-routing/
├── examples/minimal/
├── tests/
│   └── test_scripts.py
├── docs/
│   ├── METHODOLOGY.md
│   ├── TESTING.md
│   ├── CONTRACTS.md
│   ├── ARCHITECTURE.md
│   ├── REFERENCE.md
│   └── INSTALL_TEST.md
├── CHANGELOG.md
└── LICENSE
```

## 开发与测试

本地检查（与 CI 同一入口）：

```bash
bash scripts/check.sh
```

`check.sh` 依次运行 shell 语法、ShellCheck（未安装则跳过）、Python 语法、全部单测与 `claude plugin validate`（CLI 缺失则跳过）。运行单个测试：

```bash
python -m unittest discover -s tests -v -k VerifyShTest
```

CI 在 push 与 PR 时运行同一入口（Ubuntu Python 3.10/3.12 矩阵 + Windows 任务）：`.github/workflows/validate.yml`。

技能路由评测（可选，会启动真实 Claude 子进程并消耗额度）：

```bash
claude plugin eval . --case skill-routing/test-flow --runs 1 --max-cost-usd 2 --no-publish --trust-plugin
```

完整用例与说明见 [`evals/README.md`](evals/README.md)。

端到端安装验证（推送后执行）见 [`docs/INSTALL_TEST.md`](docs/INSTALL_TEST.md)。

发布版本：

```bash
git tag v0.11.0
git push origin v0.11.0
```

## 安全与脱敏

- 本仓库不包含任何具体项目的源码、文档、内网地址、数据库路径、凭据或业务数据。
- 不要提交 `.env`、`*.local.json`、日志、测试报告或任何密钥。
- 如果你 fork 后加入项目专属适配，请把适配留在项目仓库，不要回传到公开仓库。
- 发布前建议跑一次密钥扫描，并检查 `git diff --cached` 的文件清单。

## 兼容性

- Claude Code 插件格式；技能按描述按需加载。
- 脚本需要 bash 与 Python 3.10+。
- `format_changed.py` 需要 clang-format；可通过 `CLANG_FORMAT` 指定路径。
- `session_metrics.py` 默认读取 `~/.claude/projects/<project-slug>` 下的会话转录，并合并 `<session>/subagents/agent-*.jsonl` 子代理开销。
- `templates/ui-smoke/uia_smoke.ps1` 需要 Windows PowerShell 5.1+ 与可访问的桌面会话；目标提权时用 `-Elevate`，启动自检驱动/目标完整性级别，不兼容按 `BLOCKED(env)` 处理。

## License

MIT
