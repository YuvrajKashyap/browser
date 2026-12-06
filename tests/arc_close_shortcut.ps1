# SPDX-License-Identifier: GPL-3.0-only
param([Parameter(Mandatory)][string]$Executable, [string]$Scratch = $env:TEMP, [switch]$PrivateKeys)
$ErrorActionPreference = 'Stop'
if ($PrivateKeys) {
    . (Join-Path $PSScriptRoot 'private_window_input.ps1')
    Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
}
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class CloseFixtureInput {
    [DllImport("user32.dll")] static extern void keybd_event(byte key,byte scan,uint flags,UIntPtr extra);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [StructLayout(LayoutKind.Sequential)] struct Point {public int x,y;}
    [StructLayout(LayoutKind.Sequential)] struct Rect {public int x,y,right,bottom;}
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr w, out Rect r);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x,int y);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point p);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr w,uint flag);
    [DllImport("user32.dll")] static extern void mouse_event(uint flag,int x,int y,uint data,UIntPtr extra);
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr c);
    public static bool ClickContent(IntPtr window) {
        Rect r;if(!GetWindowRect(window,out r))return false;
        Point p=new Point { x=(r.x+r.right)/2,y=(r.y+r.bottom)/2 };
        if(GetAncestor(WindowFromPoint(p),2)!=window || !SetCursorPos(p.x,p.y))return false;
        mouse_event(2,0,0,0,UIntPtr.Zero); mouse_event(4,0,0,0,UIntPtr.Zero);
        return true;
    }
    public static bool Send(IntPtr window,byte modifier,byte key) {
        if (GetForegroundWindow() != window) return false;
        keybd_event(modifier,0,0,UIntPtr.Zero); keybd_event(key,0,0,UIntPtr.Zero);
        System.Threading.Thread.Sleep(60);
        keybd_event(key,0,2,UIntPtr.Zero); keybd_event(modifier,0,2,UIntPtr.Zero);
        return true;
    }
}
"@

$fixture = New-Item -ItemType Directory (Join-Path $Scratch ('browsr-close-key-' + [guid]::NewGuid()))
$profile = Join-Path $fixture.FullName 'profile'
$pages = foreach ($name in 'A','B','C') {
    $file = Join-Path $fixture.FullName "$name.html"
    Set-Content -LiteralPath $file -Value "<title>Close fixture $name</title><p>$name</p>"
    ([uri]$file).AbsoluteUri
}
$launch = @("--user-data-dir=`"$profile`"",'--no-first-run','--no-default-browser-check',
    '--disable-background-mode','--remote-debugging-port=0','--start-maximized') + $pages
$process = Start-Process -FilePath $Executable -ArgumentList $launch -PassThru
function Await([scriptblock]$check,[string]$label) {
    $limit = (Get-Date).AddSeconds(30)
    do {
        $process.Refresh()
        if ($process.HasExited) {throw "Window exited during $label"}
        if (& $check) {return}
        Start-Sleep -Milliseconds 120
    } while ((Get-Date) -lt $limit)
    $actual = @(Targets | ForEach-Object {$_.title + " " + $_.url}) -join ", "
    throw "Timed out during $label. Window title '$($process.MainWindowTitle)'. Targets $actual"
}
function Targets {
    Invoke-RestMethod "$api/json/list" -TimeoutSec 4 | ForEach-Object {$_} | Where-Object type -eq page
}
function Send-Owned([string]$keys) {
    if ($PrivateKeys) {
        if ($keys -eq '^w') {
            [BrowsrSmokeWindow]::Dispatch($window,$process.Id,0x57,$true,$false,$true,$false)
            [BrowsrSmokeWindow]::Dispatch($window,$process.Id,0x57,$false,$false,$true,$false)
        } else {
            [BrowsrSmokeWindow]::Dispatch($window,$process.Id,0x73,$true,$true,$false,$false)
        }
        return
    }
    if (![BrowsrFixtureFocus]::Select($window,$process.Id)) {throw 'Could not focus the fixture'}
    $sent = if ($keys -eq '^w') {[CloseFixtureInput]::Send($window,0x11,0x57)} else {[CloseFixtureInput]::Send($window,0x12,0x73)}
    if (!$sent) {throw 'Window lost focus before key input'}
}
function Active([string]$name) {
    $process.Refresh()
    if ($PrivateKeys) {return [Windows.Automation.AutomationElement]::FromHandle($window).Current.Name.Contains("Close fixture $name")}
    return $process.MainWindowTitle.Contains("Close fixture $name")
}
try {
    $portFile = Join-Path $profile 'DevToolsActivePort'
    Await {Test-Path -LiteralPath $portFile} 'debugging port'
    $api = 'http://127.0.0.1:' + (Get-Content $portFile -First 1)
    Await { @(Targets | Where-Object {$_.url -in $pages}).Count -eq 3 } 'three ordered tabs'
    if ($PrivateKeys) {
        $findWindow = { [BrowsrSmokeWindow]::OwnedWindows($process.Id) | Where-Object {
            [Windows.Automation.AutomationElement]::FromHandle($_).Current.Name -like 'Close fixture* - Browsr'} | Select-Object -First 1
        }
        Await $findWindow 'painted fixture window'
        $window = & $findWindow
    } else {$window=$process.MainWindowHandle}
    if (!$window) {throw 'No browser window for the synthetic pages'}
    $targetsByUrl = @{}
    foreach ($target in Targets) {$targetsByUrl[$target.url] = $target.id}
    foreach ($index in 0,2) {
        $id = $targetsByUrl[$pages[$index]]
        Invoke-RestMethod "$api/json/activate/$id" | Out-Null
        Await { Active @('A','B','C')[$index] } "activate fixture index $index"
    }
    if (!$PrivateKeys) {
        [void][CloseFixtureInput]::SetThreadDpiAwarenessContext([IntPtr](-4))
        if (![BrowsrFixtureFocus]::Select($window,$process.Id) -or ![CloseFixtureInput]::ClickContent($window)) {throw 'Could not focus an owned synthetic page'}
    }
    Send-Owned '^w'
    Await { (Active 'A') -and @(Targets | Where-Object {$_.id -eq $targetsByUrl[$pages[2]]}).Count -eq 0 } 'previously used nonadjacent tab A'
    Send-Owned '^w'
    Await { (Active 'B') -and @(Targets).Count -eq 1 } 'last ordinary tab B'
    Send-Owned '^w'
    Await { $targets = @(Targets); $targets.Count -eq 1 -and $targets[0].url -eq 'chrome://new-tab-page/browsr-empty.html' } 'themed empty Space'
    if (!$PrivateKeys -and $process.MainWindowHandle -ne $window) {throw 'The last tab replaced the original window'}
    $empty = @(Targets)[0]
    node (Join-Path $PSScriptRoot 'arc_empty_space_page.mjs') $empty.webSocketDebuggerUrl
    if ($LASTEXITCODE -ne 0) {throw 'Empty Space renderer verification failed'}
    Send-Owned '%{F4}'
    if (!$process.WaitForExit(65000) -or $process.ExitCode -ne 0) {throw 'Explicit Close window did not exit cleanly'}
    Write-Output 'PASS Ctrl+W restores nonadjacent MRU, closing the final tab preserves the themed window, and Alt+F4 closes it.'
} finally {
    $process.Refresh()
    if (!$process.HasExited) {
        [void]$process.CloseMainWindow()
        if (!$process.WaitForExit(10000)) {$process.Kill(); $process.WaitForExit()}
    }
}
