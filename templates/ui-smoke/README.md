# UI Smoke Template (Windows / UI Automation)

A dependency-free PowerShell driver for smoke-testing native Windows desktop
apps that expose UI Automation (Qt Widgets, WinForms, WPF, MFC).

Use it when a change touches rendering and no project-specific GUI harness
exists. Copy `uia_smoke.ps1` into `<repo>/.claude/ai/` and keep the step file
next to it; do not rely on a one-off script that only ran in one session.

## Usage

```powershell
powershell -ExecutionPolicy Bypass -File uia_smoke.ps1 `
    -ProcessName MyApp -Steps steps.json
```

Or locate the window by title:

```powershell
powershell -ExecutionPolicy Bypass -File uia_smoke.ps1 `
    -WindowTitle "My App" -Steps steps.json
```

Exit code `0` means every step succeeded; `1` means a step failed. Screenshots
are saved where the step says.

## Step file

```json
[
  {"action": "dump", "filter": "login"},
  {"action": "set", "idSuffix": "edtUserName", "value": "YOUR_USER"},
  {"action": "set", "idSuffix": "edtPassword", "value": "YOUR_PASSWORD"},
  {"action": "click", "idSuffix": "btnLogin"},
  {"action": "wait", "ms": 3000},
  {"action": "click", "idSuffix": "btnSettings"},
  {"action": "click", "name": "Data Transfer"},
  {"action": "assert", "idSuffix": "importPlanTable"},
  {"action": "screenshot", "path": "smoke.png"}
]
```

Supported actions:

| action | fields | behavior |
|---|---|---|
| `click` | `idSuffix` or `name` | Invoke, SelectionItem, then mouse fallback |
| `set` | `idSuffix` or `name`, `value` | `ValuePattern.SetValue` |
| `find` | `idSuffix` or `name` | print control type or fail |
| `assert` | `idSuffix` or `name` | fail when the element is absent |
| `wait` | `ms` | sleep |
| `screenshot` | `path` | capture the primary screen |
| `dump` | optional `filter` | print automation ids/names for discovery |

## Finding automation ids

Start with `{"action": "dump", "filter": "<text>"}`. For Qt Widgets the
`AutomationId` is the object-name path from the top-level widget, so
`idSuffix` matching is usually the most stable selector.

## Caveats

- The driver enables per-monitor DPI awareness before UIA work so physical
  pixel rectangles match `SetCursorPos` and screenshots.
- It matches the window by process id plus `-WindowTitle` (exact, then
  substring) and retries startup for up to 10 seconds.
- Hidden widgets are not in the UIA tree; assert only visible state.
- Modal dialogs may block the parent window; close or handle them first.
- `set` uses `ValuePattern`; some custom editors expose the text through a
  child element instead.
- Screenshots must end with `.png` and capture the primary screen; run the
  driver on an unlocked desktop.
