# SPDX-License-Identifier: GPL-3.0-only
# Exercise the native accelerators only in the dedicated smoke-test window.
param([Parameter(Mandatory)][int]$BrowserProcessId,
      [ValidateSet("First","Second")][string]$ChooseSpace, [switch]$PrivateDesktop)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot "focus_fixture_window.ps1")
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Windows.Forms
. (Join-Path $PSScriptRoot 'private_window_input.ps1')
function Find-TestWindow([string]$Title) {
    foreach ($owned in [BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId)) {
        $window = [System.Windows.Automation.AutomationElement]::FromHandle($owned)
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
    $observed = @([BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId) | ForEach-Object {
        [System.Windows.Automation.AutomationElement]::FromHandle($_).Current.Name }) -join ' | '
    Write-Output "Observed window titles: $observed" | Out-Host
    throw "The synthetic test window did not show '$Title'."
}
if ($ChooseSpace) {
    $prior = if ($ChooseSpace -eq 'Second') { 'Pin home' } else { 'Other space' }
    $window = Wait-TestWindow $prior
    $name = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::NameProperty,$ChooseSpace)
    $type = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::Button)
    $chip = $window.FindFirst([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.AndCondition]::new($name,$type))
    if (!$chip) { throw "Fixture has no '$ChooseSpace' Space button" }
    $chip.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    return
}
$testWindow = Wait-TestWindow 'Pin home'
$handle = [IntPtr]$testWindow.Current.NativeWindowHandle
$original = [BrowsrSmokeWindow]::GetForegroundWindow()
try {
    if (!$PrivateDesktop -and [BrowsrSmokeWindow]::GetForegroundWindow() -ne $handle) {
        [void][BrowsrFixtureFocus]::Select($handle, $BrowserProcessId)
        Start-Sleep -Milliseconds 300
    }
    foreach ($step in @(
        @{ Keys = '%2'; VK = 0x32; Title = 'Other space' },
        @{ Keys = '^%{RIGHT}'; VK = 0x27; Title = 'Pin home' },
        @{ Keys = '^%{LEFT}'; VK = 0x25; Title = 'Other space' },
        @{ Keys = '%1'; VK = 0x31; Title = 'Pin home' }
    )) {
        if (!$PrivateDesktop -and [BrowsrSmokeWindow]::GetForegroundWindow() -ne $handle) {
            throw 'Keyboard check stopped because focus left the synthetic window.'
        }
        Write-Output "Checking $($step.Keys) -> $($step.Title)"
        if ($PrivateDesktop) {
            [BrowsrSmokeWindow]::SendPrivateKey($handle, $BrowserProcessId, $step.VK, $step.Keys.StartsWith('^'))
        } else {
            [System.Windows.Forms.SendKeys]::SendWait($step.Keys)
        }
        $result = Wait-TestWindow $step.Title
        if ([IntPtr]$result.Current.NativeWindowHandle -ne $handle) {
            throw 'Switching Spaces changed the active test window.'
        }
    }
    Write-Output 'PASS Alt+number and Ctrl+Alt+arrow wrap in both directions'
} finally {
    if (!$PrivateDesktop -and $original -ne $handle -and [BrowsrSmokeWindow]::GetForegroundWindow() -eq $handle) {
        [void][BrowsrSmokeWindow]::SetForegroundWindow($original)
    }
}
