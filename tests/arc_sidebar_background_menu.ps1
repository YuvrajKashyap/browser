param(
    [Parameter(Mandatory)][int]$BrowserProcessId,
    [Parameter(Mandatory)][string]$EvidenceDirectory,
    [switch]$PhysicalInput
)
$ErrorActionPreference = 'Stop'
trap {
    $detail = [ordered]@{ error=$_.ToString(); scriptStack=$_.ScriptStackTrace;
        position=$_.InvocationInfo.PositionMessage; category=$_.CategoryInfo.ToString() }
    $detail | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $EvidenceDirectory 'sidebar-background-error.json') -Encoding UTF8
    throw
}
. (Join-Path $PSScriptRoot 'private_window_input.ps1')
. (Join-Path $PSScriptRoot 'arc_context_menu_private_input.ps1')
if ($PhysicalInput) { . (Join-Path $PSScriptRoot 'arc_context_menu_physical_input.ps1') }
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms,System.Drawing
Add-Type @"
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
public static class SidebarBackgroundMenuNative {
    [StructLayout(LayoutKind.Sequential)] public struct Point { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Point point);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassNameW(IntPtr window, System.Text.StringBuilder name, int capacity);
    [DllImport("user32.dll")] static extern IntPtr SendMessageTimeoutW(IntPtr window,uint message,IntPtr w,IntPtr l,uint flags,uint timeout,out IntPtr result);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr window, out Rect rect);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr window, IntPtr dc, uint flags);
    public static void Save(IntPtr window, string file) {
        Rect bounds;
        if (window == IntPtr.Zero || !GetWindowRect(window, out bounds)) throw new InvalidOperationException("Cannot read context-menu bounds");
        int width = bounds.Right - bounds.Left, height = bounds.Bottom - bounds.Top;
        if (width < 8 || height < 8) throw new InvalidOperationException("Context menu has empty bounds");
        using (var bitmap = new Bitmap(width, height))
        using (var graphics = Graphics.FromImage(bitmap)) {
            IntPtr dc = graphics.GetHdc();
            bool captured;
            try { captured = PrintWindow(window, dc, 2); }
            finally { graphics.ReleaseHdc(dc); }
            if (!captured) throw new InvalidOperationException("PrintWindow failed for the Space context menu");
            bitmap.Save(file, ImageFormat.Png);
        }
    }
    public static int NcHitTest(IntPtr window, int screenX, int screenY) {
        IntPtr result;
        IntPtr point = (IntPtr)((screenX & 65535) | ((screenY & 65535) << 16));
        if (SendMessageTimeoutW(window,0x0084,IntPtr.Zero,point,2,2000,out result)==IntPtr.Zero)
            return -1;
        return result.ToInt32();
    }
    public static string ClassName(IntPtr window) {
        var name = new System.Text.StringBuilder(256);
        return GetClassNameW(window,name,name.Capacity)>0 ? name.ToString() : "";
    }
}
"@ -ReferencedAssemblies System.Drawing

[void][SidebarBackgroundMenuNative]::SetThreadDpiAwarenessContext([IntPtr](-4))
$uia = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]
$types = [System.Windows.Automation.ControlType]
$spaceExportLabel = 'Export ' + [char]0x201c + 'Space 3' + [char]0x201d + ' into Folder'
$owned = [System.Windows.Automation.PropertyCondition]::new($uia::ProcessIdProperty, $BrowserProcessId)
$menuItemType = [System.Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty, $types::MenuItem)
$tabItemType = [System.Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty, $types::TabItem)
$handle = (Get-Process -Id $BrowserProcessId).MainWindowHandle
if (!$handle) { throw 'Private sidebar fixture has no native window handle' }
$window = $uia::FromHandle($handle)
New-Item -ItemType Directory -Force -Path $EvidenceDirectory | Out-Null

function Await([scriptblock]$Check, [string]$Label, [int]$Seconds = 8) {
    $end = (Get-Date).AddSeconds($Seconds)
    do {
        $value = & $Check
        if ($value) { return $value }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $end)
    throw "Timed out waiting for $Label"
}

