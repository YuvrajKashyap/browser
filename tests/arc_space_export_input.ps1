# SPDX-License-Identifier: GPL-3.0-only
param([Parameter(Mandatory)][long]$WindowHandle, [Parameter(Mandatory)][int]$BrowserProcessId,
      [ValidateSet('Export','ThemeApply','ThemeCancel','SwitchWorkspace','SwitchDestination','LiveConnect','LiveRefresh','LiveRemove','LiveCancel')][string]$Action = 'Export')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,WindowsBase
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class ExportWindow {
  public delegate bool EnumProc(IntPtr hwnd, IntPtr unused);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc proc, IntPtr unused);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hwnd);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
  [StructLayout(LayoutKind.Sequential)] public struct Point {public int X; public int Y;}
  [DllImport("user32.dll")] public static extern bool ScreenToClient(IntPtr hwnd, ref Point p);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr hwnd, uint msg, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
}
'@
[void][ExportWindow]::SetThreadDpiAwarenessContext([IntPtr](-4))
$uia = [Windows.Automation.AutomationElement]
$scope = [Windows.Automation.TreeScope]::Descendants
function Find-Control([string]$name, $type) {
  $results = [Collections.Generic.List[object]]::new()
  $nameFilter = [Windows.Automation.PropertyCondition]::new($uia::NameProperty, $name)
  $typeFilter = [Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty, $type)
  $condition = [Windows.Automation.AndCondition]::new($nameFilter, $typeFilter)
  [void][ExportWindow]::EnumWindows({
    param($hwnd,$unused)
    [uint32]$owner = 0
    [void][ExportWindow]::GetWindowThreadProcessId($hwnd, [ref]$owner)
    if ($owner -eq $BrowserProcessId -and [ExportWindow]::IsWindowVisible($hwnd)) {
      $root = $uia::FromHandle($hwnd)
      $el = $root.FindFirst($scope,$condition)
      if ($el) {$results.Add($el)}
    }
    return $true
  }, [IntPtr]::Zero)
  if ($results.Count) {return $results[0]}
}
function Await-Control([string]$name, $type) {
  $end = (Get-Date).AddSeconds(8)
  do {
    $control = Find-Control $name $type
    if ($control) {return $control}
    Start-Sleep -Milliseconds 120
  } while ((Get-Date) -lt $end)
  $labels = [Collections.Generic.List[string]]::new()
  [void][ExportWindow]::EnumWindows({
    param($hwnd,$unused)
    [uint32]$pidOfWindow = 0
    [void][ExportWindow]::GetWindowThreadProcessId($hwnd,[ref]$pidOfWindow)
    if ($pidOfWindow -eq $BrowserProcessId -and [ExportWindow]::IsWindowVisible($hwnd)) {
      $root = $uia::FromHandle($hwnd)
      $labels.Add($root.Current.Name)
      $items = [Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty,[Windows.Automation.ControlType]::MenuItem)
      foreach ($el in $root.FindAll($scope,$items)) { $labels.Add($el.Current.Name) }
    }
    return $true
  },[IntPtr]::Zero)
  throw "Missing '$name' in fixture PID $BrowserProcessId. Owned surfaces and menu items: $($labels -join ', ')"
}
if ($Action.StartsWith('Switch')) {
  $named = $Action.Substring(6)
  $root = $uia::FromHandle([IntPtr]$WindowHandle)
  if ($root.Current.ProcessId -ne $BrowserProcessId) {throw 'Target window is outside the fixture'}
  $name = [Windows.Automation.PropertyCondition]::new($uia::NameProperty,$named)
  $type = [Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty,[Windows.Automation.ControlType]::Button)
  $filter = [Windows.Automation.AndCondition]::new($name,$type)
  $until = (Get-Date).AddSeconds(8)
  do { $chip = $root.FindFirst($scope,$filter); if ($chip) {break}; Start-Sleep -Milliseconds 100 } while ((Get-Date) -lt $until)
  if (!$chip) {throw "Missing Space '$named' in fixture window"}
  $chip.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
  return
}
# The active Space heading has the same name as the bottom switcher chip.
$root = $uia::FromHandle([IntPtr]$WindowHandle)
if ($root.Current.ProcessId -ne $BrowserProcessId) {throw 'Foreign Space fixture'}
$filter = [Windows.Automation.AndCondition]::new(
  [Windows.Automation.PropertyCondition]::new($uia::NameProperty,'Workspace'),
  [Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty,[Windows.Automation.ControlType]::Button))
$until = (Get-Date).AddSeconds(8)
do {
  $bounds = $root.Current.BoundingRectangle
  $chip = $root.FindAll($scope,$filter) | Where-Object {
    !$_.Current.IsOffscreen -and $_.Current.BoundingRectangle.Top -gt $bounds.Top + $bounds.Height / 2
  } | Sort-Object { $_.Current.BoundingRectangle.Top } -Descending | Select-Object -First 1
  if ($chip) {break}
  Start-Sleep -Milliseconds 100
} while ((Get-Date) -lt $until)
if (!$chip) {throw 'Missing Workspace switcher chip'}
$bounds = $chip.Current.BoundingRectangle
$point = [ExportWindow+Point]::new()
$point.X = [int]($bounds.Left + $bounds.Width / 2)
$point.Y = [int]($bounds.Top + $bounds.Height / 2)
$hwnd = [IntPtr]$WindowHandle
$screen = [IntPtr](($point.Y -shl 16) -bor ($point.X -band 65535))
[void][ExportWindow]::ScreenToClient($hwnd, [ref]$point)
$packed = [IntPtr](($point.Y -shl 16) -bor ($point.X -band 65535))
if (![ExportWindow]::PostMessage($hwnd, 0x204, [IntPtr]2, $packed) -or
    ![ExportWindow]::PostMessage($hwnd, 0x205, [IntPtr]0, $packed)) {throw 'Could not open the fixture menu'}
