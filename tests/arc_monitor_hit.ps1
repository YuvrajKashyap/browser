# Verify controls belong to the disposable foreground window on one display.
param([Parameter(Mandatory)][int]$BrowserProcessId)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,WindowsBase
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BrowsrMonitorHit {
 [StructLayout(LayoutKind.Sequential)] public struct Point { public int x,y; }
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr v);
 [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Point p);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")] public static extern bool GetCursorPos(out Point p);
 [DllImport("user32.dll")] public static extern void mouse_event(uint f,uint x,uint y,uint data,UIntPtr extra);
 [DllImport("user32.dll")] public static extern IntPtr GetAncestor(IntPtr h, uint flags);
}
"@
[BrowsrMonitorHit]::SetThreadDpiAwarenessContext([IntPtr](-4))|Out-Null
$handle=(Get-Process -Id $BrowserProcessId).MainWindowHandle
if(![BrowsrFixtureFocus]::Select($handle,$BrowserProcessId)){throw 'Fixture is not in foreground'}
$window=[System.Windows.Automation.AutomationElement]::FromHandle($handle)
$owned=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ProcessIdProperty,$BrowserProcessId)
function Find-Control([string]$pattern) {
 $end=(Get-Date).AddSeconds(5)
 do {
   foreach ($surface in [System.Windows.Automation.AutomationElement]::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children,$owned)) {
     $nodes=$surface.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)
     $control=$nodes | Where-Object { !$_.Current.IsOffscreen -and $_.Current.Name -match $pattern } | Select-Object -First 1
     if($control){return $control}
   }
   Start-Sleep -Milliseconds 100
 } while ((Get-Date) -lt $end)
 throw "Missing control: $pattern"
}
function Click-Control([string]$pattern) {
 $control=Find-Control $pattern
 $box=$control.Current.BoundingRectangle
 $point=New-Object BrowsrMonitorHit+Point
 $point.x=[int]$box.X+[int]($box.Width/2)
 $point.y=[int]$box.Y+[int]($box.Height/2)
 if([BrowsrMonitorHit]::GetAncestor([BrowsrMonitorHit]::WindowFromPoint($point),2) -ne $handle){
     throw "Control is obstructed: $pattern"
 }
 if(![BrowsrMonitorHit]::SetCursorPos($point.x,$point.y)){throw 'Cursor positioning failed'}
 [BrowsrMonitorHit]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
 [BrowsrMonitorHit]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
}
$old=New-Object BrowsrMonitorHit+Point
[void][BrowsrMonitorHit]::GetCursorPos([ref]$old)
try {
 Click-Control '^Collapse (vertical )?tabs'
 # Successive clicks target the same caption point. Give Windows its
 # configured double-click interval before treating the next as a new click.
 Add-Type -AssemblyName System.Windows.Forms
 Start-Sleep -Milliseconds ([Windows.Forms.SystemInformation]::DoubleClickTime + 50)
 Click-Control '^Expand (vertical )?tabs'
 [void](Find-Control '^Collapse (vertical )?tabs')
 Click-Control '^Open tab in split view$'
 [void](Find-Control '^Add Right Split$')
 [Windows.Forms.SendKeys]::SendWait('{ESC}')
 Write-Output 'PASS physical sidebar toggle, restore and split menu on this display'
} finally {
 [void][BrowsrMonitorHit]::SetCursorPos($old.x,$old.y)
}