function Find-ByName([string]$Name, $Type = $null) {
    foreach ($surface in $uia::RootElement.FindAll($scope::Children, $owned)) {
        $condition = [Windows.Automation.PropertyCondition]::new($uia::NameProperty, $Name)
        $element = $surface.FindFirst($scope::Descendants, $condition)
        if ($element -and !$element.Current.IsOffscreen -and
            ($null -eq $Type -or $element.Current.ControlType -eq $Type -or $Name -eq 'Space Context Menu')) { return $element }
        if ($element -and $Type) {
            foreach ($candidate in $surface.FindAll($scope::Descendants, [Windows.Automation.Condition]::TrueCondition)) {
                if ($candidate.Current.Name -eq $Name -and !$candidate.Current.IsOffscreen -and
                    $candidate.Current.ControlType -eq $Type) { return $candidate }
            }
        }
    }
}

function Get-MenuRows {
    $unique = @{}
    foreach ($surface in $uia::RootElement.FindAll($scope::Children, $owned)) {
        foreach ($item in $surface.FindAll($scope::Descendants, [Windows.Automation.Condition]::TrueCondition)) {
            $box = $item.Current.BoundingRectangle
            if ($item.Current.Name -and ($item.Current.ControlType -eq $types::MenuItem -or
                $item.Current.Name -eq 'Space Context Menu') -and !$item.Current.IsOffscreen -and
                $box.Width -gt 0 -and $box.Height -gt 0) {
                $key = '{0}|{1}|{2}' -f $item.Current.Name, [int]$box.Top, [int]$box.Left
                if (!$unique.ContainsKey($key)) { $unique[$key] = $item }
            }
        }
    }
    @($unique.Values | Sort-Object { $_.Current.BoundingRectangle.Top }, { $_.Current.BoundingRectangle.Left })
}

function Open-ContextMenu($Element, [int]$X, [int]$Y) {
    [uint32]$owner = 0
    $point = [SidebarBackgroundMenuNative+Point]::new()
    $point.X = $X; $point.Y = $Y
    [void][SidebarBackgroundMenuNative]::GetWindowThreadProcessId(
        [SidebarBackgroundMenuNative]::WindowFromPoint($point), [ref]$owner)
    if ($owner -ne $BrowserProcessId) { throw "The requested $($Element.Current.Name) context point is not in Browsr" }
    if ($PhysicalInput) { [BrowsrContextMenuPhysicalInput]::RightClick($BrowserProcessId,$X,$Y) }
    else { [BrowsrContextMenuPrivateInput]::RightClick($handle,$BrowserProcessId,$X,$Y) }
    try {
        [void](Await { (Find-ByName 'Space Context Menu' $types::MenuItem) -or
            (Find-ByName $spaceExportLabel $types::MenuItem) } 'active Space menu header or action')
    } catch {
        $pointElement = $uia::FromPoint([System.Windows.Point]::new([double]$X, [double]$Y))
        $pointBounds = $pointElement.Current.BoundingRectangle
        $screenPoint = [SidebarBackgroundMenuNative+Point]::new()
        $screenPoint.X = $X; $screenPoint.Y = $Y
        $nativeTarget = [SidebarBackgroundMenuNative]::WindowFromPoint($screenPoint)
        [uint32]$nativeTargetPid = 0
        [void][SidebarBackgroundMenuNative]::GetWindowThreadProcessId($nativeTarget,[ref]$nativeTargetPid)
        $screenBounds = [SidebarBackgroundMenuNative+Rect]::new()
        [void][SidebarBackgroundMenuNative]::GetWindowRect($nativeTarget,[ref]$screenBounds)
        $mainBounds = [SidebarBackgroundMenuNative+Rect]::new()
        [void][SidebarBackgroundMenuNative]::GetWindowRect($handle,[ref]$mainBounds)
        $chipDebugBounds = $chip.Current.BoundingRectangle
        $blankDebugBounds = $Element.Current.BoundingRectangle
        $tabDebug = @($tabRows | ForEach-Object {
            $tabBounds = $_.Current.BoundingRectangle
            [ordered]@{ name=$_.Current.Name; bounds=@([int]$tabBounds.Left,[int]$tabBounds.Top,
                [int]$tabBounds.Width,[int]$tabBounds.Height) }
        })
        $diagnostic = [ordered]@{ clickedElement=$Element.Current.Name; x=$X; y=$Y;
            chipName=$chip.Current.Name; chipBounds=@([int]$chipDebugBounds.Left,[int]$chipDebugBounds.Top,
                [int]$chipDebugBounds.Width,[int]$chipDebugBounds.Height);
            blankBounds=@([int]$blankDebugBounds.Left,[int]$blankDebugBounds.Top,
                [int]$blankDebugBounds.Width,[int]$blankDebugBounds.Height); tabRows=$tabDebug;
            mainWindowBounds=@([int]$mainBounds.Left,[int]$mainBounds.Top,[int]$mainBounds.Right,[int]$mainBounds.Bottom);
            pointElement=$pointElement.Current.Name; pointType=$pointElement.Current.ControlType.ProgrammaticName;
            pointPid=$pointElement.Current.ProcessId;
            pointBounds=@([int]$pointBounds.Left,[int]$pointBounds.Top,[int]$pointBounds.Width,[int]$pointBounds.Height);
            nativeTargetPid=$nativeTargetPid; nativeTargetClass=[SidebarBackgroundMenuNative]::ClassName($nativeTarget);
            nativeTargetBounds=@([int]$screenBounds.Left,[int]$screenBounds.Top,[int]$screenBounds.Right,[int]$screenBounds.Bottom);
            rootWindowNcHitTest=[SidebarBackgroundMenuNative]::NcHitTest($handle,$X,$Y);
            visibleMenuRows=@(Get-MenuRows | ForEach-Object { $_.Current.Name }) }
        $diagnostic | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $EvidenceDirectory 'sidebar-background-open-error.json') -Encoding UTF8
        [SidebarBackgroundMenuNative]::Save($handle,(Join-Path $EvidenceDirectory 'sidebar-background-window-debug.png'))
        throw
    }
}

