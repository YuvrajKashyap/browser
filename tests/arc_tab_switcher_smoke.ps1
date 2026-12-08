# SPDX-License-Identifier: GPL-3.0-only
param([Parameter(Mandatory)][int]$BrowserProcessId, [string]$CommandCapture, [switch]$PrivateMru)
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
if ($PrivateMru) { . (Join-Path $PSScriptRoot 'private_window_input.ps1') }
function Window-Title {
    if ($PrivateMru) {
        foreach ($owned in [BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId)) {
            $label = $uia::FromHandle($owned).Current.Name
            if ($label.EndsWith(' - Browsr')) { return $label }
        }
        return ''
    }
    (Get-Process -Id $BrowserProcessId).MainWindowTitle
}
function Expect-Page([string]$Name) {
    [void](Wait-Until { (Window-Title).StartsWith("$Name -") } "Expected $Name, found $(Window-Title)")
}
Expect-Page 'AnchorHome'
$hwnd=(Get-Process -Id $BrowserProcessId).MainWindowHandle
if ($PrivateMru) {
    $hwnd = [BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId) |
        Where-Object { $uia::FromHandle($_).Current.Name.StartsWith('AnchorHome -') } | Select-Object -First 1
}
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
if (!$PrivateMru) { [void](Wait-Until { Focus-Fixture } 'Fixture window did not receive focus') }
function Owned {
    $foreground=[NativeTestInput]::GetForegroundWindow()
    if ($foreground -ne $hwnd -and ![BrowsrFixtureFocus]::Select($hwnd,$BrowserProcessId)) {
        [uint32]$other=0
        [void][NativeTestInput]::GetWindowThreadProcessId($foreground,[ref]$other)
        throw "Focus left the synthetic window for $((Get-Process -Id $other -ErrorAction SilentlyContinue).ProcessName); input stopped at $(Get-PSCallStack | ForEach-Object ScriptLineNumber)"
    }
}
function Press([int]$Key,[bool]$Down) {
    if ($PrivateMru) {
        if ($Key -eq 17) { $script:controlDown = $Down }
        if ($Key -eq 16) { $script:shiftDown = $Down }
        [BrowsrSmokeWindow]::Dispatch($hwnd,$BrowserProcessId,$Key,$Down,$false,[bool]$script:controlDown,[bool]$script:shiftDown)
        return
    }
    Owned
    $flag=if($Down){0}else{2}
    [NativeTestInput]::keybd_event($Key,0,$flag,[UIntPtr]::Zero)
}
function Release([int]$Key) {
    if ($PrivateMru) { Press $Key $false }
    else { [NativeTestInput]::keybd_event($Key,0,2,[UIntPtr]::Zero) }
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
if (!$PrivateMru) {
Chord 76
[void](Wait-Until { $uia::FocusedElement.Current.ControlType -eq $types::Edit } 'Ctrl+L did not focus an address field')
$value=$uia::FocusedElement.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value
if ($value -notmatch '/AnchorHome$') { throw 'Ctrl+L did not prefill the current address' }
Tap 27
Expect-Page 'AnchorHome'
[void](Wait-Until {
    $focused = $uia::FocusedElement
    $focused -and $focused.Current.ProcessId -eq $BrowserProcessId -and
        $focused.Current.ControlType -ne $types::Edit
} 'Escape did not return focus from the address editor')
Chord 84
[void](Wait-Until { $uia::FocusedElement.Current.ControlType -eq $types::Edit } 'Ctrl+T did not focus the command field')
$fieldBox=$uia::FocusedElement.Current.BoundingRectangle
$windowBox=$window.Current.BoundingRectangle
$namedDialog = New-Object System.Windows.Automation.PropertyCondition($uia::NameProperty,'Command bar')
$panel = Wait-Until { $window.FindFirst($all,$namedDialog) } 'Could not identify the accessible command palette.'
$panelBox = $panel.Current.BoundingRectangle
$visibleRows = @(Elements $types::Button | Where-Object {
    $r = $_.Current.BoundingRectangle
    $mid = $r.Top + $r.Height / 2
    !$_.Current.IsOffscreen -and $r.Width -gt $panelBox.Width * .6 -and
        $r.Left -ge $panelBox.Left -and $r.Right -le $panelBox.Right + 1 -and
        $mid -gt $fieldBox.Bottom -and $mid -lt $panelBox.Bottom
})
if ($visibleRows.Count -ne 5) { throw "Expected five visible command rows. Found $($visibleRows.Count)." }
$orderedRows = @($visibleRows | Sort-Object { $_.Current.BoundingRectangle.Top })
if ($orderedRows[0].Current.Name -notlike 'AnchorHome*' -or
    $orderedRows[4].Current.Name -notmatch '^Browsr Home.+Open$' -or
    @($orderedRows[0..3] | Where-Object { $_.Current.Name -match '(Archived|History|Bookmark|Command|Open)$' }).Count) {
    throw "The populated blank palette lost its four tabs or Home footer: $($orderedRows.Current.Name -join ', ')"
}
$offset=($panelBox.Left+$panelBox.Width/2)-($windowBox.Left+$windowBox.Width/2)
Write-Output "Command field '$($uia::FocusedElement.Current.Name)' at $fieldBox in window $windowBox (horizontal center offset $offset px)"
if ($CommandCapture) {
    New-Item -ItemType File -Path (Join-Path (Split-Path $CommandCapture) 'palette-open') | Out-Null
    $capture = @'
import ctypes
import sys
from tests.arc_visual_smoke import windows
from ctypes import wintypes
from PIL import ImageGrab
import time

pid, hwnd = map(int, sys.argv[1:3])
if not any(h == hwnd and title.startswith('AnchorHome -') for h, title in windows(pid)):
    raise RuntimeError('Expected the synthetic keyboard test window')
ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
left, top, width, height, row_top, row_width, row_height = map(int, sys.argv[4:11])
# Command bar is a separate owned popup layered over the browser HWND.
def owns_crop():
    for across in range(left + 2, left + width - 1, 12):
        for down in range(top + 2, top + height - 1, 12):
            owner = wintypes.DWORD()
            hit = ctypes.windll.user32.WindowFromPoint(wintypes.POINT(across, down))
            ctypes.windll.user32.GetWindowThreadProcessId(hit, ctypes.byref(owner))
            if owner.value != pid: return False
    return True
user32 = ctypes.windll.user32
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND
popup_hwnd = user32.WindowFromPoint(wintypes.POINT(left + width // 2, top + height // 2))
if not popup_hwnd or popup_hwnd == hwnd:
    raise RuntimeError('Expected a distinct owned command popup HWND')
selected = (66, 105, 70)
marker = (253, 35, 142)
deadline = time.monotonic() + 5
while True:
    if (user32.GetForegroundWindow() != hwnd or not owns_crop() or
        user32.WindowFromPoint(wintypes.POINT(left + width // 2, top + height // 2)) != popup_hwnd):
        raise RuntimeError('The fixture lost focus or the command popup changed while capturing')
    popup = ImageGrab.grab(bbox=(left, top, left+width, top+height), all_screens=True)
    if (user32.GetForegroundWindow() != hwnd or not owns_crop() or
        user32.WindowFromPoint(wintypes.POINT(left + width // 2, top + height // 2)) != popup_hwnd):
        raise RuntimeError('Focus or popup ownership changed during capture')
    row_icon = popup.crop((0, row_top - top, row_width, row_top - top + row_height))
    colors = row_icon.getcolors(row_icon.width * row_icon.height)
    match = sum(n for n, rgb in colors if all(abs(a-b) < 9 for a,b in zip(rgb,selected)))
    favicon = any(all(abs(a-b) < 12 for a,b in zip(rgb,marker)) for _,rgb in colors)
    if match >= 250 and favicon:
        popup.save(sys.argv[3])
        break
    if time.monotonic() >= deadline:
        popup.save(sys.argv[3])
        raise RuntimeError(f'Command popup did not paint selected row and favicon; tint pixels={match}, favicon={favicon}; colors {sorted(colors,reverse=True)[:5]}')
    time.sleep(.1)
'@
    $capture | python - $BrowserProcessId $hwnd.ToInt64() $CommandCapture ([int]$panelBox.Left) ([int]$panelBox.Top) ([int]$panelBox.Width) ([int]$panelBox.Height) ([int]$fieldBox.Bottom) ([int]($fieldBox.Width/4)) ([int]($fieldBox.Height*2))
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
if ((@(Tabs)).Count -ne 9) {throw "Unexpected tabs after switch: $((Tabs | ForEach-Object {$_.Current.Name}) -join ' | ')"}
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
foreach ($spec in @(@('PaletteVisitUnique','History'),@('PaletteSavedUnique','Bookmark'))) {
    $name,$source=$spec
    Chord 84
    [void](Wait-Until { $uia::FocusedElement.Current.ControlType -eq $types::Edit } 'Missing command field')
    foreach ($letter in $name.ToUpperInvariant().ToCharArray()) { Tap ([int]$letter) }
    $pattern="^$name\s+.*$source$"
    [void](Wait-Until { Elements $types::Button | Where-Object { $_.Current.Name -match $pattern } } "Missing $source suggestion")
    Tap 40
    Tap 13
    Expect-Page $name
    Chord 87
    Expect-Page 'AnchorHome'
}
$originalHandle=$hwnd
$originalWindow=$window
try {
    try { Press 17 $true; Press 16 $true; Tap 78 }
    finally {
        [NativeTestInput]::keybd_event(16,0,2,[UIntPtr]::Zero)
        [NativeTestInput]::keybd_event(17,0,2,[UIntPtr]::Zero)
    }
    $hwnd=Wait-Until {
        $candidate=[NativeTestInput]::GetForegroundWindow()
        [uint32]$owner=0
        [void][NativeTestInput]::GetWindowThreadProcessId($candidate,[ref]$owner)
        if ($candidate -ne $originalHandle -and $owner -eq $BrowserProcessId) { $candidate }
    } 'The fixture did not open its separate private window'
    $window=$uia::FromHandle($hwnd)
    foreach ($needle in @('PaletteSavedUnique','PaletteVisitUnique')) {
        Chord 84
        [void](Wait-Until { $uia::FocusedElement.Current.ControlType -eq $types::Edit } 'Missing private command field')
        foreach ($letter in $needle.ToUpperInvariant().ToCharArray()) { Tap ([int]$letter) }
        Start-Sleep -Milliseconds 600
        $leaked=@(Elements $types::Button | Where-Object { $_.Current.Name -match "^$needle\s+.*(Bookmark|History|Archived)$" })
        if ($leaked.Count) { throw "Private window exposed regular profile result $needle" }
        Tap 27
    }
    $window.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close()
} finally {
    $hwnd=$originalHandle
    $window=$originalWindow
}
[void](Wait-Until { Focus-Fixture } 'The active fixture did not recover focus after closing its private window')
Write-Output 'PASS local history and bookmarks opened from their own result rows; private window excluded both regular-profile sources.'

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
}
foreach($i in 1..8){
    $name="Recent$i"
    $row=Tabs | Where-Object {$_.Current.Name.StartsWith($name)} | Select-Object -First 1
    $row.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
    Expect-Page $name
}
$cards='Recent8,Recent7,Recent6,Recent5,Recent4'
if(!$PrivateMru -and ![BrowsrFixtureFocus]::Select($hwnd,$BrowserProcessId)){throw 'Could not focus the switcher fixture'}
try {
    Press 17 $true; Tap 9
    Read-Cards $cards; Expect-Page 'Recent8'
    foreach($i in 2..6){ Tap 9; Read-Cards $cards; Expect-Page 'Recent8' }
} finally { Release 17 }
Expect-Page 'Recent7'
Write-Output 'PASS five-card stable MRU after eight visits; six held steps wrapped; activation waited for Ctrl release'
try {
    Press 17 $true; Tap 9; Tap 9
    Read-Cards 'Recent7,Recent8,Recent6,Recent5,Recent4'
    # Windows can transfer foreground to Start on Ctrl+Escape. Always release
    # the physical key that we pressed, even if the shell owns focus now.
    Press 27 $true
    Release 27
    [void](Wait-Until { !(Recent-Names) } 'Escape did not dismiss the switcher')
} finally { Release 17 }
Expect-Page 'Recent7'
Start-Sleep -Milliseconds 350
if (!$PrivateMru) { [void](Wait-Until { Focus-Fixture } 'Could not return focus after Escape') }
try { Press 17 $true; Tap 9 } finally { Release 17 }
Expect-Page 'Recent8'
Write-Output 'PASS Escape canceled without changing tab or recency; a quick Ctrl+Tab returned to the previous tab'
try {
    Press 17 $true; Press 16 $true; Tap 9
    Read-Cards $cards; Expect-Page 'Recent8'
    Tap 9; Read-Cards $cards; Expect-Page 'Recent8'
} finally {
    Release 16
    Release 17
}
Expect-Page 'Recent5'
Write-Output 'PASS reverse traversal wrapped backward through the five recent tabs and activated on Ctrl release'
$window.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close()
if (!$PrivateMru -and [Math]::Abs($offset) -gt 2) { throw "Command palette center differs from the window center by $offset physical pixels" }
