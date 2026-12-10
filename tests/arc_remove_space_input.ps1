param([Parameter(Mandatory)][int]$BrowserProcessId, [switch]$DragSpaces)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,WindowsBase
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class RemoveFixtureClick {
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr ctx);
 [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hwnd,int show);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")] public static extern void mouse_event(uint flags,int x,int y,uint data,UIntPtr extra);
 [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(System.Drawing.Point pt);
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr wnd,out uint pid);
}
'@ -ReferencedAssemblies System.Drawing
[void][RemoveFixtureClick]::SetThreadDpiAwarenessContext([IntPtr](-4))
$uia = [Windows.Automation.AutomationElement]
$scope = [Windows.Automation.TreeScope]
$owner = [Windows.Automation.PropertyCondition]::new($uia::ProcessIdProperty,$BrowserProcessId)
function Named([string]$name) { [Windows.Automation.PropertyCondition]::new($uia::NameProperty,$name) }
$until = (Get-Date).AddSeconds(18)
do {
    $window = $uia::RootElement.FindAll($scope::Children,$owner) | Where-Object {$_.Current.Name -like 'Destination*'} | Select-Object -First 1
    if ($window) { break }
    Start-Sleep -Milliseconds 200
} while ((Get-Date) -lt $until)
if (!$window) { throw 'Destination fixture window missing' }
[void][RemoveFixtureClick]::ShowWindow([IntPtr]$window.Current.NativeWindowHandle,9)
Start-Sleep -Milliseconds 300
if (![BrowsrFixtureFocus]::Select([IntPtr]$window.Current.NativeWindowHandle,$BrowserProcessId)) {throw 'Cannot focus fixture'}
Start-Sleep -Milliseconds 400
function ChipPoint($surface, [string]$name) {
    $button = [Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty,[Windows.Automation.ControlType]::Button)
    $chip = $surface.FindAll($scope::Descendants,[Windows.Automation.AndCondition]::new((Named $name),$button)) |
        Where-Object { !$_.Current.IsOffscreen } | Sort-Object { $_.Current.BoundingRectangle.Top } -Descending | Select-Object -First 1
    if (!$chip) { throw "Missing Space chip $name" }
    $b = $chip.Current.BoundingRectangle
    return [Drawing.Point]::new([int]($b.X+$b.Width/2),[int]($b.Y+$b.Height/2))
}
function CheckOwner([Drawing.Point]$point) {
    [uint32]$ownerPid=0
    [void][RemoveFixtureClick]::GetWindowThreadProcessId([RemoveFixtureClick]::WindowFromPoint($point),[ref]$ownerPid)
    if ($ownerPid -ne $BrowserProcessId) {throw "Fixture at $point is covered by PID $ownerPid"}
}
function Drag([Drawing.Point]$start,[Drawing.Point]$finish) {
    CheckOwner $start
    CheckOwner $finish
    [void][RemoveFixtureClick]::SetCursorPos($start.X,$start.Y)
    [RemoveFixtureClick]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
    try {
        for ($i=1; $i -le 10; $i++) {
            $x = $start.X + ($finish.X - $start.X) * $i / 10
            $y = $start.Y + ($finish.Y - $start.Y) * $i / 10
            [void][RemoveFixtureClick]::SetCursorPos([int]$x,[int]$y)
            Start-Sleep -Milliseconds 25
        }
    } finally {
        [RemoveFixtureClick]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
    }
    Start-Sleep -Milliseconds 350
}
function AssertOrder($surface, [string[]]$names) {
    $left = [int]::MinValue
    foreach ($name in $names) {
        $x = (ChipPoint $surface $name).X
        if ($x -le $left) {throw "Unexpected chip order: expected $names in window $($surface.Current.Name)"}
        $left=$x
    }
}
function ChipCommand([string]$name, [string]$command) {
    $point = ChipPoint $window $name
    CheckOwner $point
    [void][RemoveFixtureClick]::SetCursorPos($point.X,$point.Y)
    [RemoveFixtureClick]::mouse_event(8,0,0,0,[UIntPtr]::Zero)
    [RemoveFixtureClick]::mouse_event(16,0,0,0,[UIntPtr]::Zero)
    $until=(Get-Date).AddSeconds(8)
    do {
        foreach ($surface in $uia::RootElement.FindAll($scope::Children,$owner)) {
            $item = $surface.FindFirst($scope::Descendants,(Named $command))
            if ($item -and $item.Current.IsEnabled) {
                $item.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
                return
            }
        }
        Start-Sleep -Milliseconds 150
    } while ((Get-Date) -lt $until)
    throw "Missing $command action on $name"
}
function RenameOther([string]$newName, [string]$key) {
    ChipCommand 'Other' 'Rename Space...'
    $until=(Get-Date).AddSeconds(5)
    do {
        $field=$uia::FocusedElement
        if ($field.Current.ProcessId -eq $BrowserProcessId -and $field.Current.Name -eq 'Space name') {break}
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $until)
    if ($field.Current.ProcessId -ne $BrowserProcessId -or $field.Current.Name -ne 'Space name') {throw 'Space name field did not gain focus'}
    $field.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern).SetValue($newName)
    if ($uia::FocusedElement.Current.ProcessId -ne $BrowserProcessId) {throw 'Focus left fixture'}
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.SendKeys]::SendWait($key)
    Start-Sleep -Milliseconds 300
}
if ($DragSpaces) {
    AssertOrder $window @('Workspace','Destination','Other')
    $start = ChipPoint $window 'Workspace'
    Drag $start ([Drawing.Point]::new($start.X+25,$start.Y-55))
    AssertOrder $window @('Workspace','Destination','Other')
    Drag (ChipPoint $window 'Workspace') (ChipPoint $window 'Other')
    AssertOrder $window @('Destination','Other','Workspace')
    Drag (ChipPoint $window 'Other') (ChipPoint $window 'Destination')
    AssertOrder $window @('Other','Destination','Workspace')
    if ($window.Current.Name -notlike 'Destination*') {throw 'Reordering changed the focused page'}
    $peer = $uia::RootElement.FindAll($scope::Children,$owner) | Where-Object {$_.Current.Name -like 'Other*'} | Select-Object -First 1
    if (!$peer) {throw 'Peer window changed its focused page'}
    [void][RemoveFixtureClick]::ShowWindow([IntPtr]$peer.Current.NativeWindowHandle,9)
    Start-Sleep -Milliseconds 350
    AssertOrder $peer @('Other','Destination','Workspace')
    if (![BrowsrFixtureFocus]::Select([IntPtr]$window.Current.NativeWindowHandle,$BrowserProcessId)) {throw 'Cannot refocus fixture'}
    Start-Sleep -Milliseconds 250
    RenameOther 'Discard this name' '{ESC}'
    AssertOrder $window @('Other','Destination','Workspace')
    RenameOther 'Renamed Space' '{ENTER}'
    AssertOrder $window @('Renamed Space','Destination','Workspace')
    AssertOrder $peer @('Renamed Space','Destination','Workspace')
}
ChipCommand 'Workspace' 'Delete Space'
$until=(Get-Date).AddSeconds(8)
while ($window.FindFirst($scope::Descendants,(Named 'Workspace')) -and (Get-Date) -lt $until) {Start-Sleep -Milliseconds 100}
if ($window.FindFirst($scope::Descendants,(Named 'Workspace'))) {throw 'Deletion did not take effect'}
