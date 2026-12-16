# Testing with ai-workflow

> 测试不是“跑一下看看”，而是把环境、数据、行为、证据和清理变成可复用的门禁。

`ai-feature-flow` 负责实现，`ai-test-flow` 负责对**已有功能**做系统化测试，`ai-verify` 负责证据门禁，`ai-risk-review` 负责终审。关系如下：

```text
ai-feature-flow (实现)
        │ Phase 5
        ▼
ai-test-flow (测试设计/执行/证据)
        │ report + evidence
        ▼
ai-verify (没有输出不得声称通过)
        ▲
ai-risk-review (终审时检查测试覆盖与执行安全)
```

## 1. 测试分级

| 级别 | 判定 | 产物 |
|---|---|---|
| L0 | 冒烟：启动、登录、主页面、关键控件 | 截图 + smoke 结果 |
| L1 | 定向：单模块、单 fixture、happy + 1 个失败路径 | 用例结果 + 证据 |
| L2 | 完整 E2E：多模块、真实数据、往返、失败/恢复 | 计划 + 预检 + 报告 + 清理记录 |

拿不准按 L2；不要给 L0 写完整报告，但必须留证据。

测试层级 `L0/L1/L2` 衡量测试深度，`ai-feature-flow` 的 `Tier 0/1/2` 衡量改动风险；两套刻度不要混用。

## 2. 阶段与门禁

| 阶段 | 关键动作 | 门禁 |
|---|---|---|
| 0 计划 | 范围、矩阵、预期、风险、清理 | 矩阵与期望结果可执行 |
| 1 预检 | 构建、运行时、权限、模型/算力、数据、进程/端口 | preflight PASS 或 BLOCKED 有接受人 |
| 2 沙箱 | 备份/副本、夹具、破坏性操作批准 | 恢复命令明确 |
| 3 执行 | 每步超时、预期弹窗、崩溃检测 | 预期失败显式声明 |
| 4 断言 | 工件/清单、DB、行为、事件日志 | 证据索引齐全 |
| 5 清理 | 数据、进程、端口、临时目录 | 清理幂等 |
| 6 报告 | e2e_report、基线对比、度量 | PASS/FAIL/SKIP/BLOCKED 明确 |

## 3. 证据金字塔

先做便宜且高置信的断言，再上昂贵的 GUI：

```text
工件/清单（大小、SHA-256、版本）
        ↓
数据库（快照、diff、计数、状态）
        ↓
行为/UI（页面、文案、状态机）
        ↓
环境（事件日志、崩溃转储、进程）
```

没有落盘的证据，等同于没有测试。

## 4. 环境预检

先确认工作区与插件版本一致：`python .claude/ai/doctor.py`。`.claude/ai/VERSION` 缺失或落后时，先运行 `init_workspace.sh <repo> --check`，按提示 `--force` 初始化；不要因为前置脚本缺失就手写 UIA 驱动。

`preflight.py` 读取 JSON 配置（插件源仓库为 `scripts/`，项目工作区为 `.claude/ai/`），支持：

- `file_exists` / `dir_exists` / `files_exist`
- `disk_space`
- `dir_writable`
- `sqlite_writable`（实际 INSERT + ROLLBACK，能识别“可打开但不可写”）
- `build_freshness`（产物是否旧于源码）
- `process_present` / `process_absent`
- `port_free` / `port_open`
- `command`（退出码 + 输出正则）
- `env`
- `elevation`（管理员/普通用户）
- `elevation_match`（驱动与目标进程的完整性级别比较；UIPI 不兼容时失败；同名多进程用 `pid` 指定）

退出码：`0 PASS`、`1 FAIL`、`2 config/usage`、`3 SKIP`（没有配置检查，或只有 optional 检查）。预检结果写 `--json-out`，作为报告证据。相对路径以配置所在 git 仓库根为基准解析；不在 git 仓库内时回退到配置文件所在目录。

`command` 类型的字符串通过平台 shell 执行，优先使用 argv 数组；预检配置属于可信输入，不要加载来自不可信来源的配置。

示例见 `templates/e2e/preflight.example.json`。

### 权限与 UIPI（Windows GUI）

