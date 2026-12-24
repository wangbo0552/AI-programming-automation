# AI Programming Automation

![validate](https://github.com/wangbo0552/AI-programming-automation/actions/workflows/validate.yml/badge.svg)

一个面向 Claude Code 的 AI 编程工作流插件：把“分级、门禁、证据、会话预算”固化成可复用的技能、脚本与模板。

> 本仓库是公开的通用版本，刻意不包含任何具体项目的代码、文档、路径、凭据、内网地址或业务数据。项目专属适配请留在项目自己的仓库里。

默认适配 Windows C++/Qt 桌面应用，也可用于其他跨模块项目；数据迁移只是其中一个可选的测试场景，不是使用前提。首次接入可用 `init_workspace.sh --profile cmake-qt|qmake-qt|msbuild-qt` 生成 C++/Qt 起始配置，再用 `doctor.py` 检查工作区。

**规则只写一处。** 每个技能的 `SKILL.md` 是它负责的流程规则的唯一权威；`templates/CLAUDE.snippet.md` 只做常驻路由与铁律；本文件与 `docs/METHODOLOGY.md`、`docs/TESTING.md` 只提供概览、理由与链接，不复述细则。归属表见 [`docs/CONTRACTS.md`](docs/CONTRACTS.md) 第 7 节。

## 这是什么

`ai-workflow` 是一个 Claude Code 插件，包含：

| 类型 | 内容 |
|---|---|
| Skills | `ai-feature-flow`、`ai-brainstorm`、`ai-tdd`、`ai-debug`、`ai-subagent-dev`、`ai-test-flow`、`ai-verify`、`ai-risk-review` |
| Scripts | `verify.sh`、`flow_check.py`、`doctor.py`、`project_profile.py`、`preflight.py`、`e2e_report.py`、`uia_to_cases.py`、`db_snapshot.py`、`package_verify.py`、`behavior_diff.py`、`format_changed.py`、`session_metrics.py`、`session_status.py`、`agent_dag.py`、`agent_runtime.py`、`agent_coordinator.py` |
| Hooks | `hooks/hooks.json`：SessionStart 自动注入 `flow_check.py --status`（仅项目存在 `.claude/ai` 工件时） |
| Templates | `workflow.env.example`、`CLAUDE.snippet.md`、`tier1.md`、`ui-smoke/`、`e2e/`、`data-migration/`、个人测试体系 |
| Docs | `docs/METHODOLOGY.md`（方法与反模式）、`docs/CONTRACTS.md`（机器契约与规则归属）、`docs/TESTING.md`（Windows 测试环境细节）、`docs/ARCHITECTURE.md`、`docs/REFERENCE.md`、`docs/AGENT_DAG.md`、`docs/AGENT_RUNTIME.md`、`docs/AGENT_COORDINATOR.md` |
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

安装后，八个技能按描述按需加载；不会常驻上下文。常驻的只有合并进项目 `CLAUDE.md` 的一小段路由与铁律（约 50 行）。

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

   把 `templates/CLAUDE.snippet.md` 的路由与铁律并入项目 `CLAUDE.md`，保留项目专属的模块名、路径和命令。

4. 跑一次验证：

   ```bash
   bash .claude/ai/verify.sh full
   ```

   配置好命令后应得到 `RESULT: PASS`；尚未配置任何步骤时会得到 `RESULT: SKIP`（退出码 3），不会被误报为通过。

5. 先拿一个 Tier 1 任务试点（`tier1.md`），再用一个 Tier 2 任务验证整套门禁；交付前运行 `python .claude/ai/flow_check.py --phase delivery`，新会话先用 `--status` 恢复上下文。
6. 用 `python .claude/ai/doctor.py` 检查工作区脚本、配置、git exclude 与可选工具；`--check` 可发现插件升级后的脚本漂移。

## 技能

八个技能的规则分别只在其 `SKILL.md` 维护；下表只是路由。何时触发、何时不触发以各技能的 `description` 为准，完整流程、门禁与清单以技能正文为准。

| 技能 | 何时使用 | 权威规则 |
|---|---|---|
| `ai-feature-flow` | 非平凡变更的主流程：新功能、移植、迁移、跨模块重构、高风险修复；先判级，Tier 0 直接做，Tier 1 走 `tier1.md` 快车道，Tier 2 走完整流程 | [`SKILL.md`](skills/ai-feature-flow/SKILL.md) |
| `ai-test-flow` | 对已有功能、数据迁移、桌面 GUI、分析流水线或权限做系统化测试（L0/L1/L2） | [`SKILL.md`](skills/ai-test-flow/SKILL.md) |
| `ai-verify` | 在声称完成、修复、全绿或提交前运行构建与测试并给出证据；Tier 2 / Tier 1 交付门禁入口 | [`SKILL.md`](skills/ai-verify/SKILL.md) |
| `ai-risk-review` | 整分支或带风险标记的改动在独立上下文中终审 | [`SKILL.md`](skills/ai-risk-review/SKILL.md) |
| `ai-brainstorm` | 产品决策不明确时一轮集中澄清并输出决策记录 | [`SKILL.md`](skills/ai-brainstorm/SKILL.md) |
| `ai-tdd` | 编写或修改行为代码时先写失败测试，再最小实现，最后在测试保护下重构 | [`SKILL.md`](skills/ai-tdd/SKILL.md) |
| `ai-debug` | bug、测试失败、崩溃、flaky 或 UI 症状：先复现与定位根因，再最小修复并给回归证据 | [`SKILL.md`](skills/ai-debug/SKILL.md) |
| `ai-subagent-dev` | 已冻结计划的多任务实现：独立上下文子代理逐任务实现、评审与限定范围修复 | [`SKILL.md`](skills/ai-subagent-dev/SKILL.md) |

常用触发示例：`用 ai-feature-flow 做这个跨模块功能`、`用 ai-test-flow 测一下导入导出`、`按 ai-verify 验证一下`、`按 ai-debug 排查这个崩溃的根因`、`用 ai-risk-review 终审这个分支`。其余技能与反触发边界见各自的 `description`。

调试、TDD、头脑风暴与子代理执行方法参考 Superpowers (MIT) 思路，按本插件的契约与 Windows C++/Qt 场景重写。

## 脚本

| 脚本 | 用途 |
|---|---|
| `scripts/init_workspace.sh` | 一次性初始化项目工作台：复制脚本、生成 `workflow.env`、写入本地 git 排除；`--with-skeletons`、`--profile`、`--check` 见上文 |
| `scripts/project_profile.py` | 按 `CMakeLists.txt`/`*.pro`/`*.sln` 自动生成 `workflow.env` 与 `preflight.json` 起点 |
| `scripts/verify.sh` | 配置驱动的构建/测试运行器，模式 `full\|quick\|run\|lib\|gui\|auto`；输出 Markdown + JSON 证据与退出码（0 PASS / 1 FAIL / 2 配置错误 / 3 SKIP） |
| `scripts/doctor.py` | 检查工作区脚本、配置、git exclude、日志/运行目录、版本、CLAUDE.md 触发条款与可选工具；`--prune-logs`、`--prune-runs` 清理旧文件 |
| `scripts/preflight.py` | 测试环境预检：文件/磁盘/写权限/SQLite 写探针/构建新鲜度/进程/端口/命令/环境变量/提权级别 |
| `scripts/e2e_report.py` | 合并 JSON/JSONL 用例结果与证据为 `report.md`/`report.json`；区分产品失败、预期跳过与环境阻塞；全 skip 默认 `SKIP` |
| `scripts/uia_to_cases.py` | 把 `uia_smoke.ps1 -Report` 的 step JSON 转成 `cases.json` |
| `scripts/db_snapshot.py` | SQLite 快照与 diff（行数、摘要、可选全行增删） |
| `scripts/package_verify.py` | 文件包的 SHA-256 清单生成与校验 |
| `scripts/flow_check.py` | 交付门禁：校验 `baseline.md`/`plan.md`/`ledger.md` 或 `tier1.md`；`--status`、`--check-git`、`--check-review`、`--tier 1 --init`、`--archive` 等 |
| `scripts/session_status.py` | 插件 `SessionStart` hook 入口：项目存在 `.claude/ai` 工件时输出 `flow_check.py --status`，否则静默 |
| `scripts/check.sh` | 本地与 CI 共用的单一检查入口 |
| `scripts/behavior_diff.py` | 与主分支的差异审计：公共 API、测试、文档、大改动、共享文件 |
| `scripts/format_changed.py` | 只格式化 git 改动行（含暂存区与 `--base` 分支差异），避免全仓重排 |
| `scripts/session_metrics.py` | 从会话转录统计成本、时长、工具调用、构建/测试次数、token 与子代理开销 |
| `scripts/agent_dag.py` / `scripts/agent_runtime.py` | DAG 依赖与写集规划、Worktree 准备、事件溯源任务状态/租约恢复；详见 `docs/AGENT_DAG.md` 与 `docs/AGENT_RUNTIME.md` |

完整 CLI 参数、环境变量与 JSON 字段见 [`docs/REFERENCE.md`](docs/REFERENCE.md)；退出码、工件 schema 等共享常量见 [`docs/CONTRACTS.md`](docs/CONTRACTS.md)。`verify.sh` 的配置样例是 `templates/workflow.env.example`：没有任何已配置步骤被执行时报告 `RESULT: SKIP` 并以 3 退出；只有实际执行了至少一个步骤才会出现 `RESULT: PASS`（确需空跑时加 `--allow-empty`）。

`verify.sh` 每次运行都在 `.claude/ai/logs/` 写入 `summary-*.md` 与 `summary-*.json`，步骤日志写入按 run 隔离的 `.claude/ai/logs/<stamp>/`，后续运行不会覆盖历史证据。`auto` 模式的路由依据是 **`AUTO_BASE`（默认 `origin/main`）merge-base 以来的已提交改动、未提交改动与未跟踪新文件的并集**：只涉及 `AUTO_LIB_PATHS` 跑 `lib + tests`，只涉及 `AUTO_TEST_PATHS` 跑 `quick`，涉及 `AUTO_APP_PATHS` 或其他未知路径跑 `full`，只改 `docs/*`、`*.md`、`.claude/*` 才返回 SKIP。三个路径变量都未配置，或 `AUTO_BASE` 无法解析（未 fetch、无远端、非 git 仓库）时一律回退 `full`，不会静默跳过。源码有改动而用例数/断言数相对上次未增长时输出 `note:` 提示补测试。

## 模板

| 模板 | 用途 |
|---|---|
| `templates/workflow.env.example` | `verify.sh` 的配置样例与 `auto` 路由说明 |
| `templates/CLAUDE.snippet.md` | 并入项目 `CLAUDE.md` 的常驻路由与铁律（约 50 行；细则指向所属技能与文档） |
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

## 示例与文档

`examples/minimal/` 是一个假项目的配置示例，展示 `workflow.env` 与 `verify.sh` 的接线方式；不要把里面的命令直接用于真实项目。

- **流程规则**：看八个技能的 `SKILL.md`，那里是唯一权威。
- **测试方法与环境细节**：[`skills/ai-test-flow/SKILL.md`](skills/ai-test-flow/SKILL.md) 管流程规则；[`docs/TESTING.md`](docs/TESTING.md) 只记录放不进技能的 Windows 预检、UIPI、Qt/UIA 技术细节与反模式。
- **方法、分层与理由**：[`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) 提供三层结构、分级思路、工件链、反模式与采用步骤。
- **机器契约与规则归属**：[`docs/CONTRACTS.md`](docs/CONTRACTS.md)；**分层说明**：[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)；**CLI/JSON 参考**：[`docs/REFERENCE.md`](docs/REFERENCE.md)。

一句话总结：**用分级决定仪式轻重，用门禁保证证据，用账本跨会话续命，用会话预算控制成本。**

## 设计原则

- **分级**：小改动不套重流程，高风险改动不省门禁。
- **门禁**：基线、接口冻结、测试证据、独立终审、交付验证；能脚本化的门禁就脚本化。
- **契约**：退出码、分级词汇、失败分类、工件字段等共享常量集中在 `docs/CONTRACTS.md`，脚本与测试共同遵守；流程规则只在所属技能维护。
- **证据**：工件走文件；没有落盘的证据等同于没有发生。
- **账本**：任务、commit、测试证据、裁决、偏差，跨会话可恢复。
- **会话预算**：单会话超过成本/轮次/上下文阈值就落账本、换会话。
- **独立评审**：独立上下文/新会话；不同模型是推荐项，不是硬性条件。
- **检索纪律**：符号问题走代码智能工具，宽读派子代理，grep 只用于字面文本。
- **规则不重复**：常驻规则只有一小段路由与铁律，细则按需加载；文档链接到权威而不是复述。

## 仓库结构

```text
.
├── .claude-plugin/          plugin.json、marketplace.json
├── .github/workflows/       CI：Ubuntu（Python 3.10/3.12）+ Windows
├── hooks/hooks.json         SessionStart → scripts/session_status.py
├── skills/                  八个技能；各 SKILL.md 是其规则的唯一权威
│   └── */                   按需附 references/（debug、tdd）或 prompts/（subagent-dev）
├── scripts/                 15 个独立 CLI（见上表）
├── templates/               工件骨架、评审 brief、workflow.env 样例、ui-smoke/e2e/data-migration/personal-test
├── evals/skill-routing/     13 个技能路由评测用例
├── examples/minimal/        假项目配置示例
├── tests/test_scripts.py    端到端单测
├── docs/                    METHODOLOGY、TESTING、CONTRACTS、ARCHITECTURE、REFERENCE、INSTALL_TEST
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
git tag v0.14.0
git push origin v0.14.0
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
