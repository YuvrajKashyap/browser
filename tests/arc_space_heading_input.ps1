param([Parameter(Mandatory)][int]$BrowserProcessId, [Parameter(Mandatory)][string]$CurrentHeading, [Parameter(Mandatory)][string]$CurrentSpace, [Parameter(Mandatory)][string]$OtherSpace, [Parameter(Mandatory)][string]$OtherHeading, [Parameter(Mandatory)][string]$RenamedHeading, [Parameter(Mandatory)][string]$RenamedSpace, [switch]$PrivateDesktop, [switch]$PickerOnly)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,WindowsBase
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
if ($PrivateDesktop) { . (Join-Path $PSScriptRoot 'arc_context_menu_private_input.ps1') }
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class SpaceHeadingInput {
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
 [DllImport("user32.dll")] public static extern void mouse_event(uint flags, int x, int y, uint data, UIntPtr extra);
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
}
'@
[void][SpaceHeadingInput]::SetThreadDpiAwarenessContext([IntPtr](-4))
$uia = [Windows.Automation.AutomationElement]
$scope = [Windows.Automation.TreeScope]
$owner = [Windows.Automation.PropertyCondition]::new($uia::ProcessIdProperty, $BrowserProcessId)
function Find-Named([string]$name) {
    foreach ($window in $uia::RootElement.FindAll($scope::Children, $owner)) {
        $item = $window.FindFirst($scope::Descendants, [Windows.Automation.PropertyCondition]::new($uia::NameProperty, $name))
        if ($item -and !$item.Current.IsOffscreen) { return $item }
    }
    return $null
}
function Wait-MenuItem([string]$name) {
    $deadline = (Get-Date).AddSeconds(15)
    do {
        foreach ($window in $uia::RootElement.FindAll($scope::Children, $owner)) {
            $conditions = [Windows.Automation.AndCondition]::new(
                [Windows.Automation.PropertyCondition]::new($uia::NameProperty, $name),
                [Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty, [Windows.Automation.ControlType]::CheckBox))
            $item = $window.FindFirst($scope::Descendants, $conditions)
            if ($item -and !$item.Current.IsOffscreen) { return $item }
        }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $deadline)
    foreach ($window in $uia::RootElement.FindAll($scope::Children, $owner)) {
        $all = $window.FindAll($scope::Descendants, [Windows.Automation.Condition]::TrueCondition)
        foreach ($item in $all) { if ($item.Current.Name -like "*Space*") { Write-Host ("MENU DIAG name={0} type={1} off={2}" -f $item.Current.Name, $item.Current.ControlType.ProgrammaticName, $item.Current.IsOffscreen) } }
    }
    throw "Missing menu item $name"
}
function Wait-Named([string]$name) {
    $deadline = (Get-Date).AddSeconds(15)
    do {
        $item = Find-Named $name
        if ($item) { return $item }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $deadline)
    foreach ($w in $uia::RootElement.FindAll($scope::Children, $owner)) {
        $all = $w.FindAll($scope::Descendants, [Windows.Automation.Condition]::TrueCondition)
        foreach ($candidate in $all) {
            if ($candidate.Current.Name -like '*Edit*' -or $candidate.Current.Name -like '*Space 3*') {
                Write-Host ("DIAG name={0} offscreen={1} bounds={2}" -f $candidate.Current.Name, $candidate.Current.IsOffscreen, $candidate.Current.BoundingRectangle)
            }
        }
    }
    throw "Missing visible element '$name'"
}
function Move-To($element) {
    $rect = $element.Current.BoundingRectangle
    if ($rect.IsEmpty) { throw 'Element has no bounds' }
    $x = [int]($rect.X + $rect.Width / 2)
    $y = [int]($rect.Y + $rect.Height / 2)
    if ($PrivateDesktop) { [BrowsrContextMenuPrivateInput]::HoverAt($BrowserProcessId, $x, $y) }
    else { [void][SpaceHeadingInput]::SetCursorPos($x, $y) }
}
function Click($element) {
    Move-To $element
    if ($PrivateDesktop) {
        $element.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    } else {
        [SpaceHeadingInput]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero)
        [SpaceHeadingInput]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero)
    }
}
$window = $uia::RootElement.FindAll($scope::Children, $owner) | Where-Object { $_.Current.NativeWindowHandle -ne 0 } | Select-Object -First 1
if (!$window) { throw 'Cannot find fixture window' }
if (!$PrivateDesktop -and ![BrowsrFixtureFocus]::Select([IntPtr]$window.Current.NativeWindowHandle, $BrowserProcessId)) { throw 'Cannot focus fixture window' }
$heading = Wait-Named $CurrentHeading
if (!$PickerOnly) {
    Move-To $heading
    $edit = Wait-Named 'Edit'
    if (!$edit.Current.IsEnabled) { throw 'Edit is disabled when the heading is hovered' }
}
Click $heading
$current = Wait-MenuItem $CurrentSpace
$other = Wait-MenuItem $OtherSpace
if ($current.Current.BoundingRectangle.Top -ge $other.Current.BoundingRectangle.Top) { throw 'Space picker order changed' }
$toggle = $null
if (!$current.TryGetCurrentPattern([Windows.Automation.TogglePattern]::Pattern, [ref]$toggle) -or $toggle.Current.ToggleState -ne [Windows.Automation.ToggleState]::On) { throw 'Current Space is not checked' }
$other.GetCurrentPattern([Windows.Automation.TogglePattern]::Pattern).Toggle()
$otherHeading = Wait-Named $OtherHeading
if ($PickerOnly) { Write-Output 'PASS ordered, checked Space picker and switching'; exit 0 }
Move-To $otherHeading
$edit = Wait-Named 'Edit'
Click $edit
$field = Wait-Named 'Space name'
$field.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).SetValue($RenamedSpace)
if ($PrivateDesktop) {
    $bounds = $field.Current.BoundingRectangle
    [BrowsrContextMenuPrivateInput]::KeyAt($BrowserProcessId, [int]($bounds.X + $bounds.Width / 2), [int]($bounds.Y + $bounds.Height / 2), 13)
} else {
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
}
[void](Wait-Named $RenamedHeading)
Write-Output 'PASS heading hover, checked ordered picker, switching and rename'
