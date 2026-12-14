# AI Programming Automation

![validate](https://github.com/wangbo0552/AI-programming-automation/actions/workflows/validate.yml/badge.svg)

一个面向 Claude Code 的 AI 编程工作流插件：把“分级、门禁、证据、会话预算”固化成可复用的技能、脚本与模板。

> 本仓库是公开的通用版本，刻意不包含任何具体项目的代码、文档、路径、凭据、内网地址或业务数据。项目专属适配请留在项目自己的仓库里。

默认适配 Windows C++/Qt 桌面应用，也可用于其他跨模块项目；数据迁移只是其中一个可选的测试场景，不是使用前提。

## 这是什么

`ai-workflow` 是一个 Claude Code 插件，包含：

| 类型 | 内容 |
|---|---|
| Skills | `ai-feature-flow`、`ai-test-flow`、`ai-verify`、`ai-risk-review` |
| Scripts | `verify.sh`、`preflight.py`、`e2e_report.py`、`db_snapshot.py`、`package_verify.py`、`behavior_diff.py`、`format_changed.py`、`session_metrics.py` |
| Templates | `workflow.env.example`、`CLAUDE.snippet.md`、`ui-smoke/`、`e2e/`、`data-migration/`、个人测试体系 |
| Docs | `docs/METHODOLOGY.md`、`docs/TESTING.md`，含 Mermaid 图解 |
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

安装后，四个技能按描述按需加载；不会常驻上下文。

## 快速开始

1. 初始化工作台（推荐，一条命令完成脚本复制、配置生成与本地 git 排除）：

   ```bash
   git clone https://github.com/wangbo0552/AI-programming-automation.git
   bash AI-programming-automation/scripts/init_workspace.sh /path/to/your/repo --with-skeletons
   ```

   脚本可重复执行：已有文件默认保留；`--force` 覆盖脚本，`--force-config` 覆盖 `workflow.env`，`--with-skeletons` 额外生成 `baseline.md`、`plan.md` 与 `ledger.md` 骨架。它只把生成的 `.claude/ai/` 加入仓库本地 git 排除，不会隐藏 `.claude/` 下的其他配置。

2. 配置构建与测试命令：

   编辑 `/path/to/your/repo/.claude/ai/workflow.env`，填入项目自己的构建命令和测试可执行文件。

3. 合并规则片段：

   把 `templates/CLAUDE.snippet.md` 的通用规则并入项目 `CLAUDE.md`，保留项目专属的模块名、路径和命令。

4. 跑一次验证：

   ```bash
   bash .claude/ai/verify.sh full
   ```

   配置好命令后应得到 `RESULT: PASS`；尚未配置任何步骤时会得到 `RESULT: SKIP`（退出码 3），不会被误报为通过。

5. 先拿一个 Tier 1 任务试点，再用一个 Tier 2 任务验证整套门禁；Tier 2 交付前运行 `python .claude/ai/flow_check.py --phase delivery`。

## 技能

### `ai-feature-flow`

按风险分级编排一次非平凡变更：基线契约、计划、批量实现、独立终审、基线审计、验证与复盘。

- Tier 0：问答/查代码/单行修改，直接做；
- Tier 1：≤4 任务、单模块、无删除/并发/持久化，内联 + 定向验证；
- Tier 2：跨模块、>4 任务、删除/恢复/锁/事务，走完整流程；
- Tier 2 交付前运行 `flow_check.py --phase delivery`，计划、账本、评审来源或手工验收未闭合时阻断交付。

触发示例：`用 ai-feature-flow 做这个跨模块功能`、`把参考项目的这个功能移植过来`、`实现这个新功能`。

### `ai-test-flow`

对已有功能、数据迁移、桌面 GUI、分析流水线或权限行为做系统化测试。

- L0/L1/L2 分级：冒烟、定向、完整 E2E（与 feature 的 Tier 0/1/2 是两套刻度）；
- 阶段门禁：计划 → 环境预检 → 沙箱 → 执行 → 断言/证据 → 清理 → 报告；
- 默认沙箱：复制数据库/存储，不直接操作生产数据；
- 区分 `fail(product)`、`blocked(environment)`、`skip(expected)`；崩溃按产品失败处理；
- 证据金字塔：清单/哈希 → DB → UI → 事件日志；
- 桌面 GUI 从 `templates/ui-smoke/` 起步，支持等待、文本断言、预期弹窗、崩溃检测。

触发示例：`用 ai-test-flow 测一下导入导出`、`验收这个迁移功能`、`回归一下桌面客户端`。

### `ai-verify`

在声称完成、修复或全绿之前，运行构建与测试并给出证据。

- 没有运行输出，不得说“通过”；
- 报告必须含命令、退出码、用例数/断言数；
- 已知红与新增失败分开处理；
- Tier 2 交付前用 `flow_check.py --phase delivery` 校验计划、账本、评审来源与手工验收，FAIL 不得交付；
- 改动触及界面渲染时补 UI 冒烟；Windows 原生客户端可从 `templates/ui-smoke/` 起步。

触发示例：`按 ai-verify 验证一下`。

### `ai-risk-review`

整分支或高风险改动终审清单：数据安全、崩溃窗口、并发锁、事务、路径安全、既有行为、侵入性、测试覆盖、线程与 UI。

- 独立上下文 + 与实现不同的模型；
- 输入只给分支 diff、新增文件清单、基线契约与计划，不喂全仓；
- 每条发现必须有 `file:line`、失败场景与修复建议；
- 评审预算用可观测口径（覆盖文件 ≤ 20 个、发现 ≤ 15 条、列出未覆盖项）；第三方库内部与参考实现既有局限不计为本次缺陷；
- 先验证发现，再修复。

触发示例：`用 ai-risk-review 终审这个分支`。

## 脚本

| 脚本 | 用途 |
|---|---|
| `scripts/init_workspace.sh` | 一次性初始化项目工作台：复制脚本、生成 `workflow.env`、写入本地 git 排除；`--with-skeletons` 同时生成 `baseline.md`/`plan.md`/`ledger.md` |
| `scripts/verify.sh` | 配置驱动的构建/测试运行器，从仓库根执行并输出统一证据与退出码（0 PASS / 1 FAIL / 2 配置错误 / 3 SKIP） |
| `scripts/preflight.py` | 测试环境预检：文件/磁盘/写权限/SQLite 写探针/构建新鲜度/进程/端口/命令/环境变量/提权级别 |
| `scripts/e2e_report.py` | 合并用例结果与证据为 `report.md`/`report.json`，区分产品失败、预期跳过与环境阻塞；全 skip 默认 `SKIP`，不冒充 PASS |
| `scripts/db_snapshot.py` | SQLite 快照与 diff（行数、摘要、可选全行增删） |
| `scripts/package_verify.py` | 文件包的 SHA-256 清单生成与校验 |
| `scripts/flow_check.py` | 交付门禁：校验 `baseline.md`/`plan.md`/`ledger.md` 的基线字段、计划完成度、评审独立性与手工验收 |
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
TEST_RESULT_REGEX="test cases:|assertions:"
ERROR_PATTERN="error (C|LNK|MSB)[0-9]+|error:|错误"
GUI_SMOKE_CMD=""
```

没有任何已配置步骤被执行时，`verify.sh` 报告 `RESULT: SKIP` 并以 3 退出；只有实际执行了至少一个步骤才会出现 `RESULT: PASS`。确需空跑时加 `--allow-empty`。每次运行会在 `.claude/ai/logs/summary-*.md` 写入汇总证据。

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
| `templates/ledger.md` | 账本骨架：任务、偏差、评审来源与发现、Phase 6 四项指标 |
| `templates/ui-smoke/` | Windows UIA 冒烟/行为驱动（等待、文本断言、预期弹窗、崩溃检测、失败截图、JSON 报告） |
| `templates/e2e/` | E2E 测试计划、用例结果格式、预检配置与 run 目录约定 |
| `templates/data-migration/` | 迁移测试 playbook：包清单/哈希、DB 快照、重复/引用冲突/往返/分析阻塞 |
| `templates/personal-test/` | 个人测试体系：可运行 `run.sh`、preflight/cleanup/regression、覆盖地图与测试计划 |

测试流程的完整说明见 [`docs/TESTING.md`](docs/TESTING.md)：证据金字塔、预检清单、沙箱契约、失败分类、桌面 GUI/UIPI 注意事项与反模式。

## 示例

`examples/minimal/` 是一个假项目的配置示例，展示 `workflow.env` 与 `verify.sh` 的接线方式；不要把里面的命令直接用于真实项目。

## 方法论

完整说明见 [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md)，包含：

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
- **门禁**：基线、接口冻结、测试证据、独立终审、交付验证。
- **证据**：工件走文件；没有落盘的证据等同于没有发生。
- **账本**：任务、commit、测试证据、裁决、偏差，跨会话可恢复。
- **会话预算**：单会话超过成本/轮次/上下文阈值就落账本、换会话。
- **独立评审**：独立上下文 + 与实现不同的模型。
- **检索纪律**：符号问题走代码智能工具，宽读派子代理，grep 只用于字面文本。

## 仓库结构

```text
.
├── .claude-plugin/
│   ├── plugin.json
│   ├── marketplace.json
│   └── icon.png
├── .github/workflows/validate.yml
├── skills/
│   ├── ai-feature-flow/SKILL.md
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
│   ├── behavior_diff.py
│   ├── format_changed.py
│   └── session_metrics.py
├── templates/
│   ├── workflow.env.example
│   ├── CLAUDE.snippet.md
│   ├── baseline.md
│   ├── plan.md
│   ├── review-brief.md
│   ├── port-task-brief.md
│   ├── ledger.md
│   ├── ui-smoke/
│   ├── e2e/
│   ├── data-migration/
│   └── personal-test/
├── examples/minimal/
├── tests/
│   └── test_scripts.py
├── docs/
│   ├── METHODOLOGY.md
│   └── TESTING.md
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

端到端安装验证（推送后执行）见 [`docs/INSTALL_TEST.md`](docs/INSTALL_TEST.md)。

发布版本：

```bash
git tag v0.3.0
git push origin v0.3.0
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
- `templates/ui-smoke/uia_smoke.ps1` 需要 Windows PowerShell 5.1+ 与可访问的桌面会话。

## License

MIT
