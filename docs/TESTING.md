# Testing with ai-workflow — environment and tooling notes

> 测试流程规则只在 [`skills/ai-test-flow/SKILL.md`](../skills/ai-test-flow/SKILL.md) 写一次，本文件是它的技术附录。

本文件只记录放不进技能的 Windows 环境、预检工具、Qt/UIA 驱动细节与测试反模式。以下内容不重复规则：

- 测试分级、阶段与门禁、沙箱、失败分类、缺陷回环、测试证据——看 `ai-test-flow` 技能；
- 退出码词汇、工件 schema、`report.json` 字段——看 [`CONTRACTS.md`](CONTRACTS.md)；
- CLI 参数与 JSON 形状——看 [`REFERENCE.md`](REFERENCE.md)。

## 1. 预检工具 `preflight.py`

`python .claude/ai/doctor.py` 先确认工作区脚本与插件版本一致；前置脚本缺失时用 `init_workspace.sh <repo> --check` 查看漂移并按提示 `--force` 修复，不要手写 UIA 驱动顶替。

`preflight.py` 读取 JSON 配置（插件源仓库在 `scripts/`，项目工作区在 `.claude/ai/`），支持：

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

示例见 `templates/e2e/preflight.example.json`。相对路径以配置所在 git 仓库根为基准解析，不在仓库内时回退到配置文件所在目录；结果写 `--json-out` 作为报告证据。`command` 类型的字符串通过平台 shell 执行，优先使用 argv 数组；预检配置属于可信输入，不要加载不可信来源的配置。

## 2. Windows GUI：UIPI 与提权

- 提权应用不能被普通权限的 UIA 驱动读取或操作（UIPI）。驱动低于目标完整性级别时是环境阻塞，不是产品缺陷；分类与处理规则见 `ai-test-flow`。
- 能不提权就不提权：先修数据目录 ACL 或改用可写的沙箱副本。
- 必须提权时用 `uia_smoke.ps1 -Elevate`：父进程请求一次 UAC，提权子进程执行完整 steps 文件；UAC 被取消同样是环境阻塞，不要用“重试点击”掩盖。
- 目标已运行时 `preflight.py` 的 `elevation_match` 才能直接比较；未启动时由驱动在启动阶段自检 `ELEVATION_MISMATCH`。
- 记录提权次数作为度量：`-Report` 的 `environment.elevationCount`。

## 3. 驱动 `templates/ui-smoke/uia_smoke.ps1`

驱动支持的动作：

- `set` / `click` / `click_at` / `refresh` / `find` / `assert` / `wait` / `screenshot` / `dump`
- `wait_for`（元素/文本/可见/启用，带超时与间隔）
- `assert_text`（子串/正则）
- `expect_dialog` / `dismiss_dialog`（模态框是预期结果，不是异常）
- `toggle` / `get_state`
- `process_alive` / `crash_check`
- `keys`（键盘/剪贴板兜底）
- `-Elevate`（目标提权时一次性 UAC；启动自检 `ELEVATION_MISMATCH`）
- `-Report` 输出每步 JSON，`-FailureScreenshot` 失败/阻塞截图

冒烟完成后用 `uia_to_cases.py` 把 `-Report` 的 step JSON 转成 `cases.json`：`OK → pass`、`SKIP → skip(expected)`、`FAIL → fail(product)`、`BLOCKED → blocked(environment)`；报告整体 FAIL/BLOCKED 但没有对应步骤时会补一条合成用例，避免失败/阻塞运行被转成通过。

## 4. Qt / UIA 注意事项

这些是踩坑记录，不是通用保证；遇到不同 Qt 版本时以实际 UIA 树与报告为准。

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

## 5. 报告工具速查

```bash
# UI smoke only: convert the driver report first
python .claude/ai/uia_to_cases.py --report evidence/uia-report.json --out cases.json

python .claude/ai/e2e_report.py --results cases.json --out-dir <run> --evidence-dir evidence

# JSONL: one case object per line; exclude private/backup evidence from the index
python .claude/ai/e2e_report.py --results-jsonl evidence/results.jsonl --out-dir <run> \
    --evidence-dir evidence --exclude "private/*"
```

`report.md` 给人看，`report.json` 给 CI 和度量用。退出码、状态与分类的语义只定义在 `ai-test-flow` 与 `CONTRACTS.md`；工具行为由 `tests/test_scripts.py` 覆盖。

## 6. 建议观测的测试度量

- 预检阻塞率（preflight fail / runs）
- 预期失败覆盖率（声明的失败路径 / 风险项）
- 选择器不稳定率（重试/定位失败次数）
- 清理成功率
- 提权/UAC 次数
- E2E 时长与证据完整率

指标是参考，不是门禁；选择对当前项目有决策价值的几项记入账本即可。

## 7. 测试反模式

| 反模式 | 后果 | 替代 |
|---|---|---|
| 直接在生产数据上测试 | 不可恢复的数据损坏 | 沙箱副本 + 备份 |
| 把环境失败当产品失败 | 误报、返工 | `blocked(environment)` |
| 截图当断言 | 无法自动判定 | 文本/DB/哈希断言 |
| 固定 sleep 等弹窗 | 慢且不稳 | `wait_for` + `expect_dialog` |
| 一次性脚本放临时目录 | 不可复用 | run 目录 + 模板 |
| 崩溃后继续轮询 UIA | 脚本挂起 | `process_alive` / `crash_check` |
| 为测试给生产代码加钩子 | 测试侵入产品 | 适配器 + 真实路径 |
| 只跑 happy path | 失败路径上线才暴露 | 重复/损坏/取消/恢复 |

项目专属的启动命令、选择器、数据库 schema、包格式放在项目仓库的适配器里，复用同一入口、等待策略与清理命令；本插件只提供通用流程、脚本和模板。
