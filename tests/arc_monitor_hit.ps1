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
 [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr hwnd,uint message,IntPtr w,IntPtr l);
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
     $control=$nodes | Where-Object { !$_.Current.IsOffscreen -and $_.Current.ControlType -ne [Windows.Automation.ControlType]::ToolTip -and $_.Current.Name -match $pattern } | Select-Object -First 1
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
 Start-Sleep -Milliseconds 150
 $actual=New-Object BrowsrMonitorHit+Point
 if (![BrowsrMonitorHit]::GetCursorPos([ref]$actual) -or !$box.Contains($actual.x,$actual.y) -or
     [BrowsrMonitorHit]::GetAncestor([BrowsrMonitorHit]::WindowFromPoint($actual),2) -ne $handle) {
     throw "Pointer left the fixture control: $pattern"
 }
 [BrowsrMonitorHit]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
 [BrowsrMonitorHit]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
}
$old=New-Object BrowsrMonitorHit+Point
[void][BrowsrMonitorHit]::GetCursorPos([ref]$old)
try {
 $reload=(Find-Control '^Reload$').Current.BoundingRectangle
 $address=(Find-Control '^Address and search bar$').Current.BoundingRectangle
 $split=(Find-Control '^Open tab in split view$').Current.BoundingRectangle
 $y=[int]($reload.Top+$reload.Height/2)
 foreach ($x in @([int](($reload.Right+$address.Left)/2),[int](($address.Right+$split.Left)/2))) {
     # WM_NCHITTEST uses signed screen coordinates on secondary displays.
     $pointParam=[IntPtr]((($y -band 65535) -shl 16) -bor ($x -band 65535))
     $hit=[BrowsrMonitorHit]::SendMessage($handle,0x84,[IntPtr]::Zero,$pointParam).ToInt32()
     if ($hit -ne 2) { throw "Blank toolbar at ($x,$y) returned hit $hit instead of HTCAPTION (2)" }
 }
 $before=$window.Current.BoundingRectangle
 $point=New-Object BrowsrMonitorHit+Point
 $point.x=$x
 $point.y=$y
 if ([BrowsrMonitorHit]::GetAncestor([BrowsrMonitorHit]::WindowFromPoint($point),2) -ne $handle) {
     throw 'Disposable toolbar is covered'
 }
 if (![BrowsrMonitorHit]::SetCursorPos($x,$y)) {throw 'Could not position pointer on the title bar'}
 [BrowsrMonitorHit]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
 try {
     foreach ($delta in 8,16,24,32) {
         [void][BrowsrMonitorHit]::SetCursorPos(($x+$delta),($y+$delta))
         Start-Sleep -Milliseconds 60
     }
 } finally {
     [BrowsrMonitorHit]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
 }
 Start-Sleep -Milliseconds 700
 $after=$window.Current.BoundingRectangle
 if ($after.Left-$before.Left -lt 15 -or $after.Top-$before.Top -lt 15) {
     throw 'Dragging a blank title-bar region did not move the fixture'
 }
 Write-Output 'PASS caption hit testing on both sides of the address and native window movement'
 Click-Control '^Collapse (vertical )?tabs'
 # Successive clicks target the same caption point. Give Windows its
 # configured double-click interval before treating the next as a new click.
 Add-Type -AssemblyName System.Windows.Forms
 Start-Sleep -Milliseconds ([Windows.Forms.SystemInformation]::DoubleClickTime + 50)
 Click-Control '^Expand (vertical )?tabs'
 [void](Find-Control '^Collapse (vertical )?tabs')
 Start-Sleep -Milliseconds 500
 Click-Control '^Open tab in split view$'
 [void](Find-Control '^Add Right Split$')
 [Windows.Forms.SendKeys]::SendWait('{ESC}')
 Write-Output 'PASS physical sidebar toggle, restore and split menu on this display'
} finally {
 [void][BrowsrMonitorHit]::SetCursorPos($old.x,$old.y)
}