function Capture-Menu($Header, [string]$Path, [int]$X, [int]$Y) {
    $box = $Header.Current.BoundingRectangle
    $point = [SidebarBackgroundMenuNative+Point]::new()
    $point.X = [int]($box.Left + $box.Width/2)
    $point.Y = [int]($box.Top + $box.Height/2)
    [uint32]$owner = 0
    $popup = [SidebarBackgroundMenuNative]::WindowFromPoint($point)
    [void][SidebarBackgroundMenuNative]::GetWindowThreadProcessId($popup, [ref]$owner)
    if ($owner -ne $BrowserProcessId) { throw 'Space menu popup is not owned by the fixture process' }
    $popupBox = [SidebarBackgroundMenuNative+Rect]::new()
    if (![SidebarBackgroundMenuNative]::GetWindowRect($popup, [ref]$popupBox)) { throw 'Could not read Space popup bounds' }
    $dx = if ($X -lt $popupBox.Left) { $popupBox.Left - $X } elseif ($X -gt $popupBox.Right) { $X - $popupBox.Right } else { 0 }
    $dy = if ($Y -lt $popupBox.Top) { $popupBox.Top - $Y } elseif ($Y -gt $popupBox.Bottom) { $Y - $popupBox.Bottom } else { 0 }
    # Chromium can flip a menu upward near the bottom of the display. Accept
    # the pointer inside the popup or within a single row beyond its edge.
    if ($dx -gt 8 -or $dy -gt 48) {
        throw "Space menu popup is not anchored at the pointer: click=($X,$Y), popup=($($popupBox.Left),$($popupBox.Top),$($popupBox.Right),$($popupBox.Bottom))"
    }
    [SidebarBackgroundMenuNative]::Save($popup, $Path)
    return [ordered]@{ left=[int]$popupBox.Left; top=[int]$popupBox.Top;
        width=[int]($popupBox.Right-$popupBox.Left); height=[int]($popupBox.Bottom-$popupBox.Top);
        clickX=$X; clickY=$Y; offsetX=$dx; offsetY=$dy }
}

function Dismiss-SpaceMenu {
    $header = Find-ByName 'Space Context Menu' $types::MenuItem
    if (!$header) { $header = Find-ByName $spaceExportLabel $types::MenuItem }
    $box = $header.Current.BoundingRectangle
    if ($PhysicalInput) { [BrowsrContextMenuPhysicalInput]::Escape($BrowserProcessId) }
    else { [BrowsrContextMenuPrivateInput]::EscapeAt($BrowserProcessId,[int]($box.Left+$box.Width/2),[int]($box.Top+$box.Height/2)) }
    [void](Await { !(Find-ByName $spaceExportLabel $types::MenuItem) } 'Space menu Escape dismissal')
}