- 提权应用不能被普通权限的 UIA 驱动读取或操作（UIPI）。启动驱动前用
  `elevation_match` 比较驱动与目标进程的 token/完整性级别；驱动低于目标时
  `BLOCKED(environment)`，不是产品失败。
- 能不提权就不提权：先修数据目录 ACL 或改用可写的沙箱副本。
- 必须提权时用 `uia_smoke.ps1 -Elevate`：父进程请求一次 UAC，提权子进程执行完整
  steps 文件；UAC 被取消也是 BLOCKED，不要用“重试点击”掩盖。
- 目标已运行时 `preflight.py` 的 `elevation_match` 才能直接比较；未启动时由驱动
  在启动阶段自检 `ELEVATION_MISMATCH`。
- 记录提权次数作为度量：`-Report` 的 `environment.elevationCount`。
- GUI 登录凭据必须来自用户确认或批准的本地测试配置；禁止从应用数据库读取/提取账号密码，凭据不得写入计划、报告或日志。
- 项目专属的 UIA/CLI/DB 适配器固定在项目自己的测试目录，复用同一入口、等待策略与清理命令；公开插件不保存项目选择器。

## 5. 沙箱与数据隔离

- 默认复制数据库/存储/配置到测试根，只操作副本。
- 就地测试必须记录：备份路径、恢复命令、风险接受人、清理步骤。
- 破坏性操作（删除、改引用、覆盖导入、发布）单独批准。
- 测试夹具用真实数据的脱敏副本；不要为测试在生产代码加钩子。

## 6. 预期失败与失败分类

测试数据画像：计划中记录夹具的包数、记录数、文件数、总字节数，并与验收声明的规模对比；规模不足时显式登记差距，不把样本耗时直接外推为全量结论。

每个用例必须能落到以下之一：

| 分类 | 含义 | 处理 |
|---|---|---|
| `pass(product)` | 产品行为符合预期 | 交付 |
| `fail(product)` | 产品缺陷 | 修复或阻塞交付 |
| `skip(expected)` | 预期拦截、已知限制、主动不跑 | 记录原因与接受人 |
| `blocked(environment)` | 权限、模型、GPU、依赖、会话问题 | 指定负责人和下一步 |

**崩溃是产品失败**（除非专门测试崩溃恢复）。必须抓事件日志、转储和最后一条应用日志。

缺陷回环：`fail(product)` 用例停止该路径，转入 `ai-debug`/修复后复跑同一用例；保留首轮失败与复跑通过两份证据，并在报告 `notes` 记录根因与修复。

预期失败是最有价值的用例：重复导入、引用冲突、包损坏、取消、恢复。把它们写成 `skip(expected)` 或专门的 `fail(expected)` 断言，避免 harness 把弹窗当成挂起。

## 7. 桌面 GUI 测试

从 `templates/ui-smoke/` 起步。驱动支持：

- `set` / `click` / `click_at` / `refresh` / `find` / `assert` / `wait` / `screenshot` / `dump`
- `wait_for`（元素/文本/可见/启用，带超时与间隔）
- `assert_text`（子串/正则）
- `expect_dialog` / `dismiss_dialog`（模态框是预期结果，不是异常）
- `toggle` / `get_state`
- `process_alive` / `crash_check`
- `keys`（键盘/剪贴板兜底）
- `-Elevate`（目标提权时一次性 UAC；启动自检 `ELEVATION_MISMATCH`）
- `-Report` 输出每步 JSON，`-FailureScreenshot` 失败/阻塞截图

Qt/UIA 注意事项：

