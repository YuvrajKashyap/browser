# SPDX-License-Identifier: GPL-3.0-only
# Run on an unlocked desktop. Input and sampling require the disposable test
# window to stay in front. The test prints observed times for each trial.
param(
    [Parameter(Mandatory)][string]$Executable,
    [int]$Trials = 4
)
$ErrorActionPreference = 'Stop'
if ($Trials -lt 1 -or $Trials -gt 20) { throw 'Choose between 1 and 20 trials.' }
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BrowsrEdgeWindow {
  [StructLayout(LayoutKind.Sequential)] public struct Pt { public int x,y; }
  [StructLayout(LayoutKind.Sequential)] public struct Rect { public int l,t,r,b; }
  [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr aware);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref Pt pt);
  [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out Rect rect);
  [DllImport("user32.dll")] public static extern bool GetCursorPos(out Pt pt);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern IntPtr GetDC(IntPtr h);
  [DllImport("user32.dll")] public static extern int ReleaseDC(IntPtr h, IntPtr dc);
  [DllImport("gdi32.dll")] public static extern uint GetPixel(IntPtr h, int x, int y);
}
"@
function Assert-TestForeground {
    if ([BrowsrEdgeWindow]::GetForegroundWindow() -ne $handle) {
        throw 'Focus left the test window. Stopping desktop input.'
    }
}
function Read-Viewport {
    $process.Refresh()
    if ($process.MainWindowTitle -match '^Browsr edge QA (\d+)') {
        return [int]$Matches[1]
    }
    return 0
}
function Read-ResizeCount {
    $process.Refresh()
    if ($process.MainWindowTitle -match '^Browsr edge QA \d+ changes (\d+)') {
        return [int]$Matches[1]
    }
    throw 'Viewport history unavailable.'
}
function Read-IsPage {
    Assert-TestForeground
    $sample = [BrowsrEdgeWindow]::GetPixel($screenDc, $probeX, $probeY)
    if ($sample -eq [uint32]::MaxValue) { throw 'Windows pixel sampling failed.' }
    return (($sample -band 255) -ge 247 -and
            (($sample -shr 8) -band 255) -ge 247 -and
            (($sample -shr 16) -band 255) -ge 247)
}
function Move-AndMeasure([int]$x, [bool]$expectPage) {
    Assert-TestForeground
    $clock = [Diagnostics.Stopwatch]::StartNew()
    if (![BrowsrEdgeWindow]::SetCursorPos($x, $probeY)) { throw 'Cursor movement failed.' }
    do {
        if ((Read-IsPage) -eq $expectPage) { return $clock.ElapsedMilliseconds }
        Start-Sleep -Milliseconds 8
    } while ($clock.ElapsedMilliseconds -lt 2000)
    throw "No expected pixel transition within two seconds. Expected page = $expectPage."
}
$root = New-Item -ItemType Directory (Join-Path $env:TEMP ("browsr-edge-test-" + [guid]::NewGuid()))
$page = Join-Path $root.FullName 'viewport.html'
@"
<!doctype html><html><head><meta charset="utf-8">
<style>html {background:white;color-scheme:light}</style></head><body><script>
let changes = 0, width = innerWidth;
function record() {
  if (innerWidth !== width) { width = innerWidth; changes++; }
  document.title = 'Browsr edge QA ' + width + ' changes ' + changes;
}
record(); addEventListener('resize', record);
</script></body></html>
"@ | Set-Content -LiteralPath $page
$pageUrl = ([Uri]$page).AbsoluteUri
$profile = Join-Path $root.FullName 'profile'
$originalForeground = [BrowsrEdgeWindow]::GetForegroundWindow()
$oldDpi = [BrowsrEdgeWindow]::SetThreadDpiAwarenessContext([IntPtr](-4))
$oldPoint = New-Object BrowsrEdgeWindow+Pt
$havePoint = [BrowsrEdgeWindow]::GetCursorPos([ref]$oldPoint)
$screenDc = [IntPtr]::Zero
$process = $null
$handle = [IntPtr]::Zero
try {
    $process = Start-Process -PassThru -FilePath (Resolve-Path $Executable).Path -ArgumentList @(
        "--user-data-dir=`"$profile`"", '--new-window', '--no-first-run', '--no-default-browser-check',
        '--window-size=1100,760', $pageUrl)
    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ((Read-Viewport) -eq 0 -and $clock.Elapsed.TotalSeconds -lt 30) {
        if ($process.HasExited) { throw 'Test browser exited before its window appeared.' }
        Start-Sleep -Milliseconds 100
    }
    $anchored = Read-Viewport
    $handle = $process.MainWindowHandle
    if (!$anchored -or !$handle.ToInt64()) { throw 'Could not identify the disposable test window.' }
    [void][BrowsrEdgeWindow]::SetForegroundWindow($handle)
    Start-Sleep -Milliseconds 200
    Assert-TestForeground
    $scale = [BrowsrEdgeWindow]::GetDpiForWindow($handle) / 96.0
    $origin = New-Object BrowsrEdgeWindow+Pt
    $rect = New-Object BrowsrEdgeWindow+Rect
    if (![BrowsrEdgeWindow]::ClientToScreen($handle, [ref]$origin) -or
        ![BrowsrEdgeWindow]::GetClientRect($handle, [ref]$rect)) { throw 'No test window bounds.' }
    $probeY = $origin.y + [int]($rect.b * .62)
    $probeX = $origin.x + [int](93 * $scale)
    $edgeX = $origin.x + [int](4 * $scale)
    $awayX = $origin.x + [int]($rect.r * .70)
    [void][BrowsrEdgeWindow]::SetCursorPos($awayX, $probeY)
    $screenDc = [BrowsrEdgeWindow]::GetDC([IntPtr]::Zero)
    if ((Read-IsPage)) { throw 'The probe expected an anchored sidebar before toggling.' }
    [System.Windows.Forms.SendKeys]::SendWait('^s')
    Start-Sleep -Milliseconds 800
    $hidden = Read-Viewport
    if ($hidden -le $anchored -or !(Read-IsPage)) { throw 'Hiding the sidebar did not widen the white page.' }
    $changesBeforeHover = Read-ResizeCount
    for ($index = 1; $index -le $Trials; $index++) {
        $openTime = Move-AndMeasure $edgeX $false
        Start-Sleep -Milliseconds 350
        if ((Read-Viewport) -ne $hidden) { throw 'Opening the temporary panel resized the page.' }
        $closeTime = Move-AndMeasure $awayX $true
        Start-Sleep -Milliseconds 350
        if ((Read-Viewport) -ne $hidden) { throw 'Dismissing the temporary panel resized the page.' }
        if ((Read-ResizeCount) -ne $changesBeforeHover) { throw 'The page resized during the overlay animation.' }
        Write-Output "Trial $index | shown in $openTime ms | hidden in $closeTime ms | viewport $hidden DIP"
    }
    Assert-TestForeground
    [System.Windows.Forms.SendKeys]::SendWait('^s')
    Start-Sleep -Milliseconds 800
    if ((Read-Viewport) -ne $anchored -or (Read-IsPage)) { throw 'The keyboard toggle failed to restore the anchored width.' }
    Write-Output "PASS restored anchored viewport of $anchored DIP"
} finally {
    if ($screenDc -ne [IntPtr]::Zero) { [void][BrowsrEdgeWindow]::ReleaseDC([IntPtr]::Zero, $screenDc) }
    $stillOwnFocus = $handle -ne [IntPtr]::Zero -and [BrowsrEdgeWindow]::GetForegroundWindow() -eq $handle
    if ($havePoint -and $stillOwnFocus) { [void][BrowsrEdgeWindow]::SetCursorPos($oldPoint.x, $oldPoint.y) }
    if ($process -and !$process.HasExited) { [void]$process.CloseMainWindow() }
    if ($stillOwnFocus) { [void][BrowsrEdgeWindow]::SetForegroundWindow($originalForeground) }
    if ($oldDpi -ne [IntPtr]::Zero) { [void][BrowsrEdgeWindow]::SetThreadDpiAwarenessContext($oldDpi) }
}