# Keep the fixture's active Space 3, and use its chip as the active-space menu reference.
    $chip = Await { Find-ByName 'Space 3' $types::Button } 'active Space 3 chip'
    $chipBox = $chip.Current.BoundingRectangle
    $chipX = [int]($chipBox.Left + $chipBox.Width/2)
    $chipY = [int]($chipBox.Top + $chipBox.Height/2)

    # Capture the chip menu as the equality reference for the active Space menu.
    Open-ContextMenu $chip $chipX $chipY
    $chipRows = @(Get-MenuRows)
    $chipNames = @($chipRows | ForEach-Object { $_.Current.Name })
    if ($chipNames -notcontains $spaceExportLabel) {
        throw "Space 3 chip menu does not expose its active Space: $($chipNames -join ' | ')"
    }
    Dismiss-SpaceMenu

    $tabRows = @($window.FindAll($scope::Descendants, $tabItemType) | Where-Object {
        !$_.Current.IsOffscreen -and $_.Current.BoundingRectangle.Width -gt 0 -and
        $_.Current.BoundingRectangle.Height -gt 0
    })
    if ($tabRows.Count) {
        $rowLeft = [int]::MaxValue; $rowRight = [int]::MinValue; $rowsBottom = [int]::MinValue
        foreach ($tabRow in $tabRows) {
            $rowBounds = $tabRow.Current.BoundingRectangle
            if ([int]$rowBounds.Left -lt $rowLeft) { $rowLeft = [int]$rowBounds.Left }
            if ([int]$rowBounds.Right -gt $rowRight) { $rowRight = [int]$rowBounds.Right }
            if ([int]$rowBounds.Bottom -gt $rowsBottom) { $rowsBottom = [int]$rowBounds.Bottom }
        }
        if (($chipBox.Top - $rowsBottom) -lt 40) { throw 'Could not find blank body between sidebar rows and the Spaces shelf' }
        $candidateX = [int](($rowLeft + $rowRight)/2)
        $candidateY = [int](($rowsBottom + $chipBox.Top)/2)
        $blank = $null
        $blankX = 0; $blankY = 0
        for ($y = $rowsBottom + 16; $y -lt $chipBox.Top - 12 -and !$blank; $y += 16) {
            foreach ($x in @($candidateX, ($rowLeft + 18), ($rowRight - 18))) {
                $hit = $uia::FromPoint([System.Windows.Point]::new([double]$x, [double]$y))
                if ($hit.Current.ControlType -in @($types::Pane, $types::Group, $types::Custom) -and
                    !$hit.Current.IsOffscreen) { $blank = $hit; $blankX = $x; $blankY = $y; break }
            }
        }
        if (!$blank) { throw 'Could not identify a blank sidebar body point outside all interactive rows' }
    } else {
        # A fully empty Space has no TabItem descendants; anchor to the Space
        # shelf itself and choose the content-area center above it.
        $blankX = [int]($chipBox.Left + $chipBox.Width/2)
        $blankY = [int]($chipBox.Top - 48)
        $blank = $uia::FromPoint([System.Windows.Point]::new([double]$blankX, [double]$blankY))
        if ($blank.Current.ProcessId -ne $BrowserProcessId -or $blank.Current.IsOffscreen) {
            throw 'Could not identify the empty Space content-area point above the shelf'
        }
    }

    Open-ContextMenu $blank $blankX $blankY
    $bodyRows = @(Get-MenuRows)
    $bodyNames = @($bodyRows | ForEach-Object { $_.Current.Name })
    if (($bodyNames -join "`n") -cne ($chipNames -join "`n")) {
        throw "Sidebar background menu differs from the active Space chip menu. Chip=[$($chipNames -join ' | ')]; body=[$($bodyNames -join ' | ')]"
    }
    $header = @($bodyRows | Where-Object { $_.Current.Name -eq 'Space Context Menu' -or
        $_.Current.Name -eq $spaceExportLabel }) | Select-Object -First 1
    $anchor = Capture-Menu $header (Join-Path $EvidenceDirectory 'sidebar-background-space-menu.png') $blankX $blankY
    $record = [ordered]@{
        activeSpace = 'Space 3'
        point = [ordered]@{ x=$blankX; y=$blankY; element=$blank.Current.Name; type=$blank.Current.ControlType.ProgrammaticName }
        menuRows = $bodyNames
        sameAsActiveSpaceChip = $true
        anchor = $anchor
    }
    $record | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $EvidenceDirectory 'sidebar-background-space-menu.json') -Encoding UTF8
    Dismiss-SpaceMenu
    Write-Output 'PASS sidebar blank body opened the active Space menu at the pointer; menu rows matched the Space 3 chip'