- `AutomationId` 通常是对象名路径，按后缀匹配最稳；
- 只读输入框没有 `ValuePattern.SetValue`，改用文件选择对话框或键盘；
- 复选框/单选框用 Toggle/Selection 模式，不要假设有 `is_checked`；三态 checkbox（例如过滤态全选）会循环 PartiallyChecked，`toggle` 带 `state` 会读到目标值，仍需同时断言计数文本；
- QTableWidget 单元格在部分 Qt 版本不暴露为 UIA 子节点；用搜索过滤 + 全选，或 `click_at` 配合表矩形，断言 summary/DB 而不是单元格文本；
- 程序化切页后可能保持旧帧（UIA 树已更新）；截图或依赖重绘的断言前先 `refresh`；
- 原生文件夹选择框是同进程的 `#32770`：路径框常见 `AutomationId=1152`、确认按钮 `1`；本地化未知时用 `keys`/`click_at`；
- 隐藏控件不在 UIA 树里，只断言可见状态；
- 模态框会阻塞父窗口，先处理弹窗；
- 崩溃后窗口句柄失效，轮询前先检查进程/窗口存活；
- 时间证据分开记录：库/SDK 操作耗时记 `operation_ms`，从 UI 动作到状态可见记 `ui_visible_ms`（含自动化 invoke/轮询开销），不要把自动化延迟当成产品耗时。

冒烟完成后用 `uia_to_cases.py` 把 `-Report` 的 step JSON 转成 `cases.json`：`OK → pass`、`SKIP → skip(expected)`、`FAIL → fail(product)`、`BLOCKED → blocked(environment)`；报告整体 FAIL/BLOCKED 但没有对应步骤时会补一条合成用例，避免失败/阻塞运行被转成通过。

## 8. 报告与退出码

```bash
# UI smoke only: convert the driver report first
python .claude/ai/uia_to_cases.py --report evidence/uia-report.json --out cases.json

python .claude/ai/e2e_report.py --results cases.json --out-dir <run> --evidence-dir evidence

# JSONL: one case object per line; exclude private/backup evidence from the index
python .claude/ai/e2e_report.py --results-jsonl evidence/results.jsonl --out-dir <run> \
    --evidence-dir evidence --exclude "private/*"
```

- `0 PASS`：没有 fail/blocked，且至少有一个用例 `pass`
- `1 FAIL`：至少一个 `fail`
- `2 usage`：参数/格式错误
- `3 BLOCKED`：没有 fail，但有 `blocked(environment)`；空用例或全部用例 `skip` 也是 `SKIP`（退出 3），确需空跑时加 `--allow-empty`，确需接受全 skip 时加 `--allow-all-skip`

未显式填写 `classification` 时按 status 推导：`blocked → environment`、`skip → expected`、`pass/fail → product`。全 skip 不是通过；只有至少一个 `pass` 的报告才可能是 PASS。`--results-jsonl` 直接消费一行一个用例对象的结果文件；`--exclude <glob>` 可重复，用于把备份或私有证据排除在证据索引之外。

`report.md` 给人看，`report.json` 给 CI 和度量用。报告必须能追溯到证据路径。

## 9. 度量

建议记录：

- 预检阻塞率（preflight fail / runs）
- 预期失败覆盖率（声明的失败路径 / 风险项）
- 选择器不稳定率（重试/定位失败次数）
- 清理成功率
- 提权/UAC 次数
- E2E 时长与证据完整率

## 10. 反模式

| 反模式 | 后果 | 替代 |
|---|---|---|
| 直接在生产数据上测试 | 不可恢复的数据损坏 | 沙箱副本 + 备份 |
| 把环境失败当产品失败 | 误报、返工 | BLOCKED(environment) |
| 截图当断言 | 无法自动判定 | 文本/DB/哈希断言 |
| 固定 sleep 等弹窗 | 慢且不稳 | `wait_for` + `expect_dialog` |
| 一次性脚本放临时目录 | 不可复用 | run 目录 + 模板 |
| 崩溃后继续轮询 UIA | 脚本挂起 | `process_alive` / `crash_check` |
| 为测试给生产代码加钩子 | 测试侵入产品 | 适配器 + 真实路径 |
| 只跑 happy path | 失败路径上线才暴露 | 重复/损坏/取消/恢复 |

## 11. 最小示例

```text
.claude/ai/test-runs/2026-01-01/
├── plan.md
├── preflight.json
├── cases.json
├── evidence/
│   ├── 01-main.png
│   ├── db-before.json
│   ├── db-after.json
│   └── package.json
├── report.md
└── report.json
```

项目专属的启动命令、选择器、数据库 schema、包格式放在项目仓库的适配器里；本插件只提供通用流程、脚本和模板。
