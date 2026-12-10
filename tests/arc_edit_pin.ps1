# SPDX-License-Identifier: GPL-3.0-only
param([Parameter(Mandatory)][int]$FixturePid,
      [Parameter(Mandatory)][string]$Original,
      [Parameter(Mandatory)][string]$NewHome, [switch]$VerifySaved)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BrowsrPinMouse {
    [StructLayout(LayoutKind.Sequential)] public struct Pt { public int X, Y; }
    [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Pt pt);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr w, out uint pid);
    [DllImport("user32.dll")] public static extern void mouse_event(uint flags,uint dx,uint dy,uint data,UIntPtr extra);
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
}
"@
[void][BrowsrPinMouse]::SetThreadDpiAwarenessContext([IntPtr](-4))
$uia = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]
$types = [System.Windows.Automation.ControlType]
$owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty,$FixturePid)
function Find-UI($type, [string]$name = '') {
    $kind = New-Object System.Windows.Automation.PropertyCondition($uia::ControlTypeProperty,$type)
    foreach ($window in $uia::RootElement.FindAll($scope::Children,$owned)) {
        foreach ($element in $window.FindAll($scope::Descendants,$kind)) {
            if ($type -eq $types::TabItem -and ($element.Current.Name -notmatch 'Favorite' -or
                $element.Current.BoundingRectangle.Top -gt $window.Current.BoundingRectangle.Top + 190)) { continue }
            if (!$element.Current.IsOffscreen -and (!$name -or $element.Current.Name.TrimEnd([char]0x2026) -eq $name)) {
                return $element
            }
        }
    }
}
function Await-UI([scriptblock]$probe) {
    $until = (Get-Date).AddSeconds(8)
    do {
        $found = & $probe
        if ($found) { return $found }
        Start-Sleep -Milliseconds 80
    } while ((Get-Date) -lt $until)
    throw "Could not find fixture element: $probe"
}
$process = Get-Process -Id $FixturePid
if (![BrowsrFixtureFocus]::Select($process.MainWindowHandle,$FixturePid)) { throw 'Fixture window lost focus' }
$pointBefore = [System.Windows.Forms.Cursor]::Position
try {
    $row = Await-UI { Find-UI $types::TabItem }
    Write-Output "Favorite tile: $($row.Current.Name)"
    $rect = $row.Current.BoundingRectangle
    $point = [BrowsrPinMouse+Pt]::new()
    $point.X = [int]($rect.Left + $rect.Width / 2)
    $point.Y = [int]($rect.Top + $rect.Height / 2)
    [uint32]$owner = 0
    [void][BrowsrPinMouse]::GetWindowThreadProcessId([BrowsrPinMouse]::WindowFromPoint($point),[ref]$owner)
    if ($owner -ne $FixturePid) { throw 'Another window covers the fixture tile' }
    [System.Windows.Forms.Cursor]::Position = New-Object System.Drawing.Point($point.X,$point.Y)
    Start-Sleep -Milliseconds 220
    [BrowsrPinMouse]::mouse_event(8,0,0,0,[UIntPtr]::Zero)
    Start-Sleep -Milliseconds 60
    [BrowsrPinMouse]::mouse_event(16,0,0,0,[UIntPtr]::Zero)
    $item = $null
    try {
        $item = Await-UI { Find-UI $types::MenuItem 'Edit Pinned Page' }
    } catch {
        if ($uia::FocusedElement.Current.ProcessId -ne $FixturePid) { throw }
        [Windows.Forms.SendKeys]::SendWait('{ESC}')
        $row.SetFocus()
        [Windows.Forms.SendKeys]::SendWait('+{F10}')
        $item = Await-UI { Find-UI $types::MenuItem 'Edit Pinned Page' }
    }
    $item.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
    $field = Await-UI {
        $control = $uia::FocusedElement
        if ($control.Current.ProcessId -eq $FixturePid -and $control.Current.ControlType -eq $types::Edit) { $control }
    }
    $value = $field.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    if ($value.Current.Value -ne $Original) { throw 'Wrong original Favorite address' }
    if ($VerifySaved) {
        $cancel = Await-UI { Find-UI $types::Button 'Cancel' }
        [void](Await-UI { $uia::FocusedElement.Current.ProcessId -eq $FixturePid })
        [Windows.Forms.SendKeys]::SendWait('{ESC}')
        [void](Await-UI { !(Find-UI $types::Button 'Save') })
        [void][BrowsrPinMouse]::GetWindowThreadProcessId([BrowsrPinMouse]::WindowFromPoint($point),[ref]$owner)
        if ($owner -ne $FixturePid) { throw 'Another window covered the fixture tile' }
        foreach ($i in 1..2) {
            [BrowsrPinMouse]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
            [BrowsrPinMouse]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
            Start-Sleep -Milliseconds 55
        }
        return
    }
    function Type-Address([string]$address) {
        $field.SetFocus()
        if ($uia::FocusedElement.Current.ProcessId -ne $FixturePid) { throw 'Focus left the fixture address editor' }
        [Windows.Forms.SendKeys]::SendWait('^a')
        foreach ($ch in $address.ToCharArray()) {
            $text = if ('+^%~()[]{}'.Contains($ch)) { "{$ch}" } else { "$ch" }
            [Windows.Forms.SendKeys]::SendWait($text)
        }
        [void](Await-UI { $value.Current.Value -eq $address })
        [Windows.Forms.SendKeys]::SendWait('{ENTER}')
    }
    Type-Address 'javascript:void(0)'
    $save = Await-UI { Find-UI $types::Button 'Save' }
    Start-Sleep -Milliseconds 200
    if ($value.Current.Value -ne 'javascript:void(0)') { throw 'Rejected input did not stay editable' }
    Type-Address $NewHome
    [void](Await-UI { !(Find-UI $types::Button 'Save') })
} finally {
    [System.Windows.Forms.Cursor]::Position = $pointBefore
}
