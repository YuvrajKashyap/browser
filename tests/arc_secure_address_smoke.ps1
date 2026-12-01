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
}
"@
$uia = [System.Windows.Automation.AutomationElement]
$types = [System.Windows.Automation.ControlType]
$scope = [System.Windows.Automation.TreeScope]::Descendants
$url = 'https://workspace.google.com/robots.txt'
$profile = Join-Path $env:TEMP ('browsr-host-' + [guid]::NewGuid())
$null = New-Item -ItemType Directory -Path $CaptureDirectory
$oldDpi = [BrowsrAddressFixture]::SetThreadDpiAwarenessContext([IntPtr](-4))
$browser = Start-Process $Executable -PassThru -ArgumentList @(
    ('--user-data-dir="' + $profile + '"'), '--no-first-run','--no-default-browser-check',
    '--disable-background-networking','--start-maximized','--force-renderer-accessibility',$url)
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
    $bounds = [System.Windows.Forms.Screen]::FromHandle($hwnd).WorkingArea
    $height = [int]([BrowsrAddressFixture]::GetDpiForWindow($hwnd) * .61)
    $image = New-Object Drawing.Bitmap $bounds.Width,$height
    $graphics = [Drawing.Graphics]::FromImage($image)
    try {
        $graphics.CopyFromScreen($bounds.Left,$bounds.Top,0,0,$image.Size)
        $image.Save((Join-Path (Resolve-Path $CaptureDirectory) 'secure-toolbar.png'))
        $crop = [Drawing.Rectangle]::new([int]($image.Width/2)-380,0,760,$height)
        $detail = $image.Clone($crop,$image.PixelFormat)
        try {$detail.Save((Join-Path (Resolve-Path $CaptureDirectory) 'secure-toolbar-detail.png'))}
        finally {$detail.Dispose()}
    } finally { $graphics.Dispose(); $image.Dispose() }
    if (NamedButton 'Bookmark this tab|Edit bookmark for this tab') { throw 'The idle secure host still shows a bookmark star.' }
    $painted = Get-FixtureImageText (Join-Path $CaptureDirectory 'secure-toolbar-detail.png')
    if ($painted -notmatch 'workspace\.google\.com') {throw "The painted toolbar truncated the host. Windows read '$painted'."}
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