Start-Sleep -Milliseconds 250
if (!(Find-Control 'Delete Space' ([Windows.Automation.ControlType]::MenuItem))) {
  [void][ExportWindow]::PostMessage($hwnd, 0x7B, $hwnd, $screen)
}
if ($Action.StartsWith('Live')) {
  $menu = Await-Control 'Live Folders' ([Windows.Automation.ControlType]::MenuItem)
  $menu.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Expand()
  $labels = @{LiveRefresh='Refresh Pull Requests';LiveRemove='Disconnect Pull Requests'}
  $label = if ($labels.ContainsKey($Action)) {$labels[$Action]} else {'Connect GitHub Pull Requests' + [char]0x2026}
  $item = Await-Control $label ([Windows.Automation.ControlType]::MenuItem)
  $item.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
  if ($Action -in @('LiveConnect','LiveCancel')) {
    $name = if ($Action -eq 'LiveConnect') {'Connect'} else {'Cancel'}
    $button = Await-Control $name ([Windows.Automation.ControlType]::Button)
    $ancestor = $button
    while (!$ancestor.Current.NativeWindowHandle) {
      $ancestor = [Windows.Automation.TreeWalker]::RawViewWalker.GetParent($ancestor)
      if (!$ancestor) {throw 'Live Folder confirmation has no fixture window'}
    }
    $controlWindow=[IntPtr]$ancestor.Current.NativeWindowHandle
    [uint32]$buttonOwner=0
    [void][ExportWindow]::GetWindowThreadProcessId($controlWindow,[ref]$buttonOwner)
    if ($buttonOwner -ne $BrowserProcessId) {throw 'Foreign Live Folder confirmation'}
    Start-Sleep -Milliseconds 900
    $button.SetFocus()
    $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    $end=(Get-Date).AddSeconds(4)
    while (Find-Control $name ([Windows.Automation.ControlType]::Button)) {
      if ((Get-Date) -gt $end) { throw "Live Folder $name confirmation did not dismiss" }
      Start-Sleep -Milliseconds 100
    }
  }
  return
}
if ($Action -ne 'Export') {
  $invoke = [Windows.Automation.InvokePattern]::Pattern
  $item = Await-Control 'Edit Theme Color...' ([Windows.Automation.ControlType]::MenuItem)
  $item.GetCurrentPattern($invoke).Invoke()
  foreach ($name in 'Hue','Saturation','Lightness','Color intensity','Tint opacity') {
    $slider = Await-Control $name ([Windows.Automation.ControlType]::Slider)
    if ($name -eq 'Color intensity') {
      $intensity = $slider.GetCurrentPattern([Windows.Automation.RangeValuePattern]::Pattern).Current
      if ([Math]::Abs(($intensity.Value - $intensity.Minimum) / ($intensity.Maximum - $intensity.Minimum) - 0.10) -gt 0.01) {
        throw "Unexpected imported intensity in $Action"
      }
    }
  }
  $range = $slider.GetCurrentPattern([Windows.Automation.RangeValuePattern]::Pattern)
  $fraction = ($range.Current.Value - $range.Current.Minimum) / ($range.Current.Maximum - $range.Current.Minimum)
  if ($Action -eq 'ThemeCancel' -and [Math]::Abs($fraction - 0.40) -gt 0.01) {
    throw "Restored Space tint opacity was $fraction"
  }
  $chosen = if ($Action -eq 'ThemeApply') {0.40} else {0.70}
  $slider.SetFocus()
  $ancestor = $slider
  while (!$ancestor.Current.NativeWindowHandle) {
    $ancestor = [Windows.Automation.TreeWalker]::RawViewWalker.GetParent($ancestor)
    if (!$ancestor) {throw 'The slider has no fixture window'}
  }
  $dialogHwnd = [IntPtr]$ancestor.Current.NativeWindowHandle
  [uint32]$owner = 0
  [void][ExportWindow]::GetWindowThreadProcessId($dialogHwnd,[ref]$owner)
  if ($owner -ne $BrowserProcessId) {throw 'The slider is outside the fixture'}
  $end = (Get-Date).AddSeconds(4)
  while ([Math]::Abs($fraction - $chosen) -gt 0.01 -and (Get-Date) -lt $end) {
    $key = if ($fraction -gt $chosen) {0x25} else {0x27}
    [void][ExportWindow]::PostMessage($dialogHwnd,0x100,[IntPtr]$key,[IntPtr]1)
    [void][ExportWindow]::PostMessage($dialogHwnd,0x101,[IntPtr]$key,[IntPtr]1)
    Start-Sleep -Milliseconds 60
    $fraction = ($range.Current.Value - $range.Current.Minimum) / ($range.Current.Maximum - $range.Current.Minimum)
  }
  if ([Math]::Abs($fraction - $chosen) -gt 0.01) {throw "Slider remained at $fraction"}
  $button = if ($Action -eq 'ThemeApply') {'Apply'} else {'Cancel'}
  (Await-Control $button ([Windows.Automation.ControlType]::Button)).GetCurrentPattern($invoke).Invoke()
  return
}
$null = Await-Control 'Delete Space' ([Windows.Automation.ControlType]::MenuItem)
$exportLabel = 'Export ' + [char]0x201C + 'Workspace' + [char]0x201D + ' into Folder'
$export = Await-Control $exportLabel ([Windows.Automation.ControlType]::MenuItem)
$export.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Expand()
$dest = Await-Control 'Destination' ([Windows.Automation.ControlType]::MenuItem)
$dest.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
