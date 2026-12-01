# SPDX-License-Identifier: GPL-3.0-only
# Run on an unlocked desktop. Input and sampling require the disposable test
# window to stay in front. The test prints observed times for each trial.
param(
    [Parameter(Mandatory)][string]$Executable,
    [int]$Trials = 4,
    [string]$CaptureDirectory
)
$ErrorActionPreference = 'Stop'
if ($Trials -lt 1 -or $Trials -gt 20) { throw 'Choose between 1 and 20 trials.' }
. (Join-Path $PSScriptRoot "focus_fixture_window.ps1")
Add-Type -AssemblyName System.Windows.Forms,UIAutomationClient,UIAutomationTypes,WindowsBase
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BrowsrEdgeWindow {
  [StructLayout(LayoutKind.Sequential)] public struct Pt { public int x,y; }
  [StructLayout(LayoutKind.Sequential)] public struct Rect { public int l,t,r,b; }
  [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr aware);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Pt point);
  [DllImport("user32.dll")] public static extern IntPtr GetAncestor(IntPtr h, uint flag);
  [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extra);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref Pt pt);
  [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out Rect rect);
  [DllImport("user32.dll")] public static extern bool GetCursorPos(out Pt pt);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern IntPtr GetDC(IntPtr h);
  [DllImport("user32.dll")] public static extern int ReleaseDC(IntPtr h, IntPtr dc);
  [DllImport("gdi32.dll")] public static extern uint GetPixel(IntPtr h, int x, int y);
  [DllImport("gdi32.dll")] public static extern IntPtr CreateCompatibleDC(IntPtr h);
  [DllImport("gdi32.dll")] public static extern IntPtr CreateCompatibleBitmap(IntPtr h, int w, int d);
  [DllImport("gdi32.dll")] public static extern IntPtr SelectObject(IntPtr dc, IntPtr obj);
  [DllImport("gdi32.dll")] public static extern bool BitBlt(IntPtr dst, int x, int y, int w, int h, IntPtr src, int sx, int sy, int rop);
  [DllImport("gdi32.dll")] public static extern bool DeleteDC(IntPtr h);
  [DllImport("gdi32.dll")] public static extern bool DeleteObject(IntPtr h);

  // Read both probes from the same frame and report the longest sample. The
  // near-edge probe distinguishes first motion from travel to the Arc probe.
  public static long[] Measure(IntPtr owner, IntPtr screen, int pointerX, int y,
                               int nearX, int targetX, bool page) {
    int width = targetX - nearX + 1;
    IntPtr mem = CreateCompatibleDC(screen);
    IntPtr bitmap = CreateCompatibleBitmap(screen, width, 1);
    IntPtr old = SelectObject(mem, bitmap);
    try {
      if (mem == IntPtr.Zero || bitmap == IntPtr.Zero || old == IntPtr.Zero)
        throw new Exception("Could not allocate two-point screen sampler");
      var timer = System.Diagnostics.Stopwatch.StartNew();
      if (GetForegroundWindow() != owner || !SetCursorPos(pointerX, y))
        throw new Exception("The test window could not receive the pointer");
      long near = -1, target = -1, longest = 0;
      while (timer.ElapsedMilliseconds < 2000) {
        if (GetForegroundWindow() != owner) throw new Exception("Focus left the fixture");
        long start = timer.ElapsedMilliseconds;
        if (!BitBlt(mem, 0, 0, width, 1, screen, nearX, y, 0x00CC0020))
          throw new Exception("Screen sample failed");
        uint a = GetPixel(mem, 0, 0), b = GetPixel(mem, width - 1, 0);
        if (a == UInt32.MaxValue || b == UInt32.MaxValue)
          throw new Exception("Color read failed");
        long now = timer.ElapsedMilliseconds;
        longest = Math.Max(longest, now - start);
        if (near < 0 && IsWhite(a) == page) near = now;
        if (target < 0 && IsWhite(b) == page) target = now;
        if (near >= 0 && target >= 0) return new long[] { near, target, longest };
        System.Threading.Thread.Sleep(4);
      }
      Pt pointer;
      GetCursorPos(out pointer);
      uint lastNear = GetPixel(screen, nearX, y);
      uint lastTarget = GetPixel(screen, targetX, y);
      throw new Exception(String.Format(
          "Sidebar {0} missed its deadline. Requested pointer ({1},{2}), actual ({3},{4}), " +
          "near and far probe colors {5:X6}/{6:X6}, first crossings {7}/{8} ms, longest sample {9} ms.",
          page ? "dismissal" : "reveal", pointerX, y, pointer.x, pointer.y, lastNear, lastTarget, near, target, longest));
    } finally {
      if (old != IntPtr.Zero) SelectObject(mem, old);
      if (bitmap != IntPtr.Zero) DeleteObject(bitmap);
      if (mem != IntPtr.Zero) DeleteDC(mem);
    }
  }
  static bool IsWhite(uint c) {
    return (c & 255) >= 247 && ((c >> 8) & 255) >= 247 && ((c >> 16) & 255) >= 247;
  }
}
"@
function Assert-TestForeground {
    if ([BrowsrEdgeWindow]::GetForegroundWindow() -ne $handle) {
        $activeHandle = [BrowsrEdgeWindow]::GetForegroundWindow()
        $element = [System.Windows.Automation.AutomationElement]::FromHandle($activeHandle)
        throw "Focus left the test window ($handle). Foreground HWND $activeHandle (PID $($element.Current.ProcessId)). Stage $stageName."
    }
}
function Select-TestForeground {
    $deadline = (Get-Date).AddSeconds(8)
    do {
        [void]$activator.AppActivate($process.Id)
        [void][BrowsrFixtureFocus]::Select($handle, $process.Id)
        if ([BrowsrEdgeWindow]::GetForegroundWindow() -ne $handle) {
            # Windows Search can retain foreground permission. Click only a
            # verified, unobscured, empty part of our own fixture title bar.
            $activation = New-Object BrowsrEdgeWindow+Pt
            $client = New-Object BrowsrEdgeWindow+Rect
            if ([BrowsrEdgeWindow]::GetClientRect($handle, [ref]$client)) {
                $activation.x = [int]($client.r * .35)
                $activation.y = 16
                if ([BrowsrEdgeWindow]::ClientToScreen($handle, [ref]$activation) -and
                    [BrowsrEdgeWindow]::GetAncestor([BrowsrEdgeWindow]::WindowFromPoint($activation), 2) -eq $handle) {
                    [void][BrowsrEdgeWindow]::SetCursorPos($activation.x,$activation.y)
                    [BrowsrEdgeWindow]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
                    [BrowsrEdgeWindow]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
                }
            }
        }
        Start-Sleep -Milliseconds 200
        if ([BrowsrEdgeWindow]::GetForegroundWindow() -eq $handle) { break }
    } while ((Get-Date) -lt $deadline)
    Assert-TestForeground
}
function Get-FrameControl([string]$Pattern) {
    $uia = [System.Windows.Automation.AutomationElement]
    $type = New-Object System.Windows.Automation.PropertyCondition($uia::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::Button)
    $window = $uia::FromHandle($handle)
    $visible = @($window.FindAll([System.Windows.Automation.TreeScope]::Descendants, $type) |
        Where-Object { !$_.Current.IsOffscreen -and $_.Current.BoundingRectangle.Width -gt 0 })
    $foundControls = @($visible | Where-Object { $_.Current.Name -match $Pattern })
    if ($foundControls.Count -ne 1) {
        $labels = @($visible | ForEach-Object { $_.Current.Name } |
            Where-Object { $_ -match 'menu|tabs|sidebar' }) -join ', '
        throw "Expected one visible frame control for $Pattern, found $($foundControls.Count). Available: $labels"
    }
    return $foundControls[0]
}
function Click-FrameControl([string]$Pattern) {
    $button = Get-FrameControl $Pattern
    $box = $button.Current.BoundingRectangle
    $pt = New-Object BrowsrEdgeWindow+Pt
    $pt.x = [int]($box.Left + $box.Width / 2)
    $pt.y = [int]($box.Top + $box.Height / 2)
    Assert-TestForeground
    if ([BrowsrEdgeWindow]::GetAncestor([BrowsrEdgeWindow]::WindowFromPoint($pt), 2) -ne $handle) {
        throw "Fixture control $Pattern is covered by another window."
    }
    [void][BrowsrEdgeWindow]::SetCursorPos($pt.x,$pt.y)
    [BrowsrEdgeWindow]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
    [BrowsrEdgeWindow]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
}
function Save-Frame([string]$Stage) {
    if (!$CaptureDirectory) { return }
    $capturePath = (Join-Path $CaptureDirectory "$Stage.png")
    Select-TestForeground
    & python -m tests.arc_folded_capture $process.Id $handle.ToInt64() $capturePath
    if ($LASTEXITCODE -ne 0) { throw "The $Stage capture failed." }
    Select-TestForeground
}
function Check-FramePair([string]$TogglePattern) {
    [void](Get-FrameControl '^Browsr menu$')
    [void](Get-FrameControl $TogglePattern)
    $split = (Get-FrameControl '^Open tab in split view$').Current.BoundingRectangle
    $window = [System.Windows.Automation.AutomationElement]::FromHandle($handle).Current.BoundingRectangle
    if (($split.Left + $split.Width / 2 - $window.Left) / $window.Width -lt .65 -or
        ($split.Top - $window.Top) -gt 60 * $scale) {
        throw "Split control appeared outside the trailing toolbar in state $stageName at $split."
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
    [BrowsrEdgeWindow]::Measure($handle, $screenDc, $x, $probeY, $nearX, $probeX, $expectPage)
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
    if ($CaptureDirectory) {
        $CaptureDirectory = (New-Item -ItemType Directory -Path $CaptureDirectory).FullName
    }
    $sizeFlag = if ($CaptureDirectory) { '--start-maximized' } else { '--window-size=1100,760' }
    $process = Start-Process -PassThru -FilePath (Resolve-Path $Executable).Path -ArgumentList @(
        "--user-data-dir=`"$profile`"", '--new-window', '--no-first-run', '--no-default-browser-check',
        $sizeFlag, '--force-renderer-accessibility', '--lang=en-US', $pageUrl)
    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ((Read-Viewport) -eq 0 -and $clock.Elapsed.TotalSeconds -lt 30) {
        if ($process.HasExited) { throw 'Test browser exited before its window appeared.' }
        Start-Sleep -Milliseconds 100
    }
    $anchored = Read-Viewport
    $handle = $process.MainWindowHandle
    if (!$anchored -or !$handle.ToInt64()) { throw 'Could not identify the disposable test window.' }
    $stageName = 'initial focus'
    $activator = New-Object -ComObject WScript.Shell
    Select-TestForeground
    $scale = [BrowsrEdgeWindow]::GetDpiForWindow($handle) / 96.0
    $origin = New-Object BrowsrEdgeWindow+Pt
    $rect = New-Object BrowsrEdgeWindow+Rect
    if (![BrowsrEdgeWindow]::ClientToScreen($handle, [ref]$origin) -or
        ![BrowsrEdgeWindow]::GetClientRect($handle, [ref]$rect)) { throw 'No test window bounds.' }
    $probeY = $origin.y + [int]($rect.b * .62)
    $nearX = $origin.x + [int](24 * $scale)
    $probeX = $origin.x + [int](93 * $scale)
    $edgeX = $origin.x + [int](4 * $scale)
    $awayX = $origin.x + [int](433 * $scale)  # Recorded exit point at 144 DPI.
    [void][BrowsrEdgeWindow]::SetCursorPos($awayX, $probeY)
    $screenDc = [BrowsrEdgeWindow]::GetDC([IntPtr]::Zero)
    if ((Read-IsPage)) { throw 'The probe expected an anchored sidebar before toggling.' }
    $stageName = 'anchored'
    Check-FramePair '^Collapse (vertical )?tabs'
    Save-Frame 'anchored'
    [System.Windows.Forms.SendKeys]::SendWait('^s')
    Start-Sleep -Milliseconds 800
    $stageName = 'folded'
    Check-FramePair '^Expand (vertical )?tabs'
    $paintWait = (Get-Date).AddSeconds(3)
    do {
        $hidden = Read-Viewport
        $white = Read-IsPage
        if ($hidden -gt $anchored -and $white) { break }
        Start-Sleep -Milliseconds 50
    } while ((Get-Date) -lt $paintWait)
    if ($hidden -le $anchored -or !$white) {
        throw "After Ctrl+S the viewport measured $hidden DIP (anchored $anchored); white at ($probeX,$probeY): $white."
    }
    Save-Frame 'folded'
    Click-FrameControl '^Browsr menu$'
    $uia = [System.Windows.Automation.AutomationElement]
    $menuType = New-Object System.Windows.Automation.PropertyCondition($uia::ControlTypeProperty,
        [System.Windows.Automation.ControlType]::MenuItem)
    $owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty, $process.Id)
    $deadline = (Get-Date).AddSeconds(5)
    do {
        $settings = @($uia::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $owned) |
            ForEach-Object { $_.FindAll([System.Windows.Automation.TreeScope]::Descendants, $menuType) } |
            Where-Object { $_.Current.Name -match '^Settings' -and !$_.Current.IsOffscreen })
        if ($settings.Count) { break }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $deadline)
    if (!$settings.Count) { throw 'Folded menu failed to show the native Settings command.' }
    if ($uia::FocusedElement.Current.ProcessId -ne $process.Id) { throw 'Focus left fixture menu.' }
    [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
    Start-Sleep -Milliseconds 150
    $changesBeforeHover = Read-ResizeCount
    for ($index = 1; $index -le $Trials; $index++) {
        $openTime = Move-AndMeasure $edgeX $false
        Start-Sleep -Milliseconds 350
        if ((Read-Viewport) -ne $hidden) { throw 'Opening the temporary panel resized the page.' }
        Check-FramePair '^Expand (vertical )?tabs'
        if ($index -eq 1) { Save-Frame 'hover' }
        $closeTime = Move-AndMeasure $awayX $true
        Start-Sleep -Milliseconds 350
        if ((Read-Viewport) -ne $hidden) { throw 'Dismissing the temporary panel resized the page.' }
        if ((Read-ResizeCount) -ne $changesBeforeHover) { throw 'The page resized during the overlay animation.' }
        Write-Output "Trial $index | shown $($openTime[1]) ms (near $($openTime[0])) | hidden $($closeTime[1]) ms (near $($closeTime[0])) | longest sample $([Math]::Max($openTime[2], $closeTime[2])) ms | viewport $hidden DIP"
    }
    Assert-TestForeground
    [System.Windows.Forms.SendKeys]::SendWait('^s')
    Start-Sleep -Milliseconds 800
    if ((Read-Viewport) -ne $anchored -or (Read-IsPage)) { throw 'The keyboard toggle failed to restore the anchored width.' }
    Check-FramePair '^Collapse (vertical )?tabs'
    Click-FrameControl '^Collapse (vertical )?tabs'
    Start-Sleep -Milliseconds 800
    Click-FrameControl '^Expand (vertical )?tabs'
    Start-Sleep -Milliseconds 800
    if ((Read-Viewport) -ne $anchored) { throw 'The frame buttons failed to restore the anchored width.' }
    Check-FramePair '^Collapse (vertical )?tabs'
    Save-Frame 'reopened'
    Write-Output "PASS menu, frame buttons and restored viewport of $anchored DIP"
} finally {
    if ($screenDc -ne [IntPtr]::Zero) { [void][BrowsrEdgeWindow]::ReleaseDC([IntPtr]::Zero, $screenDc) }
    $stillOwnFocus = $handle -ne [IntPtr]::Zero -and [BrowsrEdgeWindow]::GetForegroundWindow() -eq $handle
    if ($havePoint -and $stillOwnFocus) { [void][BrowsrEdgeWindow]::SetCursorPos($oldPoint.x, $oldPoint.y) }
    if ($process -and !$process.HasExited) { [void]$process.CloseMainWindow() }
    if ($stillOwnFocus) { [void][BrowsrEdgeWindow]::SetForegroundWindow($originalForeground) }
    if ($oldDpi -ne [IntPtr]::Zero) { [void][BrowsrEdgeWindow]::SetThreadDpiAwarenessContext($oldDpi) }
}
