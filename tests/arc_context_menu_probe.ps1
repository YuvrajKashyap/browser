param(
    [Parameter(Mandatory)][int]$BrowserProcessId,
    [Parameter(Mandatory)][string]$EvidenceDirectory,
    [Parameter(Mandatory)][ValidateSet('Today','Pinned')][string]$Surface,
    [Parameter(Mandatory)][string]$RowPattern,
    [Parameter(Mandatory)][string]$CurrentSpace,
    [Parameter(Mandatory)][string]$SpacesCsv,
    [string]$ExpectedCopyURL,
    [string]$ScreenshotPrefix,
    [string]$MuteExpected = 'false',
    [string]$ArchiveOtherEnabled = 'true',
    [switch]$ArchiveAction,
    [switch]$MuteAction,
    [switch]$SkipSpaceHover,
    [switch]$PhysicalInput
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'private_window_input.ps1')
. (Join-Path $PSScriptRoot 'arc_context_menu_private_input.ps1')
if ($PhysicalInput) { . (Join-Path $PSScriptRoot 'arc_context_menu_physical_input.ps1') }
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms,System.Drawing
Add-Type @"
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
public static class BrowsrContextMenuCapture {
    [StructLayout(LayoutKind.Sequential)] public struct Point { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Point point);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr window, out Rect rect);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr window, IntPtr dc, uint flags);
    public static void Save(IntPtr window, string file) {
        Rect bounds;
        if (window == IntPtr.Zero || !GetWindowRect(window, out bounds)) throw new InvalidOperationException("Cannot read popup bounds");
        int width = bounds.Right-bounds.Left, height = bounds.Bottom-bounds.Top;
        if (width < 8 || height < 8) throw new InvalidOperationException("Popup bounds are empty");
        using (var bitmap = new Bitmap(width, height))
        using (var graphics = Graphics.FromImage(bitmap)) {
            IntPtr dc = graphics.GetHdc();
            bool captured;
            try { captured = PrintWindow(window, dc, 2); }
            finally { graphics.ReleaseHdc(dc); }
            if (!captured) throw new InvalidOperationException("PrintWindow failed for native menu popup");
            bitmap.Save(file, ImageFormat.Png);
        }
    }
}
"@ -ReferencedAssemblies System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BrowsrClipboardCheckpoint {
    const uint UnicodeText = 13;
    [DllImport("user32.dll", SetLastError=true)] static extern bool OpenClipboard(IntPtr owner);
    [DllImport("user32.dll")] static extern bool CloseClipboard();
    [DllImport("user32.dll")] static extern int CountClipboardFormats();
    [DllImport("user32.dll")] static extern IntPtr GetClipboardData(uint format);
    [DllImport("user32.dll")] static extern IntPtr GetClipboardOwner();
    [DllImport("user32.dll")] static extern bool EmptyClipboard();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
    [DllImport("kernel32.dll")] static extern IntPtr GlobalLock(IntPtr memory);
    [DllImport("kernel32.dll")] static extern bool GlobalUnlock(IntPtr memory);
    static bool Open(IntPtr owner) {
        for (int i=0; i<20; ++i) { if (OpenClipboard(owner)) return true; System.Threading.Thread.Sleep(50); }
        return false;
    }
    static string ReadText() {
        IntPtr memory=GetClipboardData(UnicodeText); if (memory==IntPtr.Zero) return "";
        IntPtr data=GlobalLock(memory); if (data==IntPtr.Zero) return "";
        try { return Marshal.PtrToStringUni(data) ?? ""; } finally { GlobalUnlock(memory); }
    }
    public static bool IsEmpty() {
        if (!Open(IntPtr.Zero)) throw new InvalidOperationException("Could not check clipboard availability.");
        try { return CountClipboardFormats()==0; } finally { CloseClipboard(); }
    }
    public static string Text() {
        if (!Open(IntPtr.Zero)) throw new InvalidOperationException("Could not read the clipboard.");
        try { return ReadText(); } finally { CloseClipboard(); }
    }
    public static bool ClearIfOwnedBy(int process,string expectedText) {
        if (!Open(IntPtr.Zero)) return false;
        try {
            IntPtr currentOwner=GetClipboardOwner(); uint ownerPid=0;
            if (currentOwner==IntPtr.Zero || GetWindowThreadProcessId(currentOwner,out ownerPid)==0 ||
                ownerPid!=(uint)process || ReadText()!=expectedText) return false;
            return EmptyClipboard();
        } finally { CloseClipboard(); }
    }
}
"@

