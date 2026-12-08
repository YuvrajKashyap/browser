param([int]$BrowserProcessId,[ValidateSet('left','right','drag','close','columns','rows','columnsBack','rowsBack','rowsRight','rowsRightBack')][string]$Action,[switch]$PrivateMenu)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class SplitInput {
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr v);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")] public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr p);
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")] public static extern void keybd_event(byte k,byte scan,uint flags,UIntPtr e);
}
"@
[SplitInput]::SetThreadDpiAwarenessContext([IntPtr](-4))|Out-Null
$handle=(Get-Process -Id $BrowserProcessId).MainWindowHandle
if ($PrivateMenu) {
 if ($Action -notmatch '^(columns|rows)') { throw 'Private input requires a grid resize' }
 . (Join-Path $PSScriptRoot 'private_window_input.ps1')
 $handle = [BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId) | Where-Object {
   [Windows.Automation.AutomationElement]::FromHandle($_).Current.Name -like '* - Browsr'
 } | Select-Object -First 1
} elseif (-not [BrowsrFixtureFocus]::Select($handle, $BrowserProcessId)) { throw 'Split fixture lost foreground' }
$window=[System.Windows.Automation.AutomationElement]::FromHandle($handle)
$all=$window.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)
$grid = $Action -match '^(columns|rows)'
$rows = $Action -match '^rows'
$handles=@($all | Where-Object {
  $bounds = $_.Current.BoundingRectangle
  $_.Current.Name -eq 'Split View Resize Handle (draggable)' -and
    (!$grid -or (!$bounds.IsEmpty -and (($bounds.Width -gt $bounds.Height) -eq $rows)))
} | Sort-Object { $_.Current.BoundingRectangle.Left })
$slider = $handles[0]
if ($Action -match '^rowsRight') {
  if ($handles.Count -ne 2) { throw 'Expected a row handle in each column' }
  $slider = $handles[1]
}
if(!$slider){throw 'Split resize handle missing'}
$rect=$slider.Current.BoundingRectangle; $x=[int](($rect.Left+$rect.Right)/2); $y=[int](($rect.Top+$rect.Bottom)/2)
if($Action -eq 'drag' -or $grid) {
 $dx=30; $dy=0
 if ($grid) {
   $step=if ($Action -match 'Back$') { -12 } else { 12 }
   if ($rows) { $dx=0; $dy=$step } else { $dx=$step }
 }
 if ($PrivateMenu) {
   $slider.SetFocus()
   $key=if ($rows) { 0x28 } else { 0x27 }
   if ($Action -match 'Back$') { $key -= 2 }  # Up or Left
   [BrowsrSmokeWindow]::Dispatch($handle,$BrowserProcessId,$key,$true,$false,$false,$false)
   [BrowsrSmokeWindow]::Dispatch($handle,$BrowserProcessId,$key,$false,$false,$false,$false)
   Start-Sleep -Milliseconds 800
   return
 }
 [SplitInput]::SetCursorPos($x,$y)|Out-Null; Start-Sleep -Milliseconds 300
 $hit=[System.Windows.Automation.AutomationElement]::FromPoint([System.Windows.Point]::new($x,$y))
 Write-Output "pointer target: $($hit.Current.Name); slider=$rect"
 if($hit.Current.ProcessId -ne $BrowserProcessId -or $hit.Current.Name -ne 'Split View Resize Handle (draggable)'){throw 'Pointer is not over the split handle'}
 [SplitInput]::mouse_event(2,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 150
 for($i=1;$i -le 10;$i++){[SplitInput]::SetCursorPos(($x+$dx*$i),($y+$dy*$i))|Out-Null;Start-Sleep -Milliseconds 35}
 [SplitInput]::mouse_event(4,0,0,0,[UIntPtr]::Zero); Start-Sleep -Milliseconds 600
} else {
 $px=if($Action -eq 'left'){ $x-500 }else{$x+500}
 [SplitInput]::SetCursorPos($px,$y)|Out-Null; [SplitInput]::mouse_event(2,0,0,0,[UIntPtr]::Zero);[SplitInput]::mouse_event(4,0,0,0,[UIntPtr]::Zero);Start-Sleep -Milliseconds 300
 if($Action -eq 'close'){[SplitInput]::keybd_event(0x11,0,0,[UIntPtr]::Zero);[SplitInput]::keybd_event(0x57,0,0,[UIntPtr]::Zero);[SplitInput]::keybd_event(0x57,0,2,[UIntPtr]::Zero);[SplitInput]::keybd_event(0x11,0,2,[UIntPtr]::Zero);Start-Sleep -Milliseconds 500}
}
