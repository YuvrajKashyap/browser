param([Parameter(Mandatory)][int]$BrowserProcessId,
      [Parameter(Mandatory)][string]$ExpectedTitle,
      [Parameter(Mandatory)][ValidateSet("Close", "Home", "Library", "Projects", "Observe")][string]$Action)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Windows.Forms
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
$deadline = (Get-Date).AddSeconds(6)
do {
    $handle = [ArchiveWindow]::GetForegroundWindow()
    [uint32]$owner = 0
    [void][ArchiveWindow]::GetWindowThreadProcessId($handle, [ref]$owner)
    $title = [Text.StringBuilder]::new(1024)
    [void][ArchiveWindow]::GetWindowText($handle, $title, $title.Capacity)
    if ($owner -eq $BrowserProcessId -and ($ExpectedTitle -eq "*" -or $title.ToString().StartsWith($ExpectedTitle))) {
        if ($Action -eq "Observe") { exit 0 }
        $keys = @{Close="^w";Home="%1";Library="^+o";Projects="%2"}
        [System.Windows.Forms.SendKeys]::SendWait($keys[$Action])
        exit 0
    }
    Start-Sleep -Milliseconds 100
} while ((Get-Date) -lt $deadline)
throw "The expected synthetic browser window did not have focus."
