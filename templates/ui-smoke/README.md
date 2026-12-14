# UI Smoke Template (Windows / UI Automation)

A dependency-free PowerShell driver for smoke and behavior tests of native
Windows desktop apps that expose UI Automation (Qt Widgets, WinForms, WPF,
MFC).

Use it when a change touches rendering, or when a test flow needs to drive an
existing desktop feature. Copy `uia_smoke.ps1` into `<repo>/.claude/ai/tests/`
and keep the step file next to it; do not rely on a one-off script that only
ran in one session.

## Usage

```powershell
powershell -ExecutionPolicy Bypass -File uia_smoke.ps1 `
    -ProcessName MyApp -Steps steps.json `
    -FailureScreenshot evidence/failure.png `
    -Report evidence/uia-report.json
```

Or locate the window by title:

```powershell
powershell -ExecutionPolicy Bypass -File uia_smoke.ps1 `
    -WindowTitle "My App" -Steps steps.json
```

Exit code `0` means every step succeeded; `1` means a step failed. The optional
`-FailureScreenshot` is captured on the first failure. The optional `-Report`
writes a per-step JSON report. Convert it to the E2E case format:

```bash
python .claude/ai/uia_to_cases.py --report evidence/uia-report.json \
    --out cases.json --evidence evidence/failure.png
python .claude/ai/e2e_report.py --results cases.json \
    --out-dir .claude/ai/test-runs/<run> --evidence-dir evidence
```

`uia_to_cases.py` maps `OK -> pass`, `SKIP -> skip(expected)` and
`FAIL -> fail(product)`; a report whose overall result is FAIL but which has
no failed step gets a synthetic failure case.

## Step file

```json
[
  {"action": "dump", "filter": "login"},
  {"action": "set", "idSuffix": "edtUserName", "value": "YOUR_USER"},
  {"action": "set", "idSuffix": "edtPassword", "value": "YOUR_PASSWORD"},
  {"action": "click", "idSuffix": "btnLogin"},
  {"action": "wait_for", "idSuffix": "btnSettings", "timeoutMs": 15000},
  {"action": "click", "name": "Data Transfer"},
  {"action": "assert", "idSuffix": "importPlanTable"},
  {"action": "wait_for", "text": "Operation completed", "timeoutMs": 30000},
  {"action": "assert_text", "idSuffix": "lblImportPlanSummary", "text": "Succeeded: 1"},
  {"action": "crash_check", "dumpDir": "C:/Users/me/AppData/Local/CrashDumps"},
  {"action": "screenshot", "path": "evidence/smoke.png"}
]
```

## Actions

| action | fields | behavior |
|---|---|---|
| `click` | `idSuffix` or `name`, optional `retry` | Invoke, SelectionItem, then mouse fallback |
| `set` | `idSuffix` or `name`, `value` | `ValuePattern.SetValue` |
| `keys` | `idSuffix` or `name`, `value` | focus the element and send `SendKeys` (e.g. `^v`) |
| `find` | `idSuffix`, `name`, `text`, `regex` | print control type or fail |
| `assert` | `idSuffix`, `name`, `text`, `regex` | fail when the element is absent/disabled |
| `assert_text` | selector or `text`/`regex` | fail when the visible text does not match |
| `wait_for` | selector or `text`/`regex`, `timeoutMs`, `intervalMs` | wait until the element appears in the UI tree; fails on timeout or process exit |
| `expect_dialog` | `title` or `text`/`regex` or `button`, optional `button`, `timeoutMs` | wait for a dialog, optionally click a button |
| `dismiss_dialog` | `button` (default `Confirm`), optional `title`/`text` | find a window containing the button and click it (tries `OK`/`Cancel` as fallbacks) |
| `toggle` | `idSuffix`/`name`, `state` (`on`/`off`) | set/verify a checkbox or radio button |
| `get_state` | `idSuffix`/`name` | print the TogglePattern state |
| `process_alive` | — | fail if the process or main window is gone |
| `crash_check` | optional `dumpDir` | fail on a dead window or a new `*.dmp` since start |
| `wait` | `ms` | sleep |
| `screenshot` | `path` | capture the primary screen (`.png` only) |
| `dump` | optional `filter` | print control type, name, automation id and rect |

Common fields: `label`, `optional` (record SKIP instead of failing), `retry`.
A missing expected dialog is a failure unless `optional` is set.

## Finding automation ids

Start with `{"action": "dump", "filter": "<text>"}`. For Qt Widgets the
`AutomationId` is the object-name path from the top-level widget, so
`idSuffix` matching is usually the most stable selector.

Save the steps file as UTF-8 (with or without BOM). The driver reads it with
`-Encoding UTF8`; Windows PowerShell 5.1 would otherwise decode BOM-less UTF-8
with the ANSI code page and corrupt CJK text.

## Elevation and UIPI

- A normal-integrity driver cannot send input to an elevated app. Run the
  driver at the same integrity level as the app, or avoid elevation by fixing
  data-directory permissions / using a sandbox copy.
- Prefer one elevated driver session over one UAC prompt per test step.
- Record the elevation count in the test report; it is a cost metric.

## Caveats

- The driver enables per-monitor DPI awareness before UIA work so physical
  pixel rectangles match `SetCursorPos` and screenshots.
- It matches the window by process id plus `-WindowTitle` (exact, then
  substring) and retries startup for up to 10 seconds.
- Hidden widgets are not in the UIA tree; assert only visible state.
- Modal dialogs may block the parent window; use `expect_dialog` /
  `dismiss_dialog` instead of fixed sleeps.
- Qt read-only editors reject `ValuePattern.SetValue`; use the app's file
  dialog or the `keys` action. `SendKeys` treats `+^%~(){}[]` specially, so
  escape or avoid those characters in literal text.
- Qt checkboxes/radio buttons expose TogglePattern; use `toggle`/`get_state`
  rather than assuming an `is_checked` API.
- After a crash the window handle is invalid; `wait_for` and `crash_check`
  stop early instead of polling a dead UI.
- Screenshots capture the primary screen only; run on an unlocked desktop.