[void][BrowsrContextMenuCapture]::SetThreadDpiAwarenessContext([IntPtr](-4))
$uia = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]
$types = [System.Windows.Automation.ControlType]
$ellipsis = [string][char]0x2026
$renameLabel = 'Rename' + $ellipsis
$editPinnedLabel = 'Edit Pinned Page' + $ellipsis
$newSpaceLabel = 'New Space' + $ellipsis
$owned = [System.Windows.Automation.PropertyCondition]::new($uia::ProcessIdProperty, $BrowserProcessId)
$menuItemType = [System.Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty, $types::MenuItem)
$tabItemType = [System.Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty, $types::TabItem)
$handle = (Get-Process -Id $BrowserProcessId).MainWindowHandle
if (!$handle) { throw 'Private context-menu fixture has no native window handle' }
$window = $uia::FromHandle($handle)
New-Item -ItemType Directory -Force -Path $EvidenceDirectory | Out-Null
if (!$ScreenshotPrefix) { $ScreenshotPrefix = $Surface.ToLowerInvariant() }

function Await([scriptblock]$Check, [string]$Label, [int]$Seconds = 8) {
    $until = (Get-Date).AddSeconds($Seconds)
    do {
        if (!(Get-Process -Id $BrowserProcessId -ErrorAction SilentlyContinue)) { throw 'Fixture process exited' }
        $value = & $Check
        if ($value) { return $value }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $until)
    if ($Label -like '*site/21*') {
        $debugRows = @()
        foreach ($surface in $uia::RootElement.FindAll($scope::Children, $owned)) {
            foreach ($row in $surface.FindAll($scope::Descendants, $tabItemType)) {
                $debugRows += [ordered]@{ name=$row.Current.Name; offscreen=$row.Current.IsOffscreen;
                    bounds=$row.Current.BoundingRectangle.ToString() }
            }
        }
        $debugRows | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $EvidenceDirectory 'today-audio-row-debug.json') -Encoding UTF8
    }
    throw "Timed out waiting for $Label"
}

function Find-Row {
    foreach ($surface in $uia::RootElement.FindAll($scope::Children, $owned)) {
        $rows = $surface.FindAll($scope::Descendants, $tabItemType)
        foreach ($row in $rows) {
            $bounds = $row.Current.BoundingRectangle
            if (!$row.Current.IsOffscreen -and $bounds.Width -gt 0 -and $bounds.Height -gt 0 -and
                $row.Current.Name -match $RowPattern) { return $row }
        }
    }
}

function Find-MenuItem([string]$Name) {
    foreach ($surface in $uia::RootElement.FindAll($scope::Children, $owned)) {
        foreach ($found in $surface.FindAll($scope::Descendants, [Windows.Automation.Condition]::TrueCondition)) {
            if (!$found.Current.IsOffscreen -and
                ($found.Current.Name -eq $Name -or $found.Current.Name -match ('^' + [regex]::Escape($Name) + '\s+Ctrl\+W$'))) {
                return $found
            }
        }
    }
}

function Get-VisibleMenuRows {
    $found = @{}
    foreach ($surface in $uia::RootElement.FindAll($scope::Children, $owned)) {
        foreach ($item in $surface.FindAll($scope::Descendants, [Windows.Automation.Condition]::TrueCondition)) {
            $name = $item.Current.Name
            $box = $item.Current.BoundingRectangle
            if ($name -and ($item.Current.ControlType -eq $types::MenuItem -or $name -eq 'Tab Context Menu') -and
                !$item.Current.IsOffscreen -and $box.Width -gt 0 -and $box.Height -gt 0) {
                $key = '{0}|{1}|{2}' -f $name, [int]$box.Top, [int]$box.Left
                if (!$found.ContainsKey($key)) { $found[$key] = $item }
            }
        }
    }
    @($found.Values | Sort-Object { $_.Current.BoundingRectangle.Top }, { $_.Current.BoundingRectangle.Left })
}

