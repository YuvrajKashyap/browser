# SPDX-License-Identifier: GPL-3.0-only
# Run on an unlocked desktop with Node 22+ and a built Browsr executable.
param([Parameter(Mandatory)][string]$Executable, [string]$Scratch = $env:TEMP)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot "focus_fixture_window.ps1")
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class EmptySpaceWindow {
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
}
"@
$root = New-Item -ItemType Directory (Join-Path $Scratch ('browsr-empty-' + [guid]::NewGuid()))
$page = Join-Path $root.FullName 'home.html'
Set-Content -LiteralPath $page -Value '<title>Empty Space fixture home</title>'
$profile = Join-Path $root.FullName 'profile'
$surface = 'chrome://new-tab-page/browsr-empty.html'
$uia = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]
$tabType = New-Object System.Windows.Automation.PropertyCondition($uia::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::TabItem)
function Wait-For([scriptblock]$Check, [string]$Label) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        if ($process.HasExited) { throw "Fixture exited while checking $Label" }
        if (& $Check) { return }
        Start-Sleep -Milliseconds 150
    } while ($timer.Elapsed.TotalSeconds -lt 25)
    throw "Timed out checking $Label"
}
function Get-TabRows {
    $window = $uia::FromHandle($handle)
    foreach ($row in $window.FindAll($scope::Descendants, $tabType)) {
        if (!$row.Current.IsOffscreen -and $row.Current.BoundingRectangle.Height -gt 0) { $row.Current.Name }
    }
}
function Get-Pages {
    Invoke-RestMethod "http://127.0.0.1:$port/json/list" -TimeoutSec 3 | ForEach-Object { $_ } | Where-Object type -eq page
}
function Send-FixtureKeys([string]$Keys) {
    [uint32]$owner = 0
    [void][EmptySpaceWindow]::GetWindowThreadProcessId([EmptySpaceWindow]::GetForegroundWindow(), [ref]$owner)
    if ($owner -ne $process.Id -and ![BrowsrFixtureFocus]::Select($handle, $process.Id)) {
        throw 'Input stopped because focus left the fixture.'
    }
    [System.Windows.Forms.SendKeys]::SendWait($Keys)
}
function Test-BlankPage {
    $target = @(Get-Pages | Where-Object url -eq $surface)
    if ($target.Count -ne 1) { throw 'Expected one empty Space backing page.' }
    node (Join-Path $PSScriptRoot 'arc_empty_space_page.mjs') $target[0].webSocketDebuggerUrl
    if ($LASTEXITCODE -ne 0) { throw 'The renderer blank-page check failed.' }
    return $target[0].id
}
function Wait-Home {
    Wait-For { $process.Refresh(); $process.MainWindowTitle.StartsWith('Empty Space fixture home') -and
        @(Get-TabRows | Where-Object { $_ -like 'Empty Space fixture home*' }).Count -eq 1 } 'first Space and its visible row'
}
function Wait-Empty {
    Wait-For { $process.Refresh(); !$process.MainWindowTitle.StartsWith('Empty Space fixture home') -and
        @(Get-Pages | Where-Object url -eq $surface).Count -eq 1 -and @(Get-TabRows).Count -eq 0 } 'empty Space without a sidebar tab'
}
$previous = [EmptySpaceWindow]::GetForegroundWindow()
$process = $null
try {
    $process = Start-Process -PassThru -FilePath (Resolve-Path $Executable).Path -ArgumentList @(
        "--user-data-dir=`"$profile`"", '--remote-debugging-port=0', '--new-window', '--no-first-run',
        '--no-default-browser-check', '--force-renderer-accessibility', '--lang=en-US',
        '--enable-features=SteddingArcStyleWindow:extra_spaces/1', ([uri]$page).AbsoluteUri)
    Wait-For { $process.Refresh(); $process.MainWindowHandle -and $process.MainWindowTitle.StartsWith('Empty Space fixture home') } 'test window'
    $handle = $process.MainWindowHandle
    $port = [int](Get-Content -LiteralPath (Join-Path $profile 'DevToolsActivePort'))[0]
    [void][BrowsrFixtureFocus]::Select($handle, $process.Id)
    Wait-Home
    Send-FixtureKeys '%2'
    Wait-Empty
    $first = @(Test-BlankPage)[-1]
    $count = @(Get-Pages).Count
    Send-FixtureKeys '%1'
    Wait-Home
    Send-FixtureKeys '%2'
    Wait-Empty
    if ((@(Test-BlankPage)[-1]) -ne $first -or @(Get-Pages).Count -ne $count) {
        throw 'Returning to the empty Space created another backing page.'
    }
    Send-FixtureKeys '^t'
    Wait-For { $focus = $uia::FocusedElement
        $focus -and $focus.Current.ProcessId -eq $process.Id -and
        $focus.Current.ControlType -eq [System.Windows.Automation.ControlType]::Edit } 'focused command-bar input'
    Send-FixtureKeys '{ESC}'
    Wait-Empty
    if (@(Get-Pages).Count -ne $count) { throw 'Dismissing Ctrl+T created a tab.' }
    Send-FixtureKeys '^t'
    Wait-For { $focus = $uia::FocusedElement
        $focus -and $focus.Current.ProcessId -eq $process.Id -and
        $focus.Current.ControlType -eq [System.Windows.Automation.ControlType]::Edit } 'second command-bar input'
    Send-FixtureKeys 'chrome://newtab/'
    Send-FixtureKeys '{ENTER}'
    Wait-For { @(Get-Pages).Count -eq $count + 1 -and @(Get-TabRows).Count -eq 1 -and
        @(Get-Pages | Where-Object { $_.url -match '^chrome://(newtab|new-tab-page|new-tab-page-third-party)/([?#].*)?$' }).Count -eq 1 } 'explicit home page with exactly one sidebar entry'
    Send-FixtureKeys '%1'
    Wait-Home
    Send-FixtureKeys '%2'
    Wait-For { @(Get-TabRows | Where-Object { $_ -like 'New Tab*' }).Count -eq 1 } 'selected home tab after revisiting its Space'
    Write-Output 'PASS empty Space color, contents, hidden backing, revisit, command-bar cancel and explicit home'
} finally {
    if ($process -and !$process.HasExited) {
        [void]$process.CloseMainWindow()
        if (!$process.WaitForExit(12000)) { $process.Kill(); $process.WaitForExit() }
    }
    if ($previous -ne [IntPtr]::Zero) { [void][EmptySpaceWindow]::SetForegroundWindow($previous) }
}
