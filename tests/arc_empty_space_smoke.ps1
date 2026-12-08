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
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
 [StructLayout(LayoutKind.Sequential)] public struct Point { public int X; public int Y; }
 [DllImport("user32.dll")] public static extern bool GetCursorPos(out Point p);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Point p);
 [DllImport("user32.dll")] public static extern void mouse_event(uint flags,uint dx,uint dy,uint data,UIntPtr extra);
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
function Find-HomeAction {
    $owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty,$process.Id)
    foreach ($win in $uia::RootElement.FindAll($scope::Children,$owned)) {
        foreach ($element in $win.FindAll($scope::Descendants,[Windows.Automation.Condition]::TrueCondition)) {
            if (!$element.Current.IsOffscreen -and $element.Current.Name -like 'Open Browsr Home*') { return $true }
        }
    }
    return $false
}
function Get-FixturePalette {
    $name = New-Object System.Windows.Automation.PropertyCondition($uia::NameProperty,'Command bar')
    $main = $uia::FromHandle($handle)
    $panel = $main.FindFirst($scope::Descendants,$name)
    if ($panel -and !$panel.Current.IsOffscreen) { return $panel }
    $owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty,$process.Id)
    foreach ($window in $uia::RootElement.FindAll($scope::Children,$owned)) {
        $panel = $window.FindFirst($scope::Subtree,$name)
        if ($panel -and !$panel.Current.IsOffscreen) { return $panel }
    }
}
function Get-PaletteRows {
    $panel = Get-FixturePalette
    if (!$panel) { return }
    $buttons = New-Object System.Windows.Automation.PropertyCondition($uia::ControlTypeProperty,
        [Windows.Automation.ControlType]::Button)
    $panel.FindAll($scope::Descendants,$buttons) | Sort-Object { $_.Current.BoundingRectangle.Top }
}
function Assert-HomeFooter([int]$ExpectedRows) {
    Wait-For { Get-FixturePalette } 'visible command bar for homepage suggestion' | Out-Null
    $panel = Get-FixturePalette
    if (!$panel) { throw 'Command bar closed before checking its Home footer.' }
    $panelId = $panel.GetRuntimeId() -join ':'
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $stableSince = $null
    $lastNames = ''
    do {
        if ($process.HasExited) { throw 'Fixture exited while checking the Home footer.' }
        try {
            $currentPanel = Get-FixturePalette
            if (!$currentPanel -or ($currentPanel.GetRuntimeId() -join ':') -ne $panelId) {
                throw 'Command bar closed or changed while checking its Home footer.'
            }
            $rows = @(Get-PaletteRows)
            $lastNames = ($rows | ForEach-Object { $_.Current.Name }) -join ', '
            $valid = $rows.Count -eq $ExpectedRows -and !$rows[-1].Current.IsOffscreen -and
                $rows[-1].Current.Name -match '^Browsr Home.+Open$' -and
                @($rows | Where-Object { $_.Current.Name -like 'Browsr Home*' }).Count -eq 1
            if ($valid) {
                if ($null -eq $stableSince) { $stableSince = $timer.ElapsedMilliseconds }
                if (($timer.ElapsedMilliseconds - $stableSince) -ge 350) { return $rows[-1] }
            } else { $stableSince = $null }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            # History can rebuild descendants; reacquire them on the same popup.
            $stableSince = $null
        }
        Start-Sleep -Milliseconds 100
    } while ($timer.Elapsed.TotalSeconds -lt 25)
    throw "Incorrect Home footer after history lookup: $lastNames"
}
function Click-HomeFooter($Footer) {
    $bounds = $Footer.Current.BoundingRectangle
    $saved = New-Object EmptySpaceWindow+Point
    [void][EmptySpaceWindow]::GetCursorPos([ref]$saved)
    $target = New-Object EmptySpaceWindow+Point
    $target.X = [int]($bounds.Left + $bounds.Width / 2)
    $target.Y = [int]($bounds.Top + $bounds.Height / 2)
    [uint32]$owner = 0
    [void][EmptySpaceWindow]::GetWindowThreadProcessId([EmptySpaceWindow]::WindowFromPoint($target),[ref]$owner)
    if ($owner -ne $process.Id) { throw 'The fixture Home row is obscured.' }
    try {
        [void][EmptySpaceWindow]::SetCursorPos($target.X,$target.Y)
        [EmptySpaceWindow]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
        [EmptySpaceWindow]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
    } finally { [void][EmptySpaceWindow]::SetCursorPos($saved.X,$saved.Y) }
}
function Wait-Home {
    Wait-For { $process.Refresh(); $process.MainWindowTitle.StartsWith('Empty Space fixture home') -and
        @(Get-TabRows | Where-Object { $_ -like 'Empty Space fixture home*' }).Count -eq 1 } 'first Space and its visible row'
}
function Wait-Empty {
    Wait-For { $process.Refresh(); !$process.MainWindowTitle.StartsWith('Empty Space fixture home') -and
        @(Get-Pages | Where-Object url -eq $surface).Count -eq 1 -and @(Get-TabRows).Count -eq 0 } 'empty Space without a sidebar tab'
}
$previousDpi = [EmptySpaceWindow]::SetThreadDpiAwarenessContext([IntPtr](-4))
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
    Send-FixtureKeys '^l'
    Wait-For { Get-FixturePalette } 'Ctrl+L opening the command bar'
    Send-FixtureKeys '^a{BACKSPACE}'
    $footer = Assert-HomeFooter 2
    Send-FixtureKeys '{ESC}'
    Wait-Home
    $freshCount = @(Get-Pages).Count
    Send-FixtureKeys '^t'
    $footer = Assert-HomeFooter 2
    Click-HomeFooter $footer
    Wait-For { @(Get-Pages).Count -eq $freshCount + 1 -and
        @(Get-Pages | Where-Object { $_.url -match '^chrome://(newtab|new-tab-page|new-tab-page-third-party)/([?#].*)?$' }).Count -eq 1 } 'fresh Home from the clicked footer'
    Send-FixtureKeys '^w'
    Wait-Home
    Wait-For { @(Get-Pages).Count -eq $freshCount } 'fresh Home closed'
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
    Send-FixtureKeys 'Meadow'
    Wait-For { Find-HomeAction } 'Meadow command result'
    Send-FixtureKeys '{ENTER}'
    Wait-For { @(Get-Pages).Count -eq $count + 1 -and @(Get-TabRows).Count -eq 1 -and
        @(Get-Pages | Where-Object { $_.url -match '^chrome://(newtab|new-tab-page|new-tab-page-third-party)/([?#].*)?$' }).Count -eq 1 } 'explicit home page with exactly one sidebar entry'
    Send-FixtureKeys '%1'
    Wait-Home
    Send-FixtureKeys '%2'
    Wait-For { @(Get-TabRows | Where-Object { $_ -like 'New Tab*' }).Count -eq 1 } 'selected home tab after revisiting its Space'
    Send-FixtureKeys '^t'
    Send-FixtureKeys '{TAB}Home'
    Wait-For { Find-HomeAction } 'Home in the command list'
    Send-FixtureKeys '{ENTER}'
    Wait-For { @(Get-TabRows).Count -eq 2 } 'second Home created by the command list'
    Send-FixtureKeys '%f'
    # Menu positions change with enabled features. Find the named submenu.
    Wait-For { $uia::FocusedElement.Current.ProcessId -eq $process.Id -and
        $uia::FocusedElement.Current.ControlType -eq [Windows.Automation.ControlType]::MenuItem } 'application menu focus'
    Send-FixtureKeys '{HOME}'
    for ($i = 0; $i -lt 24 -and $uia::FocusedElement.Current.Name -notmatch '^Tabs\b'; $i++) {
        Send-FixtureKeys '{DOWN}'
    }
    if ($uia::FocusedElement.Current.Name -notmatch '^Tabs\b') { throw 'Missing Tabs submenu' }
    Send-FixtureKeys '{RIGHT}'
    Wait-For { Find-HomeAction } 'Tabs menu Home action'
    Send-FixtureKeys '{ENTER}'
    Wait-For { @(Get-TabRows).Count -eq 3 -and
        @(Get-Pages | Where-Object { $_.url -match '^chrome://(newtab|new-tab-page|new-tab-page-third-party)/([?#].*)?$' }).Count -eq 3 } 'three independent Home tabs'
    $prior = @(Get-Pages).Count
    Send-FixtureKeys '^t'
    $footer = Assert-HomeFooter 5
    # The active suggestion stays first, so Up wraps to Home.
    Send-FixtureKeys '{UP}{ENTER}'
    Wait-For { @(Get-Pages).Count -eq $prior + 1 -and @(Get-TabRows).Count -eq 4 } 'one new tab from the keyboard footer'
    Send-FixtureKeys '^t'
    $footer = Assert-HomeFooter 5
    Click-HomeFooter $footer
    Wait-For { @(Get-Pages).Count -eq $prior + 2 -and @(Get-TabRows).Count -eq 5 -and
        @(Get-Pages | Where-Object { $_.url -match '^chrome://(newtab|new-tab-page|new-tab-page-third-party)/([?#].*)?$' }).Count -eq 5 } 'one new home tab from the clicked footer'
    # Home uses the same centered editor when its compact address is clicked.
    $window = $uia::FromHandle($handle)
    $edits = New-Object System.Windows.Automation.PropertyCondition($uia::ControlTypeProperty,
        [Windows.Automation.ControlType]::Edit)
    $windowBounds = $window.Current.BoundingRectangle
    $address = $window.FindAll($scope::Descendants, $edits) | Where-Object {
        !$_.Current.IsOffscreen -and $_.Current.BoundingRectangle.Top -lt ($windowBounds.Top + 60) -and
            $_.Current.BoundingRectangle.Width -gt 40
    } | Select-Object -First 1
    if (!$address) { throw 'Home compact address field was not found.' }
    $bounds = $address.Current.BoundingRectangle
    if (![BrowsrFixtureFocus]::Select($handle, $process.Id)) { throw 'Could not focus Home fixture.' }
    [void][EmptySpaceWindow]::SetCursorPos([int](($bounds.Left + $bounds.Right) / 2),
                                          [int](($bounds.Top + $bounds.Bottom) / 2))
    [EmptySpaceWindow]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
    [EmptySpaceWindow]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
    Wait-For { Get-FixturePalette } 'centered editor after clicking Home address'
    Send-FixtureKeys '{ESC}'
    Write-Output 'PASS Home address click opens centered editor'
    Write-Output 'PASS home footer in a fresh cleared Ctrl+L and populated Ctrl+T by keyboard and mouse'
    Write-Output 'PASS empty Space and Ctrl+T dismissal, Meadow search, Home command, and Tabs menu fresh Home tabs'
} finally {
    if ($process -and !$process.HasExited) {
        [void]$process.CloseMainWindow()
        if (!$process.WaitForExit(12000)) {
            try { $process.Kill() }
            catch { if (!$process.HasExited) { Write-Warning "Fixture cleanup failed: $_" } }
            [void]$process.WaitForExit(3000)
        }
    }
    if ($previousDpi -ne [IntPtr]::Zero) { [void][EmptySpaceWindow]::SetThreadDpiAwarenessContext($previousDpi) }
    if ($previous -ne [IntPtr]::Zero) { [void][EmptySpaceWindow]::SetForegroundWindow($previous) }
}