function Get-SpaceSubmenuRows {
    $menuType = [System.Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty, $types::Menu)
    $menuName = [System.Windows.Automation.PropertyCondition]::new($uia::NameProperty, 'Move to Space')
    $menuCondition = [System.Windows.Automation.AndCondition]::new($menuType, $menuName)
    $itemTypes = @($types::CheckBox, $types::MenuItem)
    $found = @{}
    foreach ($surface in $uia::RootElement.FindAll($scope::Children, $owned)) {
        $menus = @($surface.FindAll($scope::Descendants, $menuCondition))
        foreach ($menu in $menus) {
            foreach ($item in $menu.FindAll($scope::Descendants, [Windows.Automation.Condition]::TrueCondition)) {
                $bounds = $item.Current.BoundingRectangle
                if ($item.Current.Name -and $item.Current.ControlType -in $itemTypes -and
                    !$item.Current.IsOffscreen -and $bounds.Width -gt 0 -and $bounds.Height -gt 0) {
                    $key = '{0}|{1}|{2}' -f $item.Current.Name, [int]$bounds.Top, [int]$bounds.Left
                    if (!$found.ContainsKey($key)) { $found[$key] = $item }
                }
            }
        }
    }
    @($found.Values | Sort-Object { $_.Current.BoundingRectangle.Top }, { $_.Current.BoundingRectangle.Left })
}

function Right-ClickRow($Row) {
    $box = $Row.Current.BoundingRectangle
    $point = [BrowsrContextMenuCapture+Point]::new()
    $point.X = [int]($box.Left + $box.Width / 2)
    $point.Y = [int]($box.Top + $box.Height / 2)
    [uint32]$owner = 0
    [void][BrowsrContextMenuCapture]::GetWindowThreadProcessId(
        [BrowsrContextMenuCapture]::WindowFromPoint($point), [ref]$owner)
    if ($owner -ne $BrowserProcessId) { throw "Another process covers the $Surface row" }
    if ($PhysicalInput) { [BrowsrContextMenuPhysicalInput]::RightClick($BrowserProcessId,$point.X,$point.Y) }
    else { [BrowsrContextMenuPrivateInput]::RightClick($handle,$BrowserProcessId,$point.X,$point.Y) }
}

function Capture-At([System.Windows.Automation.AutomationElement]$Item, [string]$Path) {
    $box = $Item.Current.BoundingRectangle
    $point = [BrowsrContextMenuCapture+Point]::new()
    $point.X = [int]($box.Left + $box.Width / 2)
    $point.Y = [int]($box.Top + $box.Height / 2)
    [uint32]$owner = 0
    $popup = [BrowsrContextMenuCapture]::WindowFromPoint($point)
    [void][BrowsrContextMenuCapture]::GetWindowThreadProcessId($popup, [ref]$owner)
    if ($owner -ne $BrowserProcessId) { throw 'Native context menu is not owned by the fixture process' }
    [BrowsrContextMenuCapture]::Save($popup, $Path)
}

function Is-Checked($Item) {
    $pattern = $null
    if ($Item.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$pattern)) {
        return $pattern.Current.ToggleState -eq [System.Windows.Automation.ToggleState]::On
    }
    $pattern = $null
    if ($Item.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$pattern)) {
        return $pattern.Current.IsSelected
    }
    $pattern = $null
    if ($Item.TryGetCurrentPattern([System.Windows.Automation.LegacyIAccessiblePattern]::Pattern, [ref]$pattern)) {
        return (($pattern.Current.State -band 0x10) -ne 0)
    }
    throw "Space item '$($Item.Current.Name)' exposes no checked-state pattern"
}

function Assert-Menu([string[]]$Expected, [hashtable]$Enabled) {
    $rows = @(Get-VisibleMenuRows)
    $names = @($rows | ForEach-Object { $_.Current.Name -replace '\s+Ctrl\+W$', '' })
    if ($Expected.Count -gt 0 -and $Expected[0] -eq 'Tab Context Menu' -and
        $names -notcontains 'Tab Context Menu') {
        $Expected = @($Expected | Select-Object -Skip 1)
    }
    if (($names -join "`n") -cne ($Expected -join "`n")) {
        [ordered]@{ expected=$Expected; actual=$names } | ConvertTo-Json -Depth 4 |
            Set-Content -LiteralPath (Join-Path $EvidenceDirectory ($ScreenshotPrefix + '-menu-order-debug.json')) -Encoding UTF8
        throw "Unexpected $Surface menu order. Expected=[$($Expected -join ' | ')]; actual=[$($names -join ' | ')]"
    }
    foreach ($name in $Enabled.Keys) {
        $item = @($rows | Where-Object { ($_.Current.Name -replace '\s+Ctrl\+W$', '') -eq $name }) | Select-Object -First 1
        if (!$item) { throw "Missing $Surface menu item '$name'" }
        if ($item.Current.IsEnabled -ne [bool]$Enabled[$name]) {
            throw "Wrong availability for '$name': expected $($Enabled[$name]), actual $($item.Current.IsEnabled)"
        }
    }
    return $rows
}

