# Generic Windows UI Automation smoke/behavior driver.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File uia_smoke.ps1 `
#       -ProcessName MyApp -Steps steps.json `
#       [-FailureScreenshot failure.png] [-Report report.json]
#
# Steps file: a JSON array. Existing actions:
#   {"action":"set","idSuffix":"edtUserName","value":"YOUR_USER"}
#   {"action":"click","idSuffix":"btnLogin"}
#   {"action":"click","name":"Import"}
#   {"action":"find","idSuffix":"mainTable"}
#   {"action":"assert","idSuffix":"mainTable"}
#   {"action":"wait","ms":1000}
#   {"action":"screenshot","path":"smoke.png"}
#   {"action":"dump","filter":"transfer"}
#
# Test-flow additions:
#   {"action":"wait_for","idSuffix":"btnStart","timeoutMs":10000}
#   {"action":"wait_for","text":"Operation completed","timeoutMs":30000}
#   {"action":"assert_text","idSuffix":"lblSummary","text":"PASS"}
#   {"action":"assert_text","text":"Preview failed"}
#   {"action":"expect_dialog","text":"Preview failed","button":"Confirm"}
#   {"action":"dismiss_dialog","button":"Confirm"}
#   {"action":"toggle","idSuffix":"chkConfirm","state":"on"}
#   {"action":"get_state","idSuffix":"chkConfirm"}
#   {"action":"process_alive"}
#   {"action":"crash_check","dumpDir":"C:/CrashDumps"}
#   {"action":"keys","idSuffix":"edtPath","value":"^v"}
#
# Common fields: label, timeoutMs, intervalMs, retry, optional, text, regex.
# Exit code 0 means every step succeeded; 1 means a step failed.

param(
    [Parameter(Mandatory = $true)][string]$Steps,
    [string]$ProcessName = "",
    [string]$WindowTitle = "",
    [string]$FailureScreenshot = "",
    [string]$Report = ""
)

$ErrorActionPreference = "Stop"

Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Win32Smoke {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint dx, uint dy, uint data, UIntPtr extra);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr hWnd);
}
"@
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Win32Dpi {
  [DllImport("shcore.dll")] public static extern int SetProcessDpiAwareness(int value);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@

# UIA rectangles are physical pixels. Without DPI awareness, PowerShell 5.1
# runs DPI-unaware and the mouse fallback/screenshots are scaled incorrectly.
$dpiResult = -1
try {
    $dpiResult = [Win32Dpi]::SetProcessDpiAwareness(2)
}
catch { }
if ($dpiResult -ne 0) {
    [Win32Dpi]::SetProcessDPIAware() | Out-Null
}

$script:MainWindow = $null
$script:MainWindowHandle = 0
$script:Results = @()
$script:HadFailure = $false
$script:StartedAt = Get-Date

function Save-Screenshot([string]$path) {
    $full = [System.IO.Path]::GetFullPath($path)
    if (-not $full.ToLower().EndsWith(".png")) {
        throw "screenshot path must end with .png: $path"
    }
    $parent = Split-Path -Parent $full
    if ($parent) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
    $bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
    $bitmap = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen(
            $bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
        $bitmap.Save($full)
    }
    finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
}

function Add-Result($index, $label, $action, $status, $detail) {
    $script:Results += [pscustomobject]@{
        index = $index
        label = $label
        action = $action
        status = $status
        detail = $detail
        time = (Get-Date -Format "HH:mm:ss")
    }
}

function Write-Report() {
    if (-not $Report) {
        return
    }
    $parent = Split-Path -Parent $Report
    if ($parent) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
    $state = "PASS"
    if ($script:HadFailure) { $state = "FAIL" }
    $payload = [pscustomobject]@{
        result = $state
        started = $script:StartedAt.ToString("o")
        steps = $script:Results
    }
    $json = $payload | ConvertTo-Json -Depth 6
    # UTF8Encoding(false): Windows PowerShell 5.1 Set-Content -Encoding UTF8
    # writes a BOM, which breaks strict JSON readers.
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Report, $json, $utf8)
}

