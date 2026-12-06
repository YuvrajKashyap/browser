param([Parameter(Mandatory)][int]$BrowserProcessId,
      [Parameter(Mandatory)][ValidateSet("Dismiss", "Promote", "Split")][string]$Action)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "focus_fixture_window.ps1")
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class PeekSmokeFocus {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
}
"@
$uia = [System.Windows.Automation.AutomationElement]
$owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty, $BrowserProcessId)
$buttonName = if ($Action -eq "Split") { "Open in split" } else { "Open in tab" }
$label = New-Object System.Windows.Automation.PropertyCondition($uia::NameProperty, $buttonName)
$deadline = (Get-Date).AddSeconds(12)
do {
    foreach ($window in $uia::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $owned)) {
        $button = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $label)
        if (-not $button) { continue }
        if ($Action -eq "Dismiss" -and $env:BROWSR_PRIVATE_FIXTURE -eq "1") {
            # SendKeys targets the active input desktop. On the never-activated
            # fixture desktop, invoke the named close control through UIA.
            $closeLabel = New-Object System.Windows.Automation.PropertyCondition($uia::NameProperty, "Close Peek")
            $closeButton = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $closeLabel)
            if (-not $closeButton) { continue }
            $closeButton.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
            exit 0
        }
        if ($Action -in "Promote","Split") {
            $button.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        } else {
            [uint32]$owner = 0
            [void][PeekSmokeFocus]::GetWindowThreadProcessId([PeekSmokeFocus]::GetForegroundWindow(), [ref]$owner)
            if ($owner -ne $BrowserProcessId) {
                [void][BrowsrFixtureFocus]::Select([IntPtr]$window.Current.NativeWindowHandle, $BrowserProcessId)
                Start-Sleep -Milliseconds 120
                continue
            }
            [System.Windows.Forms.SendKeys]::SendWait("{ESC}")
        }
        exit 0
    }
    Start-Sleep -Milliseconds 150
} while ((Get-Date) -lt $deadline)
throw "The test window did not show the native Peek promotion button."