function Dismiss-Menu {
    $anchor = Find-MenuItem 'Tab Context Menu'
    if (!$anchor) { $anchor = Find-MenuItem 'Copy Link' }
    $box = $anchor.Current.BoundingRectangle
    if ($PhysicalInput) { [BrowsrContextMenuPhysicalInput]::Escape($BrowserProcessId) }
    else { [BrowsrContextMenuPrivateInput]::EscapeAt($BrowserProcessId,[int]($box.Left+$box.Width/2),[int]($box.Top+$box.Height/2)) }
    Start-Sleep -Milliseconds 150
    if (Find-MenuItem 'Copy Link') {
        $anchor = Find-MenuItem 'Copy Link'; $box = $anchor.Current.BoundingRectangle
        if ($PhysicalInput) { [BrowsrContextMenuPhysicalInput]::Escape($BrowserProcessId) }
        else { [BrowsrContextMenuPrivateInput]::EscapeAt($BrowserProcessId,[int]($box.Left+$box.Width/2),[int]($box.Top+$box.Height/2)) }
    }
    [void](Await { !(Find-MenuItem 'Copy Link') } 'native Escape dismissal')
}

$spaceNames = @($SpacesCsv.Split(','))
$report = [ordered]@{ surface = $Surface; rowPattern = $RowPattern; menus = @() }
$copyLinkStatus = if ($ExpectedCopyURL) { 'pending' } else { 'not_requested' }
$muteEnabled = $MuteExpected -eq 'true'

