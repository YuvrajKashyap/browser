param([int]$BrowserProcessId,[string]$Direction,[string]$EvidenceDirectory,[switch]$ViaPalette)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms
$root=[System.Windows.Automation.AutomationElement]::RootElement
$scope=[System.Windows.Automation.TreeScope]::Descendants
$prop=[System.Windows.Automation.AutomationElement]::ProcessIdProperty
$condition=[System.Windows.Automation.PropertyCondition]::new($prop,$BrowserProcessId)
$handle=(Get-Process -Id $BrowserProcessId).MainWindowHandle
if ($handle -eq [IntPtr]::Zero) { throw 'Fixture window not found' }
$window=[System.Windows.Automation.AutomationElement]::FromHandle($handle)
if ($ViaPalette) {
    . (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
    if (![BrowsrFixtureFocus]::Select($handle,$BrowserProcessId)) { throw 'Fixture lost focus' }
    [Windows.Forms.SendKeys]::SendWait('^t')
    $deadline = (Get-Date).AddSeconds(8)
    do {
        $edit = [Windows.Automation.AutomationElement]::FocusedElement
        if ($edit -and $edit.Current.ProcessId -eq $BrowserProcessId -and
            $edit.Current.ControlType -eq [Windows.Automation.ControlType]::Edit) { break }
        if ((Get-Date) -gt $deadline) { throw 'Split command field did not receive focus' }
        Start-Sleep -Milliseconds 100
    } while ($true)
    [Windows.Forms.SendKeys]::SendWait("Add $Direction Split")
    [Windows.Forms.SendKeys]::SendWait('{ENTER}')
    return
}
function items { return $window.FindAll($scope,[System.Windows.Automation.Condition]::TrueCondition) }
$button=$null
for($i=0;$i -lt 30 -and !$button;$i++){ $button=items | Where-Object {$_.Current.Name -eq 'Open tab in split view'} | Select-Object -First 1; if(!$button){Start-Sleep -Milliseconds 500} }
if (!$button) { items | ForEach-Object { Write-Output ($_.Current.Name + ' | ' + $_.Current.ControlType.ProgrammaticName) }; throw 'Split button not found' }
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class SplitMouse {
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")] public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr extra);
}
"@
[SplitMouse]::SetThreadDpiAwarenessContext([IntPtr](-4)) | Out-Null
$rect=$button.Current.BoundingRectangle
[SplitMouse]::SetCursorPos([int](($rect.Left+$rect.Right)/2),[int](($rect.Top+$rect.Bottom)/2)) | Out-Null
[SplitMouse]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
[SplitMouse]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
Start-Sleep -Milliseconds 700
Add-Type -AssemblyName System.Drawing
$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bitmap=New-Object System.Drawing.Bitmap $b.Width,$b.Height
$graphics=[System.Drawing.Graphics]::FromImage($bitmap)
$graphics.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size)
$bitmap.Save((Join-Path $EvidenceDirectory ('menu-' + $Direction + '.png')))
$graphics.Dispose();$bitmap.Dispose()
$owned=$root.FindAll([System.Windows.Automation.TreeScope]::Children,$condition)
$wanted = "Add $Direction Split"
foreach($label in @('Add Right Split','Add Left Split','Add Top Split','Add Bottom Split')) {
  $named=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty,$label)
  $element=$null
  foreach($surface in $owned) {
    $element=$surface.FindFirst($scope,$named)
    if ($element) { break }
  }
  if (-not $element) { throw "Missing menu item: $label" }
  if ($label -eq $wanted) { $choice = $element }
}
if (-not $choice) { throw "Direction argument was: $Direction" }
$rect=$choice.Current.BoundingRectangle
[SplitMouse]::SetCursorPos([int](($rect.Left+$rect.Right)/2),[int](($rect.Top+$rect.Bottom)/2)) | Out-Null
[SplitMouse]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
[SplitMouse]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
Write-Output "selected $Direction"