function Fail([string]$message) {
    [Console]::Error.WriteLine("FAIL " + $message)
    if ($FailureScreenshot) {
        try {
            Save-Screenshot $FailureScreenshot
            [Console]::Error.WriteLine("failure screenshot: " + $FailureScreenshot)
        }
        catch {
            [Console]::Error.WriteLine(
                "warn: cannot save failure screenshot: " + $_.Exception.Message)
        }
    }
    $script:HadFailure = $true
    $script:Results += [pscustomobject]@{
        index = 0
        label = "failure"
        action = "fail"
        status = "FAIL"
        detail = $message
        time = (Get-Date -Format "HH:mm:ss")
    }
    Write-Report
    exit 1
}

function Get-TargetProcess {
    $name = $ProcessName
    if ($name -and $name.ToLower().EndsWith(".exe")) {
        $name = $name.Substring(0, $name.Length - 4)
    }
    $deadline = (Get-Date).AddSeconds(10)
    while ((Get-Date) -lt $deadline) {
        $processes = @()
        if ($name) {
            $processes = Get-Process -Name $name -ErrorAction SilentlyContinue
        }
        if (-not $processes -and $WindowTitle) {
            $processes = Get-Process |
                Where-Object { $_.MainWindowTitle -like "*$WindowTitle*" }
        }
        if ($processes) {
            return $processes | Select-Object -First 1
        }
        Start-Sleep -Milliseconds 250
    }
    Fail "target process not found"
}

function Get-AppWindows([int]$processId) {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $condition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ProcessIdProperty,
        $processId)
    return @($root.FindAll(
        [System.Windows.Automation.TreeScope]::Children, $condition))
}

function Get-AppWindow([int]$processId, [string]$title) {
    $windows = Get-AppWindows $processId
    if ($title) {
        foreach ($window in $windows) {
            if ($window.Current.Name -eq $title) {
                return $window
            }
        }
        foreach ($window in $windows) {
            if ($window.Current.Name -like "*$title*") {
                return $window
            }
        }
        return $null
    }
    return $windows | Select-Object -First 1
}