function Test-ContextMenu([bool]$ArchiveOtherEnabled, [bool]$ArchiveActionNow) {
    $row = Await { Find-Row } "$Surface row $RowPattern"
    Right-ClickRow $row
    [void](Await { Find-MenuItem 'Copy Link' } "$Surface context menu")

    if ($Surface -eq 'Today') {
        $expected = @('Tab Context Menu','Copy Link',$renameLabel,'Mute','Add Split View','Duplicate',
            'Move to Space','Archive Other Tabs','Archive Tab','Archive Tabs Below')
        $enabled = @{ 'Mute'=$muteEnabled; 'Move to Space'=$true;
            'Archive Other Tabs'=$ArchiveOtherEnabled; 'Archive Tab'=$true; 'Archive Tabs Below'=$false }
    } else {
        $expected = @('Tab Context Menu','Copy Link',$renameLabel,'Mute',$editPinnedLabel,
            'Open in Split View','Duplicate','Move to Space','Remove Pin')
        $enabled = @{ 'Mute'=$muteEnabled; $editPinnedLabel=$true;
            'Open in Split View'=$true; 'Move to Space'=$true; 'Remove Pin'=$true }
    }
    $rows = Assert-Menu $expected $enabled

    $mainPath = Join-Path $EvidenceDirectory ($ScreenshotPrefix + '-context-menu.png')
    $menuHeader = @($rows | Where-Object { $_.Current.Name -eq 'Tab Context Menu' -or $_.Current.Name -eq 'Copy Link' })[0]
    Capture-At $menuHeader $mainPath

    if ($ExpectedCopyURL) {
        $copy = Find-MenuItem 'Copy Link'
        if (!$copy -or !$copy.Current.IsEnabled) { throw 'Copy Link is missing or disabled' }
        $copyLinkExecuted = $false
        if ([BrowsrClipboardCheckpoint]::IsEmpty()) {
            try {
                $copy.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
                $copyLinkExecuted = $true
        [void](Await { !(Find-MenuItem 'Copy Link') } 'Copy Link menu closure')
                $copied = [BrowsrClipboardCheckpoint]::Text()
                if ($copied -cne $ExpectedCopyURL) {
                    throw "Copy Link returned '$copied'; expected context row URL '$ExpectedCopyURL'"
                }
                $copyLinkStatus = 'verified'
            } finally {
                if (![BrowsrClipboardCheckpoint]::ClearIfOwnedBy($BrowserProcessId,$ExpectedCopyURL)) {
                    Write-Warning 'Clipboard cleanup skipped because the fixture no longer owns the test URL.'
                }
            }
        } else {
            $copyLinkStatus = 'skipped_shared_clipboard_nonempty'
            Write-Output 'SKIP Copy Link clipboard action because the shared station clipboard was nonempty; all menu checks continue.'
        }
        if ($copyLinkExecuted) {
            Right-ClickRow (Await { Find-Row } "$Surface row after Copy Link")
            [void](Await { Find-MenuItem 'Copy Link' } "$Surface context menu after Copy Link")
            $rows = Assert-Menu $expected $enabled
            $menuHeader = @($rows | Where-Object { $_.Current.Name -eq 'Tab Context Menu' -or $_.Current.Name -eq 'Copy Link' })[0]
        }
    }

    if ($MuteAction) {
        if (!$muteEnabled) { throw 'Mute action requires an enabled audio-state fixture' }
        $mute = Find-MenuItem 'Mute'
        if (!$mute -or !$mute.Current.IsEnabled) { throw 'Mute is unavailable for the audible synthetic page' }
        $mute.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        [void](Await { !(Find-MenuItem 'Copy Link') } 'Mute action menu closure')
        Right-ClickRow (Await { Find-Row } "$Surface row after muting")
        [void](Await { Find-MenuItem 'Copy Link' } "$Surface context menu after muting")
        $mute = Find-MenuItem 'Mute'
        if (!$mute -or !$mute.Current.IsEnabled) { throw 'Mute became unavailable while the tab was muted; unmute must remain available' }
        $mute.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        [void](Await { !(Find-MenuItem 'Copy Link') } 'Unmute action menu closure')
        Right-ClickRow (Await { Find-Row } "$Surface row after unmuting")
        [void](Await { Find-MenuItem 'Copy Link' } "$Surface context menu after unmuting")
        $rows = Assert-Menu $expected $enabled
    }

    if ($SkipSpaceHover) {
        $report.menus += [ordered]@{ names = $expected; enabled = $enabled; spaceSubmenu = 'skipped_private_hover' }
        Dismiss-Menu
    } else {
    $move = @($rows | Where-Object { $_.Current.Name -eq 'Move to Space' }) | Select-Object -First 1
    $box = $move.Current.BoundingRectangle
    if ($PhysicalInput) { [BrowsrContextMenuPhysicalInput]::Hover($BrowserProcessId,[int]($box.Left + $box.Width/2),[int]($box.Top + $box.Height/2)) }
    else { [BrowsrContextMenuPrivateInput]::HoverAt($BrowserProcessId,[int]($box.Left + $box.Width/2),[int]($box.Top + $box.Height/2)) }
    $spacesExpected = @($spaceNames + $newSpaceLabel)
    $subRows = $null
    $hoverUntil = (Get-Date).AddSeconds(2)
    do {
        $subRows = @(Get-SpaceSubmenuRows)
        $subNames = @($subRows | ForEach-Object { $_.Current.Name })
        $containsAll = @($spacesExpected | Where-Object { $subNames -notcontains $_ }).Count -eq 0
        if ($containsAll) { break }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $hoverUntil)
    if (@($spacesExpected | Where-Object { $subNames -notcontains $_ }).Count -ne 0) {
        if (!$PhysicalInput) {
            $selection = $null
            if ($move.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$selection)) {
                try { $selection.Select() } catch { }
            }
            [void][BrowsrSmokeWindow]::SendPrivateKey($handle,$BrowserProcessId,0x27,$false)
        }
    }
    $submenuDeadline = (Get-Date).AddSeconds(8)
    do {
        $subRows = @(Get-SpaceSubmenuRows)
        $subNames = @($subRows | ForEach-Object { $_.Current.Name })
        if (@($spacesExpected | Where-Object { $subNames -notcontains $_ }).Count -eq 0) { break }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $submenuDeadline)
    if (@($spacesExpected | Where-Object { $subNames -notcontains $_ }).Count -ne 0) {
        $rowDebug = @($subRows | ForEach-Object {
            $bounds = $_.Current.BoundingRectangle
            [ordered]@{ name=$_.Current.Name; type=$_.Current.ControlType.ProgrammaticName;
                enabled=$_.Current.IsEnabled; offscreen=$_.Current.IsOffscreen;
                bounds=@([int]$bounds.Left,[int]$bounds.Top,[int]$bounds.Width,[int]$bounds.Height) }
        })
        $hoverDebug = [ordered]@{ physicalInput=[bool]$PhysicalInput; foregroundPid=0;
            target=@([int]($box.Left+$box.Width/2),[int]($box.Top+$box.Height/2));
            rows=$rowDebug; observed=$subNames }
        if ($PhysicalInput) {
            $probePoint = [BrowsrContextMenuCapture+Point]::new()
            $probePoint.X = [int]($box.Left+$box.Width/2); $probePoint.Y = [int]($box.Top+$box.Height/2)
            $foreground = [BrowsrContextMenuCapture]::WindowFromPoint($probePoint)
            [uint32]$foregroundPid = 0
            [void][BrowsrContextMenuCapture]::GetWindowThreadProcessId($foreground,[ref]$foregroundPid)
            $hoverDebug.foregroundPid = $foregroundPid
        }
        $allSpaceControls = @()
        foreach ($surface in $uia::RootElement.FindAll($scope::Children, $owned)) {
            foreach ($candidate in $surface.FindAll($scope::Descendants, [Windows.Automation.Condition]::TrueCondition)) {
                if ($candidate.Current.Name -match 'Space') {
                    $bounds = $candidate.Current.BoundingRectangle
                    $allSpaceControls += [ordered]@{ name=$candidate.Current.Name;
                        type=$candidate.Current.ControlType.ProgrammaticName; enabled=$candidate.Current.IsEnabled;
                        offscreen=$candidate.Current.IsOffscreen;
                        bounds=@([int]$bounds.Left,[int]$bounds.Top,[int]$bounds.Width,[int]$bounds.Height) }
                }
            }
        }
        $hoverDebug.spaceControls = $allSpaceControls
        $visibleNewSpace = Find-MenuItem $newSpaceLabel
        if ($visibleNewSpace) { Capture-At $visibleNewSpace (Join-Path $EvidenceDirectory ($ScreenshotPrefix + '-move-to-spaces-partial-debug.png')) }
        $hoverDebug | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $EvidenceDirectory ($ScreenshotPrefix + '-move-to-spaces-debug.json')) -Encoding UTF8
        throw "Timed out waiting for $Surface Move to Space submenu; observed=[$($subNames -join ' | ')]"
    }
    $subRows = @(Get-SpaceSubmenuRows)
    $subNames = @($subRows | ForEach-Object { $_.Current.Name })
    $spaceRows = @($spaceNames | ForEach-Object {
        $spaceName = $_
        @($subRows | Where-Object { $_.Current.Name -eq $spaceName }) | Select-Object -First 1
    })
    if ($spaceRows.Count -ne 7 -or @($spaceRows | Where-Object { $_.Current.IsOffscreen }).Count) {
        throw "Move to Space did not show all seven spaces: $($subNames -join ' | ')"
    }
    $checked = @($spaceRows | Where-Object { Is-Checked $_ } | ForEach-Object { $_.Current.Name })
    if ($checked.Count -ne 1 -or $checked[0] -ne $CurrentSpace) {
        throw "Wrong checked destination for ${Surface}: [$($checked -join ', ')] expected '$CurrentSpace'"
    }
    $newSpace = @($subRows | Where-Object { $_.Current.Name -eq $newSpaceLabel }) | Select-Object -First 1
    if (!$newSpace -or $newSpace.Current.IsOffscreen) { throw 'New Space menu item is not the visible final submenu row' }
    if (($subNames -join "`n") -cne ($spacesExpected -join "`n")) {
        throw "New Space menu item is not after the seven Space rows: $($subNames -join ' | ')"
    }
    $submenuPath = Join-Path $EvidenceDirectory ($ScreenshotPrefix + '-move-to-spaces.png')
    Capture-At $spaceRows[0] $submenuPath
    $report.menus += [ordered]@{ names = $expected; enabled = $enabled; spaces = $subNames; checked = $checked }
    Dismiss-Menu
    }

    if ($ArchiveActionNow) {
        Right-ClickRow (Await { Find-Row } "$Surface row before Archive Tab")
        $archive = Await { Find-MenuItem 'Archive Tab' } 'Archive Tab action'
        if (!$archive.Current.IsEnabled) { throw 'Archive Tab is disabled for the synthetic Today page' }
        $archive.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        [void](Await { !(Find-MenuItem 'Copy Link') } 'Archive Tab menu closure')
    }
}

if ($Surface -eq 'Today') {
    Test-ContextMenu ($ArchiveOtherEnabled -eq 'true') $ArchiveAction
} else {
    Test-ContextMenu ($false) $false
}
$report.copyLink = $copyLinkStatus
$report | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $EvidenceDirectory ($ScreenshotPrefix + '-menu.json')) -Encoding UTF8
if ($SkipSpaceHover) {
    Write-Output "PASS $Surface row menu order, disabled states, screenshot, and Escape dismissal; Move to Space submenu was skipped by diagnostic mode"
} else {
    Write-Output "PASS $Surface row menu order, disabled states, Move to Space submenu, checked current Space, screenshot, and Escape dismissal"
}
