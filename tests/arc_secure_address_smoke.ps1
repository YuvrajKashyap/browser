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
$null = New-Item -ItemType Directory -Path $CaptureDirectory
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
    $folder = (New-Item -ItemType Directory -Path (Join-Path $CaptureDirectory "test-extension-$i")).FullName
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
    Focused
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
