# SPDX-License-Identifier: GPL-3.0-only
param([Parameter(Mandatory)][int]$BrowserProcessId, [string]$CommandCapture)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class NativeTestInput {
 [StructLayout(LayoutKind.Sequential)] public struct Point { public int x, y; }
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
 [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Point point);
 [DllImport("user32.dll")] public static extern bool GetCursorPos(out Point point);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
 [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr hwnd);
 [DllImport("user32.dll")] public static extern void mouse_event(uint flags,uint x,uint y,uint data,UIntPtr extra);
 [DllImport("user32.dll")] public static extern void keybd_event(byte vk,byte scan,uint flags,UIntPtr extra);
}
"@
[void][NativeTestInput]::SetThreadDpiAwarenessContext([IntPtr](-4))
$uia = [System.Windows.Automation.AutomationElement]
$types = [System.Windows.Automation.ControlType]
$all = [System.Windows.Automation.TreeScope]::Descendants
function Wait-Until([scriptblock]$Check,[string]$Message) {
    $end=(Get-Date).AddSeconds(10)
    do { $value=& $Check; if($value){return $value}; Start-Sleep -Milliseconds 100 } while((Get-Date) -lt $end)
    throw $Message
}
function Window-Title { (Get-Process -Id $BrowserProcessId).MainWindowTitle }
function Expect-Page([string]$Name) {
    [void](Wait-Until { (Window-Title).StartsWith("$Name -") } "Expected $Name, found $(Window-Title)")
}
Expect-Page 'AnchorHome'
$hwnd=(Get-Process -Id $BrowserProcessId).MainWindowHandle
$window=$uia::FromHandle($hwnd)
function Focus-Fixture {
    if ([BrowsrFixtureFocus]::Select($hwnd,$BrowserProcessId)) { return $true }
    # Windows may keep Start foreground after Ctrl+Esc. Click only exposed,
    # empty fixture content, after confirming its actual native process owner.
    $r=$window.Current.BoundingRectangle
    $p=New-Object NativeTestInput+Point
    $p.x=[int]($r.Left+$r.Width*0.8); $p.y=[int]($r.Top+$r.Height*0.3)
    [uint32]$owner=0
    [void][NativeTestInput]::GetWindowThreadProcessId([NativeTestInput]::WindowFromPoint($p),[ref]$owner)
    if($owner -ne $BrowserProcessId){return $false}
    $prior=New-Object NativeTestInput+Point
    [void][NativeTestInput]::GetCursorPos([ref]$prior)
    try {
        [void][NativeTestInput]::SetCursorPos($p.x,$p.y)
        [NativeTestInput]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
        [NativeTestInput]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
    } finally { [void][NativeTestInput]::SetCursorPos($prior.x,$prior.y) }
    return [NativeTestInput]::GetForegroundWindow() -eq $hwnd
}
[void](Wait-Until { Focus-Fixture } 'Fixture window did not receive focus')
function Owned {
    $foreground=[NativeTestInput]::GetForegroundWindow()
    if ($foreground -ne $hwnd -and ![BrowsrFixtureFocus]::Select($hwnd,$BrowserProcessId)) {
        [uint32]$other=0
        [void][NativeTestInput]::GetWindowThreadProcessId($foreground,[ref]$other)
        throw "Focus left the synthetic window for $((Get-Process -Id $other -ErrorAction SilentlyContinue).ProcessName); input stopped at $(Get-PSCallStack | ForEach-Object ScriptLineNumber)"
    }
}
function Press([int]$Key,[bool]$Down) {
    Owned
    $flag=if($Down){0}else{2}
    [NativeTestInput]::keybd_event($Key,0,$flag,[UIntPtr]::Zero)
}
function Tap([int]$Key) { Press $Key $true; Press $Key $false }
function Elements($Type) {
    $where=New-Object System.Windows.Automation.PropertyCondition($uia::ControlTypeProperty,$Type)
    $window.FindAll($all,$where)
}
function Tabs { Elements $types::TabItem }
function Recent-Names {
    $side=(Tabs | Select-Object -First 1).Current.BoundingRectangle.Right
    $labels=Elements $types::Text | Where-Object {
        $_.Current.Name -match '^Recent[1-8]$' -and !$_.Current.IsOffscreen -and
        $_.Current.BoundingRectangle.Left -gt $side
    } | Sort-Object { $_.Current.BoundingRectangle.Left }
    return (($labels | ForEach-Object { $_.Current.Name }) -join ',')
}
function Read-Cards([string]$Expected) {
    try { [void](Wait-Until { (Recent-Names) -eq $Expected } "Expected $Expected") }
    catch {
        $snapshot = @(Elements $types::Text | Where-Object {$_.Current.Name -match 'Recent'} |
            ForEach-Object { "$($_.Current.Name)@$($_.Current.BoundingRectangle.Left),$($_.Current.BoundingRectangle.Top)" })
        throw "Wrong recent cards. Visible page $(Window-Title). Text nodes $($snapshot -join ' | '). Expected $Expected"
    }
}
function Chord([int]$Key) {
    try { Press 17 $true; Tap $Key } finally { [NativeTestInput]::keybd_event(17,0,2,[UIntPtr]::Zero) }
}
Chord 76
[void](Wait-Until { $uia::FocusedElement.Current.ControlType -eq $types::Edit } 'Ctrl+L did not focus an address field')
$value=$uia::FocusedElement.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value
if ($value -notmatch '/AnchorHome$') { throw 'Ctrl+L did not prefill the current address' }
Tap 27
Expect-Page 'AnchorHome'
Chord 84
[void](Wait-Until { $uia::FocusedElement.Current.ControlType -eq $types::Edit } 'Ctrl+T did not focus the command field')
$fieldBox=$uia::FocusedElement.Current.BoundingRectangle
$windowBox=$window.Current.BoundingRectangle
$offset=($fieldBox.Left+$fieldBox.Width/2)-($windowBox.Left+$windowBox.Width/2)
Write-Output "Command field '$($uia::FocusedElement.Current.Name)' at $fieldBox in window $windowBox (horizontal center offset $offset px)"
if ($CommandCapture) {
    $capture = @'
import ctypes
import sys
from tests.arc_visual_smoke import print_window, windows

pid, hwnd = map(int, sys.argv[1:3])
if not any(h == hwnd and title.startswith('AnchorHome -') for h, title in windows(pid)):
    raise RuntimeError('Expected the synthetic keyboard test window')
ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
image = print_window(hwnd)
image.save(sys.argv[3])
x, y, width, height = map(int, sys.argv[4:8])
row_icon = image.crop((x, y, x + width, y + height))
marker = (253, 35, 142)
if not any(all(abs(a-b) < 12 for a, b in zip(color, marker))
           for _, color in row_icon.getcolors(row_icon.width * row_icon.height)):
    raise RuntimeError('The selected command suggestion did not paint its page favicon')
'@
    $capture | python - $BrowserProcessId $hwnd.ToInt64() $CommandCapture ([int]($fieldBox.Left-$windowBox.Left)) ([int]($fieldBox.Bottom-$windowBox.Top)) ([int]($fieldBox.Width/4)) ([int]($fieldBox.Height*2))
    if ($LASTEXITCODE) { throw 'Could not capture the synthetic command field.' }
}
foreach ($letter in 'QUASARUNSEEN'.ToCharArray()) { Tap ([int]$letter) }
[void](Wait-Until { Elements $types::Button | Where-Object {$_.Current.Name -match '^quasarunseen\s+.*Search$'} } 'An unfamiliar single word should use the profile search engine')
Chord 65
Tap 8
Tap 9
[void](Wait-Until { Elements $types::Button | Where-Object {$_.Current.Name -match '^Downloads\s+.*Command$'} } 'Tab in an empty command bar did not list available commands')
foreach ($letter in 'DOWNLOAD'.ToCharArray()) { Tap ([int]$letter) }
[void](Wait-Until { Elements $types::Button | Where-Object {$_.Current.Name -match '^Downloads\s+.*Command$'} } 'Could not filter the available commands')
Tap 27
[void](Wait-Until { $uia::FocusedElement.Current.ControlType -eq $types::Edit -and !$uia::FocusedElement.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value } 'Escape did not return from actions to the empty command bar')
foreach ($letter in 'CATALOGUECODE'.ToCharArray()) { Tap ([int]$letter) }
[void](Wait-Until { Elements $types::Button | Where-Object {$_.Current.Name -match '^Recent7\s+.*Switch to Tab$'} } 'Command search failed to match the open tab by its address')
Expect-Page 'AnchorHome'
Tap 40
Tap 13
Expect-Page 'Recent7'
if ((@(Tabs)).Count -ne 9) {throw 'Switch to an address match duplicated an open tab'}
Chord 84
[void](Wait-Until { $uia::FocusedElement.Current.ControlType -eq $types::Edit } 'Command field did not reopen')
Tap 9
foreach ($letter in 'HISTORY'.ToCharArray()) { Tap ([int]$letter) }
[void](Wait-Until { Elements $types::Button | Where-Object {$_.Current.Name -match '^History\s+.*Command$'} } 'History command was missing')
Tap 13
[void](Wait-Until { (Window-Title) -match '^History -' } 'Selected command did not open native history')
Chord 87
Expect-Page 'Recent7'
(Tabs | Where-Object { $_.Current.Name.StartsWith('AnchorHome') } | Select-Object -First 1).GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
Expect-Page 'AnchorHome'
Write-Output 'PASS Ctrl+L prefilled the address; Ctrl+T matched a URL fragment and switched to its existing tab'
Chord 84
[void](Wait-Until { $uia::FocusedElement.Current.ControlType -eq $types::Edit } 'Command field did not open for archive search')
foreach ($letter in 'ARCHIVEDFIXTURE'.ToCharArray()) { Tap ([int]$letter) }
[void](Wait-Until { Elements $types::Button | Where-Object {$_.Current.Name -match '^ArchivedFixture\s+.*Archived$'} } 'Command bar did not return a matching Library archive entry')
Expect-Page 'AnchorHome'
Tap 40
Tap 13
Expect-Page 'ArchivedFixture'
Chord 87
Expect-Page 'AnchorHome'
Write-Output 'PASS command search restored the selected archive entry into its Space'
$anchor=Tabs | Where-Object { $_.Current.Name.StartsWith('AnchorHome') } | Select-Object -First 1
$link=Wait-Until { Elements $types::Hyperlink | Where-Object {$_.Current.Name -eq 'Navigate inside this pin'} | Select-Object -First 1 } 'Synthetic pin navigation link did not appear'
if(!$anchor -or !$link){throw 'Missing synthetic pin or same-host link'}
$link.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
Expect-Page 'AnchorAway'
$bounds=$anchor.Current.BoundingRectangle
$dpi=[NativeTestInput]::GetDpiForWindow($hwnd)/96
$point=New-Object NativeTestInput+Point
$point.x=[int]($bounds.Left+16*$dpi)
$point.y=[int]($bounds.Top+$bounds.Height/2)
[uint32]$owner=0
[void][NativeTestInput]::GetWindowThreadProcessId([NativeTestInput]::WindowFromPoint($point),[ref]$owner)
if($owner -ne $BrowserProcessId){throw 'Target pin favicon is obscured'}
$old=New-Object NativeTestInput+Point
[void][NativeTestInput]::GetCursorPos([ref]$old)
try {
    if(![BrowsrFixtureFocus]::Select($hwnd,$BrowserProcessId)){throw 'Could not focus the synthetic pin'}
    Owned
    [void][NativeTestInput]::SetCursorPos($point.x,$point.y)
    [NativeTestInput]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
    [NativeTestInput]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
    Expect-Page 'AnchorHome'
} finally { [void][NativeTestInput]::SetCursorPos($old.x,$old.y) }
if((@(Tabs)).Count -ne 9){throw 'Pin home added or lost a tab'}
Write-Output 'PASS same-host link stayed in its original pin; clicking the favicon restored its saved home in place'
foreach($i in 1..8){
    $name="Recent$i"
    $row=Tabs | Where-Object {$_.Current.Name.StartsWith($name)} | Select-Object -First 1
    $row.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    Expect-Page $name
}
$cards='Recent8,Recent7,Recent6,Recent5,Recent4'
if(![BrowsrFixtureFocus]::Select($hwnd,$BrowserProcessId)){throw 'Could not focus the switcher fixture'}
try {
    Press 17 $true; Tap 9
    Read-Cards $cards; Expect-Page 'Recent8'
    foreach($i in 2..6){ Tap 9; Read-Cards $cards; Expect-Page 'Recent8' }
} finally { [NativeTestInput]::keybd_event(17,0,2,[UIntPtr]::Zero) }
Expect-Page 'Recent7'
Write-Output 'PASS five-card stable MRU after eight visits; six held steps wrapped; activation waited for Ctrl release'
try {
    Press 17 $true; Tap 9; Tap 9
    Read-Cards 'Recent7,Recent8,Recent6,Recent5,Recent4'
    # Windows can transfer foreground to Start on Ctrl+Escape. Always release
    # the physical key that we pressed, even if the shell owns focus now.
    Press 27 $true
    [NativeTestInput]::keybd_event(27,0,2,[UIntPtr]::Zero)
    [void](Wait-Until { !(Recent-Names) } 'Escape did not dismiss the switcher')
} finally { [NativeTestInput]::keybd_event(17,0,2,[UIntPtr]::Zero) }
Expect-Page 'Recent7'
Start-Sleep -Milliseconds 350
[void](Wait-Until { Focus-Fixture } 'Could not return focus after Escape')
try { Press 17 $true; Tap 9 } finally { [NativeTestInput]::keybd_event(17,0,2,[UIntPtr]::Zero) }
Expect-Page 'Recent8'
Write-Output 'PASS Escape canceled without changing tab or recency; a quick Ctrl+Tab returned to the previous tab'
$window.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close()
if ([Math]::Abs($offset) -gt 2) { throw "Command field center differs from the window center by $offset physical pixels" }