function Get-Descendants($root) {
    return $root.FindAll(
        [System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
}

function Find-Element($root, [string]$idSuffix, [string]$name) {
    foreach ($element in (Get-Descendants $root)) {
        if ($idSuffix -and
            $element.Current.AutomationId.EndsWith(
                $idSuffix, [System.StringComparison]::Ordinal)) {
            return $element
        }
        if ($name -and $element.Current.Name -eq $name) {
            return $element
        }
    }
    return $null
}

function Test-TextMatch($value, $text, $regex) {
    if ($null -eq $value) { return $false }
    if ($text -and $value -like "*$text*") { return $true }
    if ($regex) {
        try {
            if ($value -match $regex) { return $true }
        }
        catch {
            throw "invalid regex: $regex"
        }
    }
    return $false
}

function Get-ElementText($element) {
    $value = $element.Current.Name
    if ($value) { return $value }
    try {
        return [string]$element.GetCurrentPattern(
            [System.Windows.Automation.ValuePattern]::Pattern).Current.Value
    }
    catch {
        return ""
    }
}

function Find-AnyElement([int]$processId, $idSuffix, $name, $text, $regex) {
    foreach ($window in (Get-AppWindows $processId)) {
        if ($idSuffix -or $name) {
            $element = Find-Element $window $idSuffix $name
            if ($element) { return $element }
        }
        if ($text -or $regex) {
            foreach ($element in (Get-Descendants $window)) {
                if (Test-TextMatch $element.Current.Name $text $regex) {
                    return $element
                }
            }
        }
    }
    return $null
}

function Find-DialogByButton([int]$processId, [string]$buttonName) {
    $fallback = $null
    foreach ($window in (Get-AppWindows $processId)) {
        $button = Find-Element $window $null $buttonName
        if (-not $button) { continue }
        if ($window.Current.NativeWindowHandle -ne $script:MainWindowHandle) {
            return $window
        }
        $fallback = $window
    }
    return $fallback
}

function Find-Dialog([int]$processId, $title, $text, $regex) {
    foreach ($window in (Get-AppWindows $processId)) {
        $name = $window.Current.Name
        if ($title -and ($name -eq $title -or $name -like "*$title*")) {
            return $window
        }
        if ($text -or $regex) {
            foreach ($element in (Get-Descendants $window)) {
                if (Test-TextMatch $element.Current.Name $text $regex) {
                    return $window
                }
            }
        }
    }
    return $null
}

function Test-ProcessAlive([int]$processId) {
    $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
    if (-not $process) {
        return $false
    }
    if ($script:MainWindowHandle -ne 0 -and
        -not [Win32Smoke]::IsWindow([IntPtr]$script:MainWindowHandle)) {
        return $false
    }
    return $true
}

function Wait-Until([scriptblock]$condition, [int]$timeoutMs,
    [int]$intervalMs, [string]$what, [int]$processId) {
    $deadline = (Get-Date).AddMilliseconds($timeoutMs)
    while ((Get-Date) -lt $deadline) {
        $value = & $condition
        if ($value) { return $value }
        if ($processId -and -not (Test-ProcessAlive $processId)) {
            Fail "process exited while waiting for $what"
        }
        Start-Sleep -Milliseconds $intervalMs
    }
    return $null
}

function Invoke-Element($element) {
    try {
        $element.GetCurrentPattern(
            [System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        return "invoke"
    }
    catch { }
    try {
        $element.GetCurrentPattern(
            [System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
        return "select"
    }
    catch { }
    if ($element.Current.IsOffscreen -or -not $element.Current.IsEnabled) {
        return "unavailable"
    }
    $rect = $element.Current.BoundingRectangle
    [Win32Smoke]::SetCursorPos(
        [int]($rect.X + $rect.Width / 2),
        [int]($rect.Y + $rect.Height / 2)) | Out-Null
    [Win32Smoke]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
    [Win32Smoke]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
    return "mouse"
}

function Invoke-ExpectDialog($step, [int]$index, [string]$label,
    [int]$processId) {
    $timeout = if ($step.timeoutMs) { [int]$step.timeoutMs } else { 10000 }
    $interval = if ($step.intervalMs) { [int]$step.intervalMs } else { 250 }
    $dismiss = [bool]$step.dismiss -or ($step.action -eq "dismiss_dialog")
    $buttonName = $step.button
    if (-not $buttonName -and $dismiss) { $buttonName = "Confirm" }
    $hasSelector = $step.title -or $step.text -or $step.regex
    if (-not $hasSelector -and -not $buttonName) {
        Fail ("step $index ($label): expect_dialog needs title/text/regex " +
            "or a button name")
    }
    $dialog = Wait-Until {
        if ($hasSelector) {
            Find-Dialog $processId $step.title $step.text $step.regex
        }
        else {
            Find-DialogByButton $processId $buttonName
        }
    } $timeout $interval "dialog" $processId
    if (-not $dialog) {
        if ($step.optional) {
            Add-Result $index $label $step.action "SKIP" "dialog not observed"
            Write-Output ("step $index ($label): skipped (no dialog)")
            return
        }
        Fail "step $index ($label): expected dialog not found"
    }
    $dialogName = $dialog.Current.Name
    Write-Output ("step $index ($label): dialog '" + $dialogName + "'")
    if ($buttonName) {
        $button = Find-Element $dialog $null $buttonName
        if (-not $button -and $dismiss) {
            $button = Find-Element $dialog $null "OK"
        }
        if (-not $button -and $dismiss) {
            $button = Find-Element $dialog $null "Cancel"
        }
        if (-not $button) {
            Fail "step $index ($label): dialog button '$buttonName' not found"
        }
        $how = Invoke-Element $button
        if ($how -eq "unavailable") {
            Fail "step $index ($label): dialog button '$buttonName' is unavailable"
        }
        Write-Output ("step $index ($label): dialog button " + $how)
    }
    Add-Result $index $label $step.action "OK" ("dialog: " + $dialogName)
}

$process = Get-TargetProcess
if (-not [Win32Smoke]::SetForegroundWindow($process.MainWindowHandle)) {
    [Console]::Error.WriteLine(
        "warn: could not bring the window to the foreground")
}
Start-Sleep -Milliseconds 500

$window = $null
$deadline = (Get-Date).AddSeconds(10)
while ((Get-Date) -lt $deadline) {
    $window = Get-AppWindow $process.Id $WindowTitle
    if ($window) { break }
    Start-Sleep -Milliseconds 250
}
if (-not $window) {
    Fail "window not found for process $($process.Id)"
}
$script:MainWindow = $window
$script:MainWindowHandle = $window.Current.NativeWindowHandle
Write-Output ("window: " + $window.Current.Name)

try {
    # Assign first, then wrap: in Windows PowerShell 5.1 an inline
    # @(... | ConvertFrom-Json) keeps a JSON array as one element instead of
    # enumerating its steps.
    # -Encoding UTF8 is required: Windows PowerShell 5.1 otherwise decodes a
    # BOM-less UTF-8 steps file with the ANSI code page, corrupting CJK text.
    $parsedSteps = Get-Content -Raw -Encoding UTF8 -Path $Steps | ConvertFrom-Json
    $stepsData = @($parsedSteps)
}
catch {
    Fail "cannot read steps file: $($_.Exception.Message)"
}
if ($stepsData.Count -eq 0) {
    Fail "steps file is empty"
}

$index = 0
foreach ($step in $stepsData) {
    $index += 1
    $label = $step.action
    if ($step.label) { $label = $step.label }
    $retry = if ($step.retry) { [int]$step.retry } else { 1 }
    if ($retry -lt 1) { $retry = 1 }
    $timeoutMs = if ($step.timeoutMs) { [int]$step.timeoutMs } else { 5000 }
    $intervalMs = if ($step.intervalMs) { [int]$step.intervalMs } else { 250 }

    switch ($step.action) {
        "click" {
            $element = $null
            for ($attempt = 0; $attempt -lt $retry -and -not $element; $attempt++) {
                $element = Find-AnyElement $process.Id $step.idSuffix $step.name `
                    $step.text $step.regex
                if (-not $element) { Start-Sleep -Milliseconds 250 }
            }
            if (-not $element) {
                if ($step.optional) {
                    Add-Result $index $label "click" "SKIP" "element not found"
                    Write-Output ("step $index ($label): skipped")
                    continue
                }
                Fail "step $index ($label): element not found"
            }
            $how = Invoke-Element $element
            if ($how -eq "unavailable") {
                Fail "step $index ($label): element is offscreen or disabled"
            }
            Add-Result $index $label "click" "OK" $how
            Write-Output ("step $index ($label): $how")
        }
        "set" {
            $element = Find-AnyElement $process.Id $step.idSuffix $step.name `
                $step.text $step.regex
            if (-not $element) { Fail "step $index ($label): element not found" }
            try {
                $element.GetCurrentPattern(
                    [System.Windows.Automation.ValuePattern]::Pattern
                ).SetValue($step.value)
            }
            catch {
                Fail ("step $index ($label): ValuePattern not supported; " +
                    "use a file dialog or the keys action")
            }
            Add-Result $index $label "set" "OK" "value set"
            Write-Output ("step $index ($label): set")
        }
        "keys" {
            $element = Find-AnyElement $process.Id $step.idSuffix $step.name `
                $step.text $step.regex
            if (-not $element) { Fail "step $index ($label): element not found" }
            try {
                $element.SetFocus()
            }
            catch { }
            [System.Windows.Forms.SendKeys]::SendWait($step.value)
            Add-Result $index $label "keys" "OK" "keys sent"
            Write-Output ("step $index ($label): keys sent")
        }
        "find" {
            $element = $null
            for ($attempt = 0; $attempt -lt $retry -and -not $element; $attempt++) {
                $element = Find-AnyElement $process.Id $step.idSuffix $step.name `
                    $step.text $step.regex
                if (-not $element) { Start-Sleep -Milliseconds $intervalMs }
            }
            if (-not $element) {
                if ($step.optional) {
                    Add-Result $index $label "find" "SKIP" "element not found"
                    Write-Output ("step $index ($label): skipped")
                    continue
                }
                Fail "step $index ($label): element not found"
            }
            $type = $element.Current.ControlType.ProgrammaticName
            Add-Result $index $label "find" "OK" $type
            Write-Output ("step $index ($label): found " + $type)
        }
        "assert" {
            $element = $null
            for ($attempt = 0; $attempt -lt $retry -and -not $element; $attempt++) {
                $element = Find-AnyElement $process.Id $step.idSuffix $step.name `
                    $step.text $step.regex
                if (-not $element) { Start-Sleep -Milliseconds $intervalMs }
            }
            if (-not $element) {
                if ($step.optional) {
                    Add-Result $index $label "assert" "SKIP" "assertion not met"
                    Write-Output ("step $index ($label): skipped")
                    continue
                }
                Fail "step $index ($label): assertion failed"
            }
            if ($element.Current.IsOffscreen -or
                -not $element.Current.IsEnabled) {
                Fail "step $index ($label): element is offscreen or disabled"
            }
            Add-Result $index $label "assert" "OK" "element present"
            Write-Output ("step $index ($label): ok")
        }
        "assert_text" {
            $element = $null
            if ($step.idSuffix -or $step.name) {
                $element = Find-AnyElement $process.Id $step.idSuffix $step.name `
                    $null $null
                if (-not $element) {
                    Fail "step $index ($label): element not found"
                }
                $value = Get-ElementText $element
            }
            else {
                $element = Find-AnyElement $process.Id $null $null `
                    $step.text $step.regex
                if (-not $element) {
                    Fail "step $index ($label): text not found"
                }
                $value = Get-ElementText $element
            }
            if (-not (Test-TextMatch $value $step.text $step.regex)) {
                Fail ("step $index ($label): text mismatch (actual '" +
                    $value + "')")
            }
            Add-Result $index $label "assert_text" "OK" ([string]$value)
            Write-Output ("step $index ($label): text ok")
        }
        "wait_for" {
            $element = Wait-Until {
                Find-AnyElement $process.Id $step.idSuffix $step.name `
                    $step.text $step.regex
            } $timeoutMs $intervalMs "element/text" $process.Id
            if (-not $element) {
                if ($step.optional) {
                    Add-Result $index $label "wait_for" "SKIP" "not observed"
                    Write-Output ("step $index ($label): skipped")
                    continue
                }
                Fail "step $index ($label): timeout waiting for element/text"
            }
            Add-Result $index $label "wait_for" "OK" "observed"
            Write-Output ("step $index ($label): observed")
        }
        "expect_dialog" {
            Invoke-ExpectDialog $step $index $label $process.Id
        }
        "dismiss_dialog" {
            Invoke-ExpectDialog $step $index $label $process.Id
        }
        "toggle" {
            $element = Find-AnyElement $process.Id $step.idSuffix $step.name `
                $step.text $step.regex
            if (-not $element) { Fail "step $index ($label): element not found" }
            $pattern = $null
            try {
                $pattern = $element.GetCurrentPattern(
                    [System.Windows.Automation.TogglePattern]::Pattern)
            }
            catch { }
            if ($pattern) {
                if ($step.state) {
                    $wanted = if ($step.state.ToLower() -eq "on") {
                        [System.Windows.Automation.ToggleState]::On
                    }
                    elseif ($step.state.ToLower() -eq "off") {
                        [System.Windows.Automation.ToggleState]::Off
                    }
                    else {
                        Fail "step $index ($label): state must be on or off"
                    }
                    if ($pattern.Current.ToggleState -ne $wanted) {
                        $pattern.Toggle()
                    }
                }
                else {
                    $pattern.Toggle()
                }
                if ($step.state) {
                    $actual = $pattern.Current.ToggleState
                    if ($actual -ne $wanted) {
                        Fail ("step $index ($label): toggle state " + $actual +
                            ", expected " + $wanted)
                    }
                }
                $state = [string]$pattern.Current.ToggleState
                Add-Result $index $label "toggle" "OK" $state
                Write-Output ("step $index ($label): toggle " + $state)
            }
            else {
                try {
                    $selection = $element.GetCurrentPattern(
                        [System.Windows.Automation.SelectionItemPattern]::Pattern)
                    if ($step.state -and $step.state.ToLower() -eq "on" -and
                        -not $selection.Current.IsSelected) {
                        $selection.Select()
                    }
                    elseif (-not $step.state) {
                        $selection.Select()
                    }
                    if ($step.state) {
                        $wantSelected = $step.state.ToLower() -eq "on"
                        if ($selection.Current.IsSelected -ne $wantSelected) {
                            Fail ("step $index ($label): selection state is " +
                                $selection.Current.IsSelected + ", expected " +
                                $wantSelected)
                        }
                    }
                    Add-Result $index $label "toggle" "OK" "selection"
                    Write-Output ("step $index ($label): selection")
                }
                catch {
                    Fail ("step $index ($label): neither Toggle nor " +
                        "SelectionItem is supported")
                }
            }
        }
        "get_state" {
            $element = Find-AnyElement $process.Id $step.idSuffix $step.name `
                $step.text $step.regex
            if (-not $element) { Fail "step $index ($label): element not found" }
            $state = $null
            try {
                $pattern = $element.GetCurrentPattern(
                    [System.Windows.Automation.TogglePattern]::Pattern)
                $state = [string]$pattern.Current.ToggleState
            }
            catch {
                try {
                    $selection = $element.GetCurrentPattern(
                        [System.Windows.Automation.SelectionItemPattern]::Pattern)
                    $state = if ($selection.Current.IsSelected) { "On" } else { "Off" }
                }
                catch {
                    Fail ("step $index ($label): neither Toggle nor " +
                        "SelectionItem is supported")
                }
            }
            Add-Result $index $label "get_state" "OK" $state
            Write-Output ("step $index ($label): state " + $state)
        }
        "process_alive" {
            if (-not (Test-ProcessAlive $process.Id)) {
                Fail "step $index ($label): process or main window is gone"
            }
            Add-Result $index $label "process_alive" "OK" "alive"
            Write-Output ("step $index ($label): alive")
        }
        "crash_check" {
            if (-not (Test-ProcessAlive $process.Id)) {
                Fail "step $index ($label): process or main window is gone"
            }
            if ($step.dumpDir) {
                $newDumps = @()
                if (Test-Path $step.dumpDir) {
                    $newDumps = @(Get-ChildItem -Path $step.dumpDir -Filter *.dmp `
                        -ErrorAction SilentlyContinue |
                        Where-Object { $_.LastWriteTime -ge $script:StartedAt })
                }
                if ($newDumps.Count -gt 0) {
                    Fail ("step $index ($label): crash dump detected: " +
                        $newDumps[0].FullName)
                }
            }
            Add-Result $index $label "crash_check" "OK" "no crash observed"
            Write-Output ("step $index ($label): no crash")
        }
        "wait" {
            if (-not $step.ms -or [int]$step.ms -le 0) {
                Fail "step $index ($label): ms must be positive"
            }
            Start-Sleep -Milliseconds ([int]$step.ms)
            Add-Result $index $label "wait" "OK" ("waited " + $step.ms + " ms")
            Write-Output ("step $index ($label): waited $($step.ms) ms")
        }
        "screenshot" {
            Save-Screenshot $step.path
            Add-Result $index $label "screenshot" "OK" $step.path
            Write-Output ("step $index ($label): saved $($step.path)")
        }
        "dump" {
            foreach ($element in (Get-Descendants $window)) {
                $id = $element.Current.AutomationId
                $name = $element.Current.Name
                if (-not $id -and -not $name) { continue }
                $rect = $element.Current.BoundingRectangle
                $text = $element.Current.ControlType.ProgrammaticName +
                    " | name='" + $name + "' | id='" + $id + "'" +
                    " | rect=" + [int]$rect.X + "," + [int]$rect.Y + "," +
                    [int]$rect.Width + "," + [int]$rect.Height
                if ($step.filter -and $text -notlike "*$($step.filter)*") {
                    continue
                }
                Write-Output $text
            }
            Add-Result $index $label "dump" "OK" "dumped"
        }
        default {
            Fail "step ${index}: unknown action '$($step.action)'"
        }
    }
}

Write-Report
Write-Output "RESULT: PASS"
exit 0
