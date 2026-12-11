# Generic Windows UI Automation smoke driver.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File uia_smoke.ps1 `
#       -ProcessName MyApp -Steps steps.json
#
# Steps file: a JSON array. Supported actions:
#   {"action":"set","idSuffix":"edtUserName","value":"YOUR_USER"}
#   {"action":"click","idSuffix":"btnLogin"}
#   {"action":"click","name":"Import"}
#   {"action":"find","idSuffix":"mainTable"}
#   {"action":"assert","idSuffix":"mainTable"}
#   {"action":"wait","ms":1000}
#   {"action":"screenshot","path":"smoke.png"}
#   {"action":"dump","filter":"transfer"}
#
# Exit code 0 means every step succeeded; 1 means a step failed.

param(
    [Parameter(Mandatory = $true)][string]$Steps,
    [string]$ProcessName = "",
    [string]$WindowTitle = ""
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

function Fail([string]$message) {
    [Console]::Error.WriteLine("FAIL " + $message)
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

function Get-AppWindow([int]$processId, [string]$title) {
    $root = [System.Windows.Automation.AutomationElement]::RootElement
    $condition = New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ProcessIdProperty,
        $processId)
    $windows = $root.FindAll(
        [System.Windows.Automation.TreeScope]::Children, $condition)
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

function Get-Descendants($window) {
    return $window.FindAll(
        [System.Windows.Automation.TreeScope]::Descendants,
        [System.Windows.Automation.Condition]::TrueCondition)
}

function Find-Element($window, [string]$idSuffix, [string]$name) {
    foreach ($element in (Get-Descendants $window)) {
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

function Save-Screenshot([string]$path) {
    $full = [System.IO.Path]::GetFullPath($path)
    if (-not $full.ToLower().EndsWith(".png")) {
        Fail "screenshot path must end with .png: $path"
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
Write-Output ("window: " + $window.Current.Name)

try {
    $stepsData = @(Get-Content -Raw -Path $Steps | ConvertFrom-Json)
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
    switch ($step.action) {
        "click" {
            $element = Find-Element $window $step.idSuffix $step.name
            if (-not $element) { Fail "step $index ($label): element not found" }
            $how = Invoke-Element $element
            if ($how -eq "unavailable") {
                Fail "step $index ($label): element is offscreen or disabled"
            }
            Write-Output ("step $index ($label): $how")
        }
        "set" {
            $element = Find-Element $window $step.idSuffix $step.name
            if (-not $element) { Fail "step $index ($label): element not found" }
            try {
                $element.GetCurrentPattern(
                    [System.Windows.Automation.ValuePattern]::Pattern
                ).SetValue($step.value)
            }
            catch {
                Fail "step $index ($label): ValuePattern not supported"
            }
            Write-Output ("step $index ($label): set")
        }
        "find" {
            $element = Find-Element $window $step.idSuffix $step.name
            if (-not $element) { Fail "step $index ($label): element not found" }
            Write-Output ("step $index ($label): found " +
                $element.Current.ControlType.ProgrammaticName)
        }
        "assert" {
            $element = Find-Element $window $step.idSuffix $step.name
            if (-not $element) { Fail "step $index ($label): assertion failed" }
            if ($element.Current.IsOffscreen -or
                -not $element.Current.IsEnabled) {
                Fail "step $index ($label): element is offscreen or disabled"
            }
            Write-Output ("step $index ($label): ok")
        }
        "wait" {
            if (-not $step.ms -or [int]$step.ms -le 0) {
                Fail "step $index ($label): ms must be positive"
            }
            Start-Sleep -Milliseconds ([int]$step.ms)
            Write-Output ("step $index ($label): waited $($step.ms) ms")
        }
        "screenshot" {
            Save-Screenshot $step.path
            Write-Output ("step $index ($label): saved $($step.path)")
        }
        "dump" {
            foreach ($element in (Get-Descendants $window)) {
                $id = $element.Current.AutomationId
                $name = $element.Current.Name
                if (-not $id -and -not $name) { continue }
                $text = $element.Current.ControlType.ProgrammaticName +
                    " | name='" + $name + "' | id='" + $id + "'"
                if ($step.filter -and $text -notlike "*$($step.filter)*") {
                    continue
                }
                Write-Output $text
            }
        }
        default {
            Fail "step ${index}: unknown action '$($step.action)'"
        }
    }
}

Write-Output "RESULT: PASS"
exit 0
