param([Parameter(Mandatory)][int]$BrowserProcessId, [switch]$ExpectClosed,
      [string]$FocusButton, [string]$HoverButton,
      [string]$PressButton, [switch]$ReleasePointer)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class PeekLayoutDpi {
    [StructLayout(LayoutKind.Sequential)] public struct Point { public int X; public int Y; }
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr window);
    [DllImport("user32.dll")] public static extern bool ScreenToClient(IntPtr window, ref Point point);
    [DllImport("user32.dll", EntryPoint="PostMessageW")] public static extern bool PostMessage(IntPtr window, uint message, IntPtr wParam, IntPtr lParam);
}
"@
[void][PeekLayoutDpi]::SetThreadDpiAwarenessContext([IntPtr](-4))
$automation = [System.Windows.Automation.AutomationElement]
$root = $automation::RootElement
$owned = New-Object System.Windows.Automation.PropertyCondition($automation::ProcessIdProperty, $BrowserProcessId)
$names = @('Close Peek', 'Open in tab', 'Open in split')
$deadline = (Get-Date).AddSeconds(12)
$foundWindow = $false
$buttons = @{}
$roles = @{}
$windowBounds = $null
do {
    $buttons = @{}
    $roles = @{}
    $window = $root.FindFirst([System.Windows.Automation.TreeScope]::Children, $owned)
    if ($window) {
        $foundWindow = $true
        $windowBounds = $window.Current.BoundingRectangle
        foreach ($name in $names) {
            $label = New-Object System.Windows.Automation.PropertyCondition($automation::NameProperty, $name)
            $button = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $label)
            if ($button) {
                $buttons[$name] = $button.Current.BoundingRectangle
                $roles[$name] = $button.Current.ControlType.ProgrammaticName
            }
        }
        if ($ExpectClosed -and $buttons.Count -eq 0) { break }
        if (-not $ExpectClosed -and $buttons.Count -eq 3) { break }
    }
    Start-Sleep -Milliseconds 100
} while ((Get-Date) -lt $deadline)
if ($ExpectClosed) {
    if (-not $foundWindow -or $buttons.Count -ne 0) {
        throw "Peek close transition did not remove all side controls: $($buttons.Keys -join ', ')"
    }
    Write-Output 'PASS Peek close transition removed its accessible controls.'
    exit 0
}
if ($buttons.Count -ne 3) { throw "Peek side controls were not all accessible: $($buttons.Keys -join ', ')" }
foreach ($name in $names) {
    if ($roles[$name] -ne 'ControlType.Button') {
        throw "Peek control '$name' exposed $($roles[$name]) instead of ControlType.Button."
    }
}
$close = $buttons['Close Peek']
$tab = $buttons['Open in tab']
$split = $buttons['Open in split']
if ([Math]::Abs($close.X - $tab.X) -gt 16 -or [Math]::Abs($tab.X - $split.X) -gt 16) {
    throw 'Peek controls are not stacked in one vertical column.'
}
if (-not ($close.Y -lt $tab.Y -and $tab.Y -lt $split.Y)) {
    throw 'Peek side controls are not ordered close, open in tab, open in split.'
}
foreach ($name in $names) {
    $button = $buttons[$name]
    if ($button.Left -lt $windowBounds.Left -or $button.Right -gt $windowBounds.Right) {
        throw "Peek control '$name' extends outside the browser window bounds."
    }
    $windowDpi = [PeekLayoutDpi]::GetDpiForWindow(
        [IntPtr]$window.Current.NativeWindowHandle)
    $sizeDip = $button.Width * 96 / $windowDpi
    if ([Math]::Abs($sizeDip - 32) -gt 2) {
        throw "Peek control '$name' is $([Math]::Round($sizeDip, 1)) DIP, expected 32 DIP."
    }
}
Write-Output ("PASS three named Button controls aligned vertically at x={0:N0}: close={1:N0}, tab={2:N0}, split={3:N0}" -f $close.X,$close.Y,$tab.Y,$split.Y)
if ($FocusButton) {
    if ($FocusButton -notin $names) { throw "Unknown Peek focus button '$FocusButton'." }
    $focusCondition = New-Object System.Windows.Automation.PropertyCondition(
        $automation::NameProperty, $FocusButton)
    $focusTarget = $window.FindFirst(
        [System.Windows.Automation.TreeScope]::Descendants, $focusCondition)
    $focusTarget.SetFocus()
    Start-Sleep -Milliseconds 150
    if (-not $focusTarget.Current.HasKeyboardFocus) {
        throw "Peek control '$FocusButton' did not receive keyboard focus."
    }
    Write-Output "PASS '$FocusButton' received keyboard focus."
}
if ($HoverButton) {
    if ($HoverButton -notin $names) { throw "Unknown Peek hover button '$HoverButton'." }
    $hoverCondition = New-Object System.Windows.Automation.PropertyCondition(
        $automation::NameProperty, $HoverButton)
    $hoverTarget = $window.FindFirst(
        [System.Windows.Automation.TreeScope]::Descendants, $hoverCondition)
    $hoverRect = $hoverTarget.Current.BoundingRectangle
    $point = New-Object PeekLayoutDpi+Point
    $point.X = [int][Math]::Round($hoverRect.Left + $hoverRect.Width / 2)
    $point.Y = [int][Math]::Round($hoverRect.Top + $hoverRect.Height / 2)
    $nativeWindow = [IntPtr]$window.Current.NativeWindowHandle
    if (-not [PeekLayoutDpi]::ScreenToClient($nativeWindow, [ref]$point)) {
        throw 'Could not map Peek hover point to the private window.'
    }
    $coords = ($point.Y -shl 16) -bor ($point.X -band 0xffff)
    if (-not [PeekLayoutDpi]::PostMessage($nativeWindow, 0x0200,
            [IntPtr]::Zero, [IntPtr]$coords)) {
        throw 'Could not post WM_MOUSEMOVE to the private Peek window.'
    }
    Start-Sleep -Milliseconds 250
    Write-Output "PASS posted WM_MOUSEMOVE over '$HoverButton' on the private window."
}
if ($PressButton) {
    if ($PressButton -notin $names) { throw "Unknown Peek press button '$PressButton'." }
    $pressCondition = New-Object System.Windows.Automation.PropertyCondition(
        $automation::NameProperty, $PressButton)
    $pressTarget = $window.FindFirst(
        [System.Windows.Automation.TreeScope]::Descendants, $pressCondition)
    $pressRect = $pressTarget.Current.BoundingRectangle
    $point = New-Object PeekLayoutDpi+Point
    $point.X = [int][Math]::Round($pressRect.Left + $pressRect.Width / 2)
    $point.Y = [int][Math]::Round($pressRect.Top + $pressRect.Height / 2)
    $nativeWindow = [IntPtr]$window.Current.NativeWindowHandle
    if (-not [PeekLayoutDpi]::ScreenToClient($nativeWindow, [ref]$point)) {
        throw 'Could not map Peek press point to the private window.'
    }
    $coords = ($point.Y -shl 16) -bor ($point.X -band 0xffff)
    if (-not [PeekLayoutDpi]::PostMessage($nativeWindow, 0x0200,
            [IntPtr]::Zero, [IntPtr]$coords) -or
        -not [PeekLayoutDpi]::PostMessage($nativeWindow, 0x0201,
            [IntPtr]1, [IntPtr]$coords)) {
        throw 'Could not post mouse press to the private Peek window.'
    }
    Start-Sleep -Milliseconds 100
    Write-Output "PASS held WM_LBUTTONDOWN over '$PressButton' on the private window."
}
if ($ReleasePointer) {
    $nativeWindow = [IntPtr]$window.Current.NativeWindowHandle
    $point = New-Object PeekLayoutDpi+Point
    $point.X = [int][Math]::Round($windowBounds.Left + $windowBounds.Width / 2)
    $point.Y = [int][Math]::Round($windowBounds.Top + $windowBounds.Height / 2)
    if (-not [PeekLayoutDpi]::ScreenToClient($nativeWindow, [ref]$point)) {
        throw 'Could not map outside release point to the private window.'
    }
    $coords = ($point.Y -shl 16) -bor ($point.X -band 0xffff)
    if (-not [PeekLayoutDpi]::PostMessage($nativeWindow, 0x0200,
            [IntPtr]1, [IntPtr]$coords) -or
        -not [PeekLayoutDpi]::PostMessage($nativeWindow, 0x0202,
            [IntPtr]::Zero, [IntPtr]$coords)) {
        throw 'Could not release pointer outside the private Peek button.'
    }
    Write-Output 'PASS released pointer outside the Peek button without activating it.'
}
