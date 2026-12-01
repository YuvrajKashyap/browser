# SPDX-License-Identifier: GPL-3.0-only
# Verify a real Windows Default Apps navigation without clicking a default.
param([Parameter(Mandatory)][string]$Executable)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
$uia = [Windows.Automation.AutomationElement]
$scope = [Windows.Automation.TreeScope]
function Read-Choices {
    foreach ($scheme in 'http','https') {
        (Get-ItemProperty -LiteralPath "HKCU:/Software/Microsoft/Windows/Shell/Associations/UrlAssociations/$scheme/UserChoice" -EA SilentlyContinue).ProgId
    }
}
function Wait-For([scriptblock]$probe, [string]$message) {
    $deadline = (Get-Date).AddSeconds(15)
    do {
        $value = & $probe
        if ($value) { return $value }
        Start-Sleep -Milliseconds 200
    } while ((Get-Date) -lt $deadline)
    throw $message
}
$before = @(Read-Choices)
$cap = (Get-ItemProperty -LiteralPath 'HKCU:/Software/RegisteredApplications').Browsr
if ($cap -ne 'Software\Clients\StartMenuInternet\Browsr\Capabilities') { throw 'Canonical Browsr registration is required' }
function Get-SettingsWindows {
    Get-Process SystemSettings,ApplicationFrameHost -ErrorAction SilentlyContinue |
        Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero -and $_.MainWindowTitle -eq 'Settings' }
}
$priorWindows = @(Get-SettingsWindows | ForEach-Object MainWindowHandle)
$folder = New-Item -ItemType Directory (Join-Path $env:TEMP ('browsr-default-settings-' + [guid]::NewGuid()))
$page = Join-Path $folder.FullName 'test.html'
'<title>Browsr Default Apps QA</title>' | Set-Content -LiteralPath $page
$p = Start-Process -PassThru -FilePath (Resolve-Path $Executable).Path -ArgumentList @(
    "--user-data-dir=`"$(Join-Path $folder.FullName 'user')`"", '--no-first-run','--no-default-browser-check',
    '--force-renderer-accessibility','--disable-background-mode',([Uri]$page).AbsoluteUri)
try {
    $handle = Wait-For {$p.Refresh(); if ($p.MainWindowTitle -like 'Browsr Default Apps QA*') { $p.MainWindowHandle }} 'Disposable window missing'
    if (![BrowsrFixtureFocus]::Select($handle,$p.Id)) { throw 'Could not focus the fixture' }
    [Windows.Forms.SendKeys]::SendWait('%f')
    $owned = New-Object Windows.Automation.PropertyCondition($uia::ProcessIdProperty,$p.Id)
    $named = New-Object Windows.Automation.PropertyCondition($uia::NameProperty,'Set Browsr as Default Browser')
    $item = Wait-For {
        foreach ($window in $uia::RootElement.FindAll($scope::Children,$owned)) {
            $item = $window.FindFirst($scope::Descendants,$named)
            if ($item) { return $item }
        }
    } 'Native menu command missing'
    $item.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    $settings = Wait-For {
        foreach ($candidate in Get-SettingsWindows) {
            $handle = $candidate.MainWindowHandle
            if ($handle -eq [IntPtr]::Zero) { continue }
            try { $win = $uia::FromHandle($handle) }
            catch [Windows.Automation.ElementNotAvailableException] { continue }
            $names = @($win.FindAll($scope::Descendants,[Windows.Automation.Condition]::TrueCondition) |
                ForEach-Object { $_.Current.Name })
            if (($names -contains 'Browsr') -and ($names -match '(?i)^HTTPS?$|Set default|Set as default')) {
                return $candidate
            }
        }
    } 'Windows did not display the Browsr-specific Default Apps page'
    if ((@(Read-Choices) -join '|') -ne ($before -join '|')) { throw 'HTTP or HTTPS default changed' }
    Write-Output 'PASS Browsr menu opened its Windows Default Apps page and preserved HTTP and HTTPS choices.'
    if ($priorWindows -notcontains $settings.MainWindowHandle) { [void]$settings.CloseMainWindow() }
} finally {
    if (!$p.HasExited) { [void]$p.CloseMainWindow(); [void]$p.WaitForExit(20000) }
}
