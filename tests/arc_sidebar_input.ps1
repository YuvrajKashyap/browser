# SPDX-License-Identifier: GPL-3.0-only
param([Parameter(Mandatory)][int]$BrowserProcessId,
      [Parameter(Mandatory)][string]$CaptureDirectory)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
. (Join-Path $PSScriptRoot 'read_fixture_text.ps1')
Add-Type -AssemblyName System.Windows.Forms,System.Drawing,UIAutomationClient,UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BrowsrResizeProbe {
  [StructLayout(LayoutKind.Sequential)] public struct Point { public int x,y; }
  [StructLayout(LayoutKind.Sequential)] public struct Cursor {public int size,flags; public IntPtr handle; public Point point;}
  [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
  [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr hwnd);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Point p);
  [DllImport("user32.dll")] public static extern IntPtr GetAncestor(IntPtr hwnd,uint flag);
  [DllImport("user32.dll")] public static extern IntPtr LoadCursor(IntPtr instance,IntPtr id);
  [DllImport("user32.dll")] public static extern bool GetCursorInfo(ref Cursor cursor);
  [DllImport("user32.dll")] public static extern bool GetCursorPos(out Point point);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint flags,uint x,uint y,uint data,UIntPtr extra);
}
"@
$oldDpi = [BrowsrResizeProbe]::SetThreadDpiAwarenessContext([IntPtr](-4))
$uia = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]::Descendants
$process = Get-Process -Id $BrowserProcessId
$hwnd = $process.MainWindowHandle
$window = $uia::FromHandle($hwnd)
$area = [System.Windows.Forms.Screen]::FromHandle($hwnd).WorkingArea
$scale = [BrowsrResizeProbe]::GetDpiForWindow($hwnd)/96.0
function Move-WithinFixture([int]$x,[int]$y) {
    $pt = New-Object BrowsrResizeProbe+Point
    $pt.x=$x; $pt.y=$y
    if ((![BrowsrFixtureFocus]::Select($hwnd, $BrowserProcessId)) -or
        [BrowsrResizeProbe]::GetAncestor([BrowsrResizeProbe]::WindowFromPoint($pt),2) -ne $hwnd) {
        throw 'Another window overlaps the synthetic sidebar.'
    }
    [void][BrowsrResizeProbe]::SetCursorPos($x,$y)
}
function Read-FavoriteGrid {
    $all = $window.FindAll($scope,[System.Windows.Automation.Condition]::TrueCondition)
    $tiles = @($all | Where-Object {
        $b=$_.Current.BoundingRectangle
        $b.Left -ge $area.Left -and $b.Right -lt $area.Left+390*$scale -and
        $b.Top -gt $area.Top+17*$scale -and $b.Bottom -lt $area.Top+267*$scale -and
        $b.Width -ge 43*$scale -and $b.Width -lt 105*$scale -and
        $b.Height -ge 30*$scale -and $b.Height -lt 60*$scale
    } | ForEach-Object { $_.Current.BoundingRectangle } | Sort-Object Left,Top -Unique)
    $rows = @($tiles | Group-Object Top | Where-Object {$_.Count -ge 3})
    return @($rows | ForEach-Object {$_.Count})
}
function Read-TooltipArea {
    $bit = New-Object Drawing.Bitmap 300,175
    $g = [Drawing.Graphics]::FromImage($bit)
    try {$g.CopyFromScreen([int]$b.Left-75,[int]$b.Top-115,0,0,$bit.Size)}
    finally {$g.Dispose()}
    return $bit
}
try {
    if (!$process.MainWindowTitle.StartsWith('Browsr visual fixture /site/')) { throw 'Expected the synthetic favorite window.' }
    $activator = New-Object -ComObject WScript.Shell
    [void]$activator.AppActivate($process.Id)
    if (![BrowsrFixtureFocus]::Select($hwnd,$process.Id)) {throw 'No fixture focus.'}
    $name = New-Object System.Windows.Automation.PropertyCondition($uia::NameProperty,'Add')
    $buttons = @($window.FindAll($scope,$name) | Where-Object { $_.Current.ControlType -eq [System.Windows.Automation.ControlType]::Button -and !$_.Current.IsOffscreen })
    if ($buttons.Count -ne 1) {throw "Found $($buttons.Count) visible Add buttons."}
    $b=$buttons[0].Current.BoundingRectangle
    Move-WithinFixture ($area.Left+$area.Width*.5) ($area.Top+$area.Height*.5)
    Start-Sleep -Milliseconds 500
    $beforeTip=Read-TooltipArea
    Move-WithinFixture ($b.Left+$b.Width/2) ($b.Top+$b.Height/2)
    Start-Sleep -Milliseconds 1600
    $ptr=New-Object BrowsrResizeProbe+Point
    [void][BrowsrResizeProbe]::GetCursorPos([ref]$ptr)
    $under=$uia::FromPoint([Windows.Point]::new($ptr.x,$ptr.y))
    Write-Output "Add bounds $b, native cursor ($($ptr.x),$($ptr.y)), accessible target '$($under.Current.Name)'"
    $end = (Get-Date).AddSeconds(5)
    do {
        if ([BrowsrResizeProbe]::GetForegroundWindow() -ne $hwnd) {throw 'The tooltip fixture lost focus.'}
        Start-Sleep -Milliseconds 120
        $current=Read-TooltipArea
        $changed=0
        for ($tx=0;$tx -lt $current.Width;$tx+=3) {for ($ty=0;$ty -lt $current.Height;$ty+=3) {
            if ($tx -ge 70 -and $tx -lt 75+$b.Width+5 -and $ty -ge 111 -and $ty -lt 115+$b.Height+5) {continue}
            if ([Math]::Abs($current.GetPixel($tx,$ty).GetBrightness()-$beforeTip.GetPixel($tx,$ty).GetBrightness()) -gt .1) {$changed++}
        }}
        $current.Save((Join-Path $CaptureDirectory 'add-tooltip.png'))
        if ($changed -gt 70) {$current.Dispose();break}
        $current.Dispose()
    } while ((Get-Date) -lt $end)
    $beforeTip.Dispose()
    $paintedTip = Get-FixtureImageText (Join-Path $CaptureDirectory 'add-tooltip.png')
    $tooltipObserved = $changed -gt 70 -and $paintedTip -match '\bAdd\b'
    if ($tooltipObserved) {Write-Output 'PASS Footer Add hover painted a tooltip'}
    else {Write-Warning "Expected Add at $b. Windows read '$paintedTip'. Changed samples $changed"}
    $y=[int]($area.Top+$area.Height*.68)
    $before=@(Read-FavoriteGrid)
    if (($before -join ',') -ne '3,3,3,3') {throw "Expected a 12-Favorite grid with three columns. Counts: $before"}
    $resizeCursor = [BrowsrResizeProbe]::LoadCursor([IntPtr]::Zero,[IntPtr]32644)
    $match=$null
    for ($x=[int]($area.Left+190*$scale); $x -lt $area.Left+245*$scale; $x+=2) {
        Move-WithinFixture $x $y
        Start-Sleep -Milliseconds 15
        $info=New-Object BrowsrResizeProbe+Cursor
        $info.size=[Runtime.InteropServices.Marshal]::SizeOf($info)
        if ([BrowsrResizeProbe]::GetCursorInfo([ref]$info) -and $info.handle -eq $resizeCursor) { $match=$x; break }
    }
    if ($null -eq $match) {throw 'Could not find the anchored resize handle.'}
    [BrowsrResizeProbe]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
    try { for ($i=1;$i -le 15;$i++) {Move-WithinFixture ($match+$i*7*$scale) $y; Start-Sleep -Milliseconds 20} }
    finally {[BrowsrResizeProbe]::mouse_event(4,0,0,0,[UIntPtr]::Zero)}
    Start-Sleep -Milliseconds 400
    $after = @(Read-FavoriteGrid)
    if (($after -join ',') -ne '4,4,4') {throw "Expected four Favorites per row after resize. Counts: $after"}
    $process.Refresh()
    if (!$process.MainWindowTitle.StartsWith('Browsr visual fixture /site/8')) {throw 'Resizing changed the selected favorite.'}
    Write-Output 'PASS Dragging the anchored sidebar reflowed all twelve Favorites from three to four columns, retaining the active page'
    if (!$tooltipObserved) {throw 'Footer Add tooltip was not observed.'}
} finally {
    if ($oldDpi -ne [IntPtr]::Zero) {[void][BrowsrResizeProbe]::SetThreadDpiAwarenessContext($oldDpi)}
}
