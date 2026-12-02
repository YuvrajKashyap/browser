param([Parameter(Mandatory)][int]$BrowserProcessId)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,WindowsBase,System.Windows.Forms,System.Drawing
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Drawing;
public class PinPointer {
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr v);
 [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h,int v);
 [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr h,int x,int y,int w,int d,bool repaint);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")] public static extern void mouse_event(uint f,int x,int y,uint data,UIntPtr extra);
 [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Point pt);
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd,out uint pid);
}
"@ -ReferencedAssemblies System.Drawing
[void][PinPointer]::SetThreadDpiAwarenessContext([IntPtr](-4))
$uia=[Windows.Automation.AutomationElement]
$scope=[Windows.Automation.TreeScope]
$owner=[Windows.Automation.PropertyCondition]::new($uia::ProcessIdProperty,$BrowserProcessId)
$windows=$uia::RootElement.FindAll($scope::Children,$owner)
$source=$windows|Where-Object {$_.Current.Name -like 'Fixture today*'}|Select-Object -First 1
$dest=$windows|Where-Object {$_.Current.Name -like 'Fixture peer-live*'}|Select-Object -First 1
if (!$source -or !$dest) {throw "Owned fixture windows missing: $(@($windows|ForEach-Object {$_.Current.Name}) -join ',')"}
$h1=[IntPtr]$source.Current.NativeWindowHandle; $h2=[IntPtr]$dest.Current.NativeWindowHandle
$area=[Windows.Forms.Screen]::FromHandle($h1).WorkingArea
$w=[int][Math]::Floor($area.Width/2)
[void][PinPointer]::ShowWindow($h2,9)
[void][PinPointer]::ShowWindow($h1,9)
[void][PinPointer]::MoveWindow($h2,$area.X+$w,$area.Y,$w,$area.Height,$true)
[void][PinPointer]::MoveWindow($h1,$area.X,$area.Y,$w,$area.Height,$true)
if (![BrowsrFixtureFocus]::Select($h2,$BrowserProcessId)) {throw 'Cannot focus destination'}
if (![BrowsrFixtureFocus]::Select($h1,$BrowserProcessId)) {throw 'Cannot focus source'}
Start-Sleep -Milliseconds 500
function TabRow($window,[string[]]$names) {
  $tabs=$window.FindAll($scope::Descendants,[Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty,[Windows.Automation.ControlType]::TabItem))
  foreach ($tab in $tabs) {
    foreach ($name in $names) {
      if ($tab.Current.Name -eq $name -or $tab.Current.Name -like "$name,*") {return $tab.Current.BoundingRectangle}
    }
  }
  throw "Missing tab ($names). Visible rows: $(@($tabs|ForEach-Object {$_.Current.Name}) -join ', ')"
}
$from=TabRow $source @('z','Fixture current')
$to=TabRow $dest @('a','Fixture other-current')
$p=[Drawing.Point]::new([int]($from.X+$from.Width*.42),[int]($from.Y+$from.Height/2))
$q=[Drawing.Point]::new([int]($to.X+$to.Width*.55),[int]($to.Y+$to.Height*.18))
function CheckPoint([Drawing.Point]$pt) {
  [uint32]$hit=0
  [void][PinPointer]::GetWindowThreadProcessId([PinPointer]::WindowFromPoint($pt),[ref]$hit)
  if ($hit -ne $BrowserProcessId) {throw "External window at fixture position $pt"}
}
CheckPoint $p; CheckPoint $q
[void][PinPointer]::SetCursorPos($p.X,$p.Y)
[PinPointer]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
try {
  Start-Sleep -Milliseconds 200
  for ($i=1;$i -le 40;$i++) {
    [void][PinPointer]::SetCursorPos([int]($p.X+($q.X-$p.X)*$i/40),[int]($p.Y+($q.Y-$p.Y)*$i/40))
    Start-Sleep -Milliseconds 28
  }
  Start-Sleep -Milliseconds 500
} finally {[PinPointer]::mouse_event(4,0,0,0,[UIntPtr]::Zero)}