# SPDX-License-Identifier: GPL-3.0-only
# Uses a public HTTPS text document in a new profile to test the real TLS path.
param([Parameter(Mandatory)][string]$Executable,
      [Parameter(Mandatory)][string]$CaptureDirectory)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
. (Join-Path $PSScriptRoot 'read_fixture_text.ps1')
Add-Type -AssemblyName System.Windows.Forms, System.Drawing, UIAutomationClient, UIAutomationTypes
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BrowsrAddressFixture {
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll")] public static extern uint GetDpiForWindow(IntPtr hwnd);
    [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint dx, uint dy, uint data, UIntPtr extraInfo);
    public struct Rect { public int left, top, right, bottom; }
    public struct Point { public int x, y; }
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point point);
    public delegate bool Visit(IntPtr window, IntPtr data);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hwnd, out Rect rect);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdc, uint flags);
    [DllImport("user32.dll")] static extern bool EnumWindows(Visit visit, IntPtr data);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);
    public static bool OwnsRegion(int pid, Rect rect) {
        for (int y = rect.top + 2; y < rect.bottom; y += 8) {
            for (int x = rect.left + 2; x < rect.right; x += 8) {
                int owner;
                GetWindowThreadProcessId(WindowFromPoint(new Point { x = x, y = y }), out owner);
                if (owner != pid) return false;
            }
        }
        return true;
    }
    public static IntPtr FindPopup(int pid, int x, int y) {
        IntPtr result = IntPtr.Zero;
        EnumWindows(delegate(IntPtr window, IntPtr unused) {
            int owner; Rect r;
            GetWindowThreadProcessId(window, out owner);
            if (owner == pid && IsWindowVisible(window) && GetWindowRect(window, out r)
                && r.right-r.left < 900 && r.left <= x && x < r.right && r.top <= y && y < r.bottom) {
                result = window;
                return false;
            }
            return true;
        }, IntPtr.Zero);
        return result;
    }

}
"@
$uia = [System.Windows.Automation.AutomationElement]
$types = [System.Windows.Automation.ControlType]
$scope = [System.Windows.Automation.TreeScope]::Descendants
$url = 'https://workspace.google.com/robots.txt'
$profile = Join-Path $env:TEMP ('browsr-host-' + [guid]::NewGuid())
$null = New-Item -ItemType Directory -Path $CaptureDirectory -Force
$publicKey = @'
const crypto = require('node:crypto');
const key = crypto.generateKeyPairSync('rsa', {modulusLength:2048}).publicKey.export({type:'spki',format:'der'});
const id = crypto.createHash('sha256').update(key).digest('hex').slice(0,32)
    .replace(/[0-9a-f]/g, ch => String.fromCharCode(97 + parseInt(ch,16)));
console.log(JSON.stringify({key:key.toString('base64'), id}));
'@ | node | ConvertFrom-Json
$default = New-Item -ItemType Directory -Path (Join-Path $profile 'Default') -Force
@{extensions=@{pinned_extensions=@($publicKey.id)}} | ConvertTo-Json -Depth 4 |
    Set-Content -LiteralPath (Join-Path $default.FullName 'Preferences') -Encoding ascii
$colors = @('MediumOrchid','RoyalBlue','DarkOrange','SeaGreen','Crimson','DarkCyan')
$extensions = foreach ($i in 1..6) {
    $folder = (New-Item -ItemType Directory -Path (Join-Path $CaptureDirectory "test-extension-$i") -Force).FullName
    $manifest = @{manifest_version=3; name="Panel fixture $i"; version='1.0';action=@{default_popup='popup.html';default_icon='icon.png'}}
    if ($i -eq 1) { $manifest.key=$publicKey.key }
    $icon = New-Object Drawing.Bitmap 32,32
    $graphics = [Drawing.Graphics]::FromImage($icon)
    $brush = [Drawing.SolidBrush]::new([Drawing.Color]::FromName($colors[$i-1]))
    try {
        $graphics.FillEllipse($brush,1,1,30,30)
        $icon.Save((Join-Path $folder 'icon.png'),[Drawing.Imaging.ImageFormat]::Png)
    } finally { $brush.Dispose(); $graphics.Dispose(); $icon.Dispose() }
    $manifest | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $folder 'manifest.json') -Encoding ascii
    Set-Content -LiteralPath (Join-Path $folder 'popup.html') -Value "<title>Panel fixture $i</title><p>Browsr test extension $i</p>" -Encoding ascii
    $folder
}
$extensionList = $extensions -join ','
$oldDpi = [BrowsrAddressFixture]::SetThreadDpiAwarenessContext([IntPtr](-4))
$browser = Start-Process $Executable -PassThru -ArgumentList @(
    ('--user-data-dir="' + $profile + '"'), '--no-first-run','--no-default-browser-check',
    ('--load-extension="' + $extensionList + '"'),
    '--disable-background-networking','--start-maximized','--force-renderer-accessibility',$url)
