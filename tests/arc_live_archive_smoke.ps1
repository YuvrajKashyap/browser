param([Parameter(Mandatory)][int]$BrowserProcessId,
      [Parameter(Mandatory)][string]$ExpectedTitle,
      [Parameter(Mandatory)][ValidateSet("Close", "Home", "Library", "Projects", "Observe")][string]$Action,
      [switch]$PrivateKeys)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "focus_fixture_window.ps1")
Add-Type -AssemblyName System.Windows.Forms,UIAutomationClient,UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class ArchiveWindow {
  [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr ctx);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint id);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
}
"@
[void][ArchiveWindow]::SetThreadDpiAwarenessContext([IntPtr](-4))
$uia = [System.Windows.Automation.AutomationElement]
$owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty, $BrowserProcessId)
function Matches-Title([string]$Title) {
    if ($ExpectedTitle -eq '*') { return $true }
    if ($ExpectedTitle.StartsWith('!')) { return !$Title.StartsWith($ExpectedTitle.Substring(1)) }
    return $Title.StartsWith($ExpectedTitle)
}
$deadline = (Get-Date).AddSeconds(8)
if ($PrivateKeys) {
    . (Join-Path $PSScriptRoot 'private_window_input.ps1')
    do {
        foreach ($windowHandle in [BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId)) {
            $name = $uia::FromHandle($windowHandle).Current.Name
            if ($name -notlike '* - Browsr' -and $name -ne 'Browsr') {continue}
            if (!(Matches-Title $name)) {continue}
            if ($Action -eq 'Observe') {return}
            $vk = @{Close=0x57;Home=0x31;Library=0x4F;Projects=0x32}[$Action]
            foreach ($down in @($true,$false)) {
                [BrowsrSmokeWindow]::Dispatch($windowHandle,$BrowserProcessId,$vk,$down,
                    ($Action -in 'Home','Projects'),($Action -in 'Close','Library'),($Action -eq 'Library'))
            }
            return
        }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $deadline)
    throw "Private archive fixture did not show $ExpectedTitle."
}
do {
    $handle = [ArchiveWindow]::GetForegroundWindow()
    [uint32]$owner = 0
    [void][ArchiveWindow]::GetWindowThreadProcessId($handle, [ref]$owner)
    $title = [Text.StringBuilder]::new(1024)
    [void][ArchiveWindow]::GetWindowText($handle, $title, $title.Capacity)
    if ($owner -eq $BrowserProcessId -and (Matches-Title $title.ToString())) {
        if ($Action -eq "Observe") { exit 0 }
        if ($Action -eq "Close") {
            # Exercise sidebar hover across the active-tab/Space layout change.
            $surface = $uia::FromHandle($handle)
            $button = [Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty,
                [Windows.Automation.ControlType]::Button)
            foreach ($name in "Home", "Projects") {
                $named = [Windows.Automation.PropertyCondition]::new($uia::NameProperty,$name)
                $chip = $surface.FindFirst([Windows.Automation.TreeScope]::Descendants,
                    [Windows.Automation.AndCondition]::new($button,$named))
                if (!$chip -or $chip.Current.IsOffscreen) { throw "Missing visible fixture Space chip $name" }
                $rect = $chip.Current.BoundingRectangle
                if (!$rect.Width -or !$rect.Height) { throw "Empty bounds for fixture Space chip $name" }
                [void][ArchiveWindow]::SetCursorPos([int]($rect.X + $rect.Width/2), [int]($rect.Y + $rect.Height/2))
                Start-Sleep -Milliseconds 150
            }
            if ([ArchiveWindow]::GetForegroundWindow() -ne $handle) { throw 'Fixture lost focus during Space chip hover' }
        }
        $keys = @{Close="^w";Home="%1";Library="^+o";Projects="%2"}
        [System.Windows.Forms.SendKeys]::SendWait($keys[$Action])
        Start-Sleep -Milliseconds 200
        exit 0
    }
    foreach ($window in $uia::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $owned)) {
        if (Matches-Title $window.Current.Name) {
            [void][BrowsrFixtureFocus]::Select([IntPtr]$window.Current.NativeWindowHandle, $BrowserProcessId)
            break
        }
    }
    Start-Sleep -Milliseconds 100
} while ((Get-Date) -lt $deadline)
throw "The expected synthetic browser window did not have focus."
