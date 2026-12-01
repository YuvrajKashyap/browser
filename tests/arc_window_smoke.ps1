# SPDX-License-Identifier: GPL-3.0-only
# Exercise the native accelerators only in the dedicated smoke-test window.
param([Parameter(Mandatory)][int]$BrowserProcessId)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot "focus_fixture_window.ps1")
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BrowsrSmokeWindow {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr handle);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}
"@
$desktop = [System.Windows.Automation.AutomationElement]::RootElement
$byProcess = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ProcessIdProperty, $BrowserProcessId)
function Find-TestWindow([string]$Title) {
    $windows = $desktop.FindAll([System.Windows.Automation.TreeScope]::Children, $byProcess)
    foreach ($window in $windows) {
        if ($window.Current.Name.StartsWith($Title, [StringComparison]::Ordinal)) { return $window }
    }
}
function Wait-TestWindow([string]$Title) {
    $deadline = (Get-Date).AddSeconds(12)
    do {
        $window = Find-TestWindow $Title
        if ($window) { return $window }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $deadline)
    $observed = @($desktop.FindAll([System.Windows.Automation.TreeScope]::Children, $byProcess) |
        ForEach-Object { $_.Current.Name }) -join ' | '
    Write-Output "Observed window titles: $observed" | Out-Host
    throw "The synthetic test window did not show '$Title'."
}
$testWindow = Wait-TestWindow 'Pin home'
$handle = [IntPtr]$testWindow.Current.NativeWindowHandle
$original = [BrowsrSmokeWindow]::GetForegroundWindow()
try {
    if ([BrowsrSmokeWindow]::GetForegroundWindow() -ne $handle) {
        [void][BrowsrFixtureFocus]::Select($handle, $BrowserProcessId)
        Start-Sleep -Milliseconds 300
    }
    foreach ($step in @(
        @{ Keys = '%2'; Title = 'Other space' },
        @{ Keys = '^%{RIGHT}'; Title = 'Pin home' },
        @{ Keys = '^%{LEFT}'; Title = 'Other space' },
        @{ Keys = '%1'; Title = 'Pin home' }
    )) {
        if ([BrowsrSmokeWindow]::GetForegroundWindow() -ne $handle) {
            throw 'Keyboard check stopped because focus left the synthetic window.'
        }
        Write-Output "Checking $($step.Keys) -> $($step.Title)"
        [System.Windows.Forms.SendKeys]::SendWait($step.Keys)
        $result = Wait-TestWindow $step.Title
        if ([IntPtr]$result.Current.NativeWindowHandle -ne $handle) {
            throw 'Switching Spaces changed the active test window.'
        }
    }
    Write-Output 'PASS Alt+number and Ctrl+Alt+arrow wrap in both directions'
} finally {
    if ($original -ne $handle -and [BrowsrSmokeWindow]::GetForegroundWindow() -eq $handle) {
        [void][BrowsrSmokeWindow]::SetForegroundWindow($original)
    }
}