function Capture-OwnedWindow([IntPtr]$handle) {
    if ($handle -eq [IntPtr]::Zero) {throw 'The disposable window was not available for capture'}
    $rect = New-Object BrowsrAddressFixture+Rect
    if (![BrowsrAddressFixture]::GetWindowRect($handle,[ref]$rect)) {throw 'No window bounds'}
    $image = New-Object Drawing.Bitmap ($rect.right-$rect.left),($rect.bottom-$rect.top)
    $graphics = [Drawing.Graphics]::FromImage($image)
    $dc = $graphics.GetHdc()
    try {
        if (![BrowsrAddressFixture]::PrintWindow($handle,$dc,2)) {throw 'Native window capture failed'}
    } finally {
        $graphics.ReleaseHdc($dc)
        $graphics.Dispose()
    }
    return $image
}
function ScreenWindowBounds([IntPtr]$handle) {
    $rect = New-Object BrowsrAddressFixture+Rect
    if (![BrowsrAddressFixture]::GetWindowRect($handle,[ref]$rect)) {throw 'No window bounds for hover capture'}
    return [Drawing.Rectangle]::new($rect.left,$rect.top,($rect.right-$rect.left),($rect.bottom-$rect.top))
}
function Capture-ScreenWindow([IntPtr]$handle) {
    $bounds = ScreenWindowBounds $handle
    if ([BrowsrAddressFixture]::GetForegroundWindow() -ne $handle) {throw 'The browser window lost foreground ownership during hover capture'}
    $image = New-Object Drawing.Bitmap $bounds.Width,$bounds.Height
    $graphics = [Drawing.Graphics]::FromImage($image)
    try {$graphics.CopyFromScreen($bounds.Left,$bounds.Top,0,0,$image.Size)} finally {$graphics.Dispose()}
    return $image
}
function Count-ChangedPixels($before,$after,[Drawing.Rectangle]$screenRegion,[Drawing.Rectangle]$windowBounds,[int]$threshold = 8) {
    $left = [Math]::Max($screenRegion.Left,$windowBounds.Left) - $windowBounds.Left
    $top = [Math]::Max($screenRegion.Top,$windowBounds.Top) - $windowBounds.Top
    $right = [Math]::Min($screenRegion.Right,$windowBounds.Right) - $windowBounds.Left
    $bottom = [Math]::Min($screenRegion.Bottom,$windowBounds.Bottom) - $windowBounds.Top
    $changed = 0
    for ($y=$top; $y -lt $bottom; $y++) {
        for ($x=$left; $x -lt $right; $x++) {
            $a=$before.GetPixel($x,$y); $b=$after.GetPixel($x,$y)
            if ([Math]::Abs($a.R-$b.R)+[Math]::Abs($a.G-$b.G)+[Math]::Abs($a.B-$b.B) -ge $threshold) {$changed++}
        }
    }
    return $changed
}
function Measure-AddressHoverTargets {
    $copy = Wait-For { NamedButton 'Copy\s*&?URL' } 'Copy Link target missing during hover checks'
    $site = Wait-For { NamedButton '^Site controls$' } 'Site controls target missing during hover checks'
    $edit = Wait-For {
        foreach ($entry in (Elements $types::Edit)) {
            $value = $null
            if ($entry.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$value) -and
                $value.Current.Value -like '*workspace.google*') { return $entry }
        }
    } 'Domain field missing during hover checks'
    $editBounds = $edit.Current.BoundingRectangle
    $domain = Elements $types::Text | Where-Object {
        if ($_.Current.Name -notmatch 'workspace\.google\.com') { return $false }
        $bounds = $_.Current.BoundingRectangle
        # The fixture page itself contains its own workspace.google.com
        # sitemap links. Only accept an inline address-bar text node.
        $bounds.Width -gt 0 -and $bounds.Height -gt 0 -and
            $bounds.Left -ge $editBounds.Left -and
            $bounds.Right -le $editBounds.Right -and
            $bounds.Top -ge $editBounds.Top -and
            $bounds.Bottom -le $editBounds.Bottom
    } | Select-Object -First 1
    $copyBounds=$copy.Current.BoundingRectangle; $siteBounds=$site.Current.BoundingRectangle
    if (!$domain -or $domain.Current.BoundingRectangle.Width -lt 20) {
        # Some Chromium builds expose the whole edit control but no child text
        # node. Restrict the fallback to the hostname side of the address field.
        $r=$edit.Current.BoundingRectangle
        $end=[Math]::Min($siteBounds.Left,$r.Right)-4
        $start=[Math]::Max($r.Left+8,$copyBounds.Right+4)
        if ($end-$start -lt 24) {
            # Some builds expose the editable hostname region separately from
            # the adjacent Copy and Site controls. In that case the edit
            # bounds are already the isolated target; the page-text match was
            # filtered above to avoid selecting matching sitemap content.
            $domainRect=[Drawing.Rectangle]::new([int][Math]::Floor($r.Left),[int][Math]::Floor($r.Top),
                [int][Math]::Ceiling($r.Width),[int][Math]::Ceiling($r.Height))
        } else {
            $domainRect=[Drawing.Rectangle]::new([int][Math]::Floor($start),[int][Math]::Floor($r.Top),
                [int][Math]::Ceiling($end-$start),[int][Math]::Ceiling($r.Height))
        }
    } else {
        $r=$domain.Current.BoundingRectangle
        $domainRect=[Drawing.Rectangle]::new([int][Math]::Floor($r.Left),[int][Math]::Floor($r.Top),
            [int][Math]::Ceiling($r.Width),[int][Math]::Ceiling($r.Height))
    }
    $targets=@(
        [pscustomobject]@{Name='copy-link';Rect=[Drawing.Rectangle]::new([int]$copyBounds.Left,[int]$copyBounds.Top,[int]$copyBounds.Width,[int]$copyBounds.Height)},
        [pscustomobject]@{Name='domain';Rect=$domainRect},
        [pscustomobject]@{Name='site-controls';Rect=[Drawing.Rectangle]::new([int]$siteBounds.Left,[int]$siteBounds.Top,[int]$siteBounds.Width,[int]$siteBounds.Height)})
    foreach ($target in $targets) {
        $bounds=ScreenWindowBounds $hwnd
        # The bottom-right of the public text page is blank and lies outside
        # every address-bar target, giving each sample the same resting state.
        [System.Windows.Forms.Cursor]::Position=[Drawing.Point]::new(($bounds.Right-18),($bounds.Bottom-18))
        Start-Sleep -Milliseconds 300
        $resting=Capture-ScreenWindow $hwnd
        try {
            $region=$target.Rect
            [System.Windows.Forms.Cursor]::Position=[Drawing.Point]::new(($region.Left+[int]($region.Width/2)),($region.Top+[int]($region.Height/2)))
            Start-Sleep -Milliseconds 350
            $hover=Capture-ScreenWindow $hwnd
            try {
                $targetDelta=Count-ChangedPixels $resting $hover $region $bounds
                $crop=[Drawing.Rectangle]::new(($region.Left-$bounds.Left),($region.Top-$bounds.Top),$region.Width,$region.Height)
                $restPart=$resting.Clone($crop,$resting.PixelFormat); $hoverPart=$hover.Clone($crop,$hover.PixelFormat)
                try {
                    $restPart.Save((Join-Path $CaptureDirectory "address-hover-$($target.Name)-rest.png"))
                    $hoverPart.Save((Join-Path $CaptureDirectory "address-hover-$($target.Name)-hover.png"))
                } finally {$restPart.Dispose();$hoverPart.Dispose()}
                if ($targetDelta -lt 4) {throw "Hover over $($target.Name) changed only $targetDelta target pixels."}
                foreach ($other in $targets | Where-Object { $_.Name -ne $target.Name }) {
                    # The address field and Copy control share the omnibox
                    # capsule. Its low-alpha hover tint may extend across the
                    # capsule without changing the neighboring control itself;
                    # count only a stronger independent state change there.
                    $adjacentDelta=Count-ChangedPixels $resting $hover $other.Rect $bounds 24
                    if ($adjacentDelta -gt 4) {throw "Hover over $($target.Name) changed adjacent $($other.Name) by $adjacentDelta pixels."}
                }
                Write-Output "Native hover $($target.Name): $targetDelta pixels changed; adjacent targets stayed within 4 pixels."
            } finally {$hover.Dispose()}
        } finally {$resting.Dispose()}
    }
    $bounds=ScreenWindowBounds $hwnd
    [System.Windows.Forms.Cursor]::Position=[Drawing.Point]::new(($bounds.Right-18),($bounds.Bottom-18))
}
function Test-PaintedExtensionIcons($image) {
    $seen = @{}
    foreach ($name in $colors) {
        $seen[[Drawing.Color]::FromName($name).ToArgb()] = $false
    }
    for ($y=16; $y -lt $image.Height; $y+=4) {
        for ($x=12; $x -lt $image.Width; $x+=4) {
            $pixel = $image.GetPixel($x,$y).ToArgb()
            if ($seen.ContainsKey($pixel)) {$seen[$pixel]=$true}
        }
    }
    return $seen.Values -notcontains $false
}
function Elements($type) {
    $condition = New-Object System.Windows.Automation.PropertyCondition($uia::ControlTypeProperty, $type)
    $window.FindAll($scope, $condition) | Where-Object { !$_.Current.IsOffscreen }
}
function NamedButton($pattern) {
    Elements $types::Button | Where-Object { $_.Current.Name -match $pattern } | Select-Object -First 1
}
function Focused {
    if ([BrowsrAddressFixture]::GetForegroundWindow() -ne $hwnd) {
        [void]$activator.AppActivate($browser.Id)
        $null = Wait-For { [BrowsrFixtureFocus]::Select($hwnd,$browser.Id) } 'The public test page lost the foreground.'
    }
}
function Wait-For([scriptblock]$check, [string]$message) {
    $end = (Get-Date).AddSeconds(30)
    do { $found = & $check; if ($found) {return $found}; Start-Sleep -Milliseconds 150 } while ((Get-Date) -lt $end)
    throw $message
}
function Press([string]$keys) {
    Focused
    [System.Windows.Forms.SendKeys]::SendWait($keys)
}
function Find-PanelControl([string]$name, $pattern=$null) {
    $owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty,$browser.Id)
    $named = New-Object System.Windows.Automation.PropertyCondition($uia::NameProperty,$name)
    foreach ($hostWindow in $uia::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children,$owned)) {
        foreach ($item in $hostWindow.FindAll($scope,$named)) {
            if ($item.Current.IsOffscreen -or $item.Current.BoundingRectangle.Width -le 0) {continue}
            $supported=$null
            if (!$pattern -or $item.TryGetCurrentPattern($pattern,[ref]$supported)) {return $item}
        }
    }
}
function Invoke-Control($item) {
    $item.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
}
try {
    $null = Wait-For { $browser.Refresh(); $browser.MainWindowHandle.ToInt64() -and !$browser.HasExited } 'No fixture window'
    $hwnd = $browser.MainWindowHandle
    $window = $uia::FromHandle($hwnd)
    $activator = New-Object -ComObject WScript.Shell
    $null = $activator.AppActivate($browser.Id)
    $null = Wait-For { [BrowsrFixtureFocus]::Select($hwnd, $browser.Id) } 'Could not focus the disposable browser'
    $null = Wait-For { NamedButton 'Copy\s*&?URL' } 'Secure copy control never appeared. Check whether TLS or a redirect changed the page.'
    $null = Wait-For { NamedButton 'site information|site controls' } 'The site controls are missing.'
    foreach ($entry in (Elements $types::Edit)) {
        $value = $null
        if ($entry.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$value) -and
            $value.Current.Value -like '*workspace.google*') {
            Write-Output "Resting field '$($value.Current.Value)' at $($entry.Current.BoundingRectangle)"
        }
    }
    Focused
    $height = [int]([BrowsrAddressFixture]::GetDpiForWindow($hwnd) * .61)
    $image = Capture-OwnedWindow $hwnd
    try {
        foreach ($detail in $false,$true) {
            $width = if ($detail) {760} else {$image.Width}
            $x = [int](($image.Width-$width)/2)
            $part = $image.Clone([Drawing.Rectangle]::new($x,0,$width,($height+12)),$image.PixelFormat)
            $name = if ($detail) {'secure-toolbar-detail.png'} else {'secure-toolbar.png'}
            try {$part.Save((Join-Path $CaptureDirectory $name))} finally {$part.Dispose()}
        }
    } finally {$image.Dispose()}
    if (NamedButton 'Bookmark this tab|Edit bookmark for this tab') { throw 'The idle secure host still shows a bookmark star.' }
    $painted = Get-FixtureImageText (Join-Path $CaptureDirectory 'secure-toolbar-detail.png')
    if ($painted -notmatch 'workspace\.google\.com') {throw "The painted toolbar truncated the host. Windows read '$painted'."}
    Measure-AddressHoverTargets
    Focused
    $copyBounds = (NamedButton 'Copy\s*&?URL').Current.BoundingRectangle
    $siteBounds = (NamedButton '^Site controls$').Current.BoundingRectangle
    $addressX = [int](($copyBounds.Right + $siteBounds.Left) / 2)
    $addressY = [int](($copyBounds.Top + $copyBounds.Bottom) / 2)
    [System.Windows.Forms.Cursor]::Position = [Drawing.Point]::new($addressX, $addressY)
    [BrowsrAddressFixture]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero)
    [BrowsrAddressFixture]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero)
    $centeredEdit = Wait-For {
        Elements $types::Edit | Where-Object {
            $value = $null
            $_.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$value) -and
                $value.Current.Value -eq $url -and
                $_.Current.BoundingRectangle.Top -gt $copyBounds.Bottom
        } | Select-Object -First 1
    } 'Clicking the address did not open the centered editor with the full URL.'
    $windowBounds = ScreenWindowBounds $hwnd
    $center = $centeredEdit.Current.BoundingRectangle
    if ([Math]::Abs(($center.Left + $center.Right) / 2 - ($windowBounds.Left + $windowBounds.Right) / 2) -gt 80) {
        throw 'The address editor is not centered in the window.'
    }
    Press '{ESC}'
    Invoke-Control (NamedButton '^Site controls$')
    try {
        $share = Wait-For {Find-PanelControl 'Share URL'} 'The site panel did not open.'
    } catch {
        $owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty,$browser.Id)
        foreach ($fixture in $uia::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children,$owned)) {
            $fixture.FindAll($scope,[System.Windows.Automation.Condition]::TrueCondition) |
                ForEach-Object { "$($_.Current.ControlType.ProgrammaticName) $($_.Current.Name)" } |
                Add-Content -LiteralPath (Join-Path $CaptureDirectory 'fixture-uia.txt')
        }
        throw
    }
    foreach ($name in @('Add extensions','Secure','More actions') + @(1..6 | ForEach-Object { "Panel fixture $_" })) {
        $null=Wait-For { Find-PanelControl $name } "Missing panel action $name"
    }
    $toggleElement = Wait-For { Find-PanelControl 'Automatic Picture-In-Picture' ([System.Windows.Automation.TogglePattern]::Pattern) } 'No accessible automatic picture-in-picture switch'
    $togglePattern=$toggleElement.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern)
    $priorState=$togglePattern.Current.ToggleState
    $togglePattern.Toggle()
    $null=Wait-For { $togglePattern.Current.ToggleState -ne $priorState } 'Site permission failed to change'
    $shareBox=$share.Current.BoundingRectangle
    $popup = [BrowsrAddressFixture]::FindPopup($browser.Id, [int]($shareBox.Left+$shareBox.Width/2),
                                             [int]($shareBox.Top+$shareBox.Height/2))
    # The native compositor may expose the popup's accessible children before
    # its first nonblank frame. Require painted chrome and retain the on-state.
    $null = Wait-For {
        $rect = New-Object BrowsrAddressFixture+Rect
        if (![BrowsrAddressFixture]::GetWindowRect($popup,[ref]$rect) -or
            ![BrowsrAddressFixture]::OwnsRegion($browser.Id,$rect)) {return $false}
        $popupImage = New-Object Drawing.Bitmap ($rect.right-$rect.left),($rect.bottom-$rect.top)
        try {
            $graphics = [Drawing.Graphics]::FromImage($popupImage)
            try {$graphics.CopyFromScreen($rect.left,$rect.top,0,0,$popupImage.Size)} finally {$graphics.Dispose()}
            if (![BrowsrAddressFixture]::OwnsRegion($browser.Id,$rect)) {return $false}
            if (!(Test-PaintedExtensionIcons $popupImage)) {return $false}
            for ($y=15; $y -lt $popupImage.Height; $y+=18) {
                for ($x=15; $x -lt $popupImage.Width; $x+=18) {
                    $color = $popupImage.GetPixel($x,$y)
                    if ($color.R -gt 170 -and $color.R -gt $color.B + 40) {
                        $popupImage.Save((Join-Path $CaptureDirectory 'site-controls.png'))
                        return $true
                    }
                }
            }
        } finally {$popupImage.Dispose()}
    } 'Could not capture all six real extension icons and the on-state of the site permission switch'
    $togglePattern.Toggle()
    $null=Wait-For { $togglePattern.Current.ToggleState -eq $priorState } 'Site permission failed to change back'
    Invoke-Control (Find-PanelControl 'Secure')
    $null=Wait-For { !(Find-PanelControl 'Share URL') } 'Security action left the site panel open'
    $null=Wait-For { Find-PanelControl 'Connection is secure' } 'Security action did not open page information'
    if ($uia::FocusedElement.Current.ProcessId -ne $browser.Id) {throw 'Security popup lost focus'}
    [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
    Invoke-Control (NamedButton '^Site controls$')
    $extension = Wait-For { Find-PanelControl 'Panel fixture 3' ([System.Windows.Automation.InvokePattern]::Pattern) } 'No extension action'
    Invoke-Control $extension
    $null = Wait-For { Find-PanelControl 'Browsr test extension 3' } 'Extension did not open its actual popup'
    if ($uia::FocusedElement.Current.ProcessId -ne $browser.Id) { throw 'Extension popup lost focus' }
    [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
    Invoke-Control (NamedButton '^Site controls$')
    Invoke-Control (Wait-For { Find-PanelControl 'Share URL' ([System.Windows.Automation.InvokePattern]::Pattern) } 'Share URL was unavailable')
    $null = Wait-For { Find-PanelControl 'Copy link' } 'Share URL did not offer the current page link'
    if ($uia::FocusedElement.Current.ProcessId -ne $browser.Id) { throw 'Share controls lost focus' }
    [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
    Write-Output 'PASS Share URL menu, real extension popup, automatic PiP permission in both directions, and Secure page information'
    Press '^l'
    $null = Wait-For {
        Elements $types::Edit | Where-Object {
            $value = $null
            $_.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$value) -and
                $value.Current.Value -eq $url
        }
    } 'Editing the compact host did not reveal the full path.'
    Press '{ESC}'
    # File pages take the ordinary origin path and retain their local-file
    # indicator. Opening a new window in this disposable profile cannot affect
    # the user's session or the system's default handler.
    $document = Join-Path $profile 'identity.html'
    Set-Content -LiteralPath $document -Value '<title>Browsr local identity fixture</title><p>Local file</p>'
    $localUrl = ([Uri]$document).AbsoluteUri
    Start-Process $Executable -ArgumentList @(
        ('--user-data-dir="' + $profile + '"'), '--new-window', $localUrl)
    $null = Wait-For {
        $localWindow = $uia::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children,
            [System.Windows.Automation.Condition]::TrueCondition) |
            Where-Object { $_.Current.ProcessId -eq $browser.Id -and $_.Current.Name -like 'Browsr local identity fixture*' } |
            Select-Object -First 1
        if ($localWindow) { $script:window = $localWindow; $script:hwnd = [IntPtr]$localWindow.Current.NativeWindowHandle; $true }
    } 'Local file fixture did not load.'
    if (NamedButton 'Copy\s*&?URL') {throw 'Local file incorrectly used the compact secure-host presentation.'}
    $null = Wait-For { [BrowsrFixtureFocus]::Select($hwnd, $browser.Id) } 'Could not focus local file window'
    Press '^l'
    $null = Wait-For {
        Elements $types::Edit | Where-Object {
            $value = $null
            $_.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$value) -and
                $value.Current.Value -eq $localUrl
        }
    } 'File address editing omitted the scheme or path.'
    Press '{ESC}'
    Press '%{F4}'
    Write-Output 'PASS fully painted workspace.google.com, site controls, full HTTPS path, local file scheme/path.'
} finally {
    $end = (Get-Date).AddSeconds(8)
    while (!$browser.HasExited -and (Get-Date) -lt $end) {
        $browser.Refresh()
        if ($browser.MainWindowHandle -ne [IntPtr]::Zero) { [void]$browser.CloseMainWindow() }
        [void]$browser.WaitForExit(400)
    }
    if ($oldDpi -ne [IntPtr]::Zero) { [void][BrowsrAddressFixture]::SetThreadDpiAwarenessContext($oldDpi) }
}
