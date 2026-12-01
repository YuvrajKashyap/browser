param([Parameter(Mandatory)][int]$BrowserProcessId,
      [Parameter(Mandatory)][string]$ExpectedTitle,
      [Parameter(Mandatory)][ValidateSet("Close", "Home", "Library", "Projects", "Observe")][string]$Action)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "focus_fixture_window.ps1")
Add-Type -AssemblyName System.Windows.Forms,UIAutomationClient,UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class ArchiveWindow {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint id);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
}
"@
$uia = [System.Windows.Automation.AutomationElement]
$owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty, $BrowserProcessId)
function Matches-Title([string]$Title) {
    if ($ExpectedTitle -eq '*') { return $true }
    if ($ExpectedTitle.StartsWith('!')) { return !$Title.StartsWith($ExpectedTitle.Substring(1)) }
    return $Title.StartsWith($ExpectedTitle)
}
$deadline = (Get-Date).AddSeconds(8)
do {
    $handle = [ArchiveWindow]::GetForegroundWindow()
    [uint32]$owner = 0
    [void][ArchiveWindow]::GetWindowThreadProcessId($handle, [ref]$owner)
    $title = [Text.StringBuilder]::new(1024)
    [void][ArchiveWindow]::GetWindowText($handle, $title, $title.Capacity)
    if ($owner -eq $BrowserProcessId -and (Matches-Title $title.ToString())) {
        if ($Action -eq "Observe") { exit 0 }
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
