# SPDX-License-Identifier: GPL-3.0-only
param([Parameter(Mandatory)][string]$Executable, [string]$EvidenceDirectory)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,WindowsBase,System.Windows.Forms
$automation = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]
$controlType = [System.Windows.Automation.ControlType]
$profileRoot = New-Item -ItemType Directory (Join-Path $env:TEMP ("browsr-menu-fixture-" + [guid]::NewGuid()))
$page = Join-Path $profileRoot.FullName 'menu.html'
'<title>Browsr menu QA</title><body>Menu fixture</body>' | Set-Content -LiteralPath $page
if ($EvidenceDirectory) { [void][IO.Directory]::CreateDirectory($EvidenceDirectory) }
function Wait-Until([scriptblock]$Test, [string]$Failure) {
    $until = (Get-Date).AddSeconds(8)
    do {
        $value = & $Test
        if ($value) { return $value }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $until)
    throw $Failure
}
function Send-FixtureKey([string]$Keys) {
    if ($automation::FocusedElement.Current.ProcessId -ne $process.Id) {
        throw 'The disposable fixture lost keyboard focus.'
    }
    [Windows.Forms.SendKeys]::SendWait($Keys)
}
function Get-Controls($parent, $type) {
    $condition = New-Object Windows.Automation.PropertyCondition($automation::ControlTypeProperty, $type)
    $parent.FindAll($scope::Descendants, $condition) |
        Where-Object { !$_.Current.IsOffscreen -and $_.Current.BoundingRectangle.Width -gt 0 }
}
function Get-MenuNames {
    $owner = New-Object Windows.Automation.PropertyCondition($automation::ProcessIdProperty,$process.Id)
    @($automation::RootElement.FindAll($scope::Children,$owner) | ForEach-Object {
        Get-Controls $_ $controlType::MenuItem | ForEach-Object { $_.Current.Name }
    })
}
function Assert-Menu([string]$Mode) {
    $null = Wait-Until { @(Get-MenuNames) -match '^Settings' } "Settings missing in $Mode menu"
    $names = @(Get-MenuNames)
    if ($EvidenceDirectory) { $names | Set-Content (Join-Path $EvidenceDirectory "$Mode.txt") }
    foreach ($label in @('Set Browsr as Default Browser','Spaces','Tabs','Extensions','Developer','Help','Print','Close')) {
        if (!($names -match "^$label\b")) { throw "Missing $label in $Mode menu: $($names -join ', ')" }
    }
}
foreach ($mode in @('arc','standard')) {
    $argsList = @("--user-data-dir=`"$(Join-Path $profileRoot.FullName $mode)`"",
        '--new-window','--no-first-run','--no-default-browser-check','--lang=en-US',
        '--force-renderer-accessibility','--disable-background-mode','--window-size=1100,760')
    if ($mode -eq 'standard') { $argsList += '--disable-features=SteddingArcStyleWindow' }
    $argsList += ([Uri]$page).AbsoluteUri
    # The import dialog can auto-preview the source under LOCALAPPDATA. Give
    # this disposable process its own discovery root.
    $previousLocal = $env:LOCALAPPDATA
    try {
        $env:LOCALAPPDATA = $profileRoot.FullName
        $process = Start-Process -FilePath (Resolve-Path $Executable).Path -ArgumentList $argsList -PassThru
    } finally { $env:LOCALAPPDATA = $previousLocal }
    try {
        $handle = Wait-Until {
            $process.Refresh()
            if ($process.MainWindowTitle -like 'Browsr menu QA*') { $process.MainWindowHandle }
        } 'The disposable window failed to load.'
        if (![BrowsrFixtureFocus]::Select($handle,$process.Id)) { throw 'Could not focus menu fixture' }
        $window = $automation::FromHandle($handle)
        if ($mode -eq 'arc') {
            foreach ($state in @('anchored','folded')) {
                if ($state -eq 'folded') { Send-FixtureKey '^s'; Start-Sleep -Milliseconds 350 }
                $buttons = @(Get-Controls $window $controlType::Button)
                $left = @($buttons | Where-Object { $_.Current.Name -eq 'Browsr menu' })
                $stock = @($buttons | Where-Object { $_.Current.Name -match 'Customize and control' })
                if ($left.Count -ne 1 -or $stock.Count) { throw "Duplicate or missing app menu in $state frame" }
                if ($state -eq 'anchored') {
                    $frame = $window.Current.BoundingRectangle
                    $row = $buttons | Where-Object {
                        $_.Current.Name -eq 'New Tab' -and $_.Current.BoundingRectangle.Width -gt 100 -and
                        $_.Current.BoundingRectangle.Left -lt $frame.Left + .35*$frame.Width
                    } | Select-Object -First 1
                    if (!$row) { throw 'The sidebar New Tab row was missing.' }
                    $box = $row.Current.BoundingRectangle
                    $pixels = @('-m','tests.arc_menu_hover_pixels',$process.Id,$handle.ToInt64(),
                        [int]$box.Left,[int]$box.Top,[int]$box.Right,[int]$box.Bottom)
                    if ($EvidenceDirectory) { $pixels += @('--evidence',$EvidenceDirectory) }
                    & python @pixels
                    if ($LASTEXITCODE) { throw 'New Tab and Clear hover comparison failed.' }
                }
                Send-FixtureKey '{F10}'
                $null = Wait-Until { $automation::FocusedElement.Current.Name -eq 'Browsr menu' } "F10 did not focus $state left glyph."
                Send-FixtureKey '{ENTER}'
                Assert-Menu $state
                if ($state -eq 'anchored') {
                    Send-FixtureKey '{HOME}'
                    for ($i = 0; $i -lt 24 -and $automation::FocusedElement.Current.Name -notmatch '^Help\b'; $i++) {
                        Send-FixtureKey '{DOWN}'
                    }
                    if ($automation::FocusedElement.Current.Name -notmatch '^Help\b') { throw 'Could not focus Help' }
                    Send-FixtureKey '{RIGHT}'
                    [void](Wait-Until { @(Get-MenuNames) -match '^About Browsr\b' } 'Help is missing About Browsr')
                    Send-FixtureKey '{LEFT}'
                }
                Send-FixtureKey '{ESC}'
                $null = Wait-Until { -not (@(Get-MenuNames) -match '^Settings') } 'Escape left menu open'
                Send-FixtureKey '%f'
                Assert-Menu "$state-accelerator"
                if ($state -eq 'anchored') {
                    # Exercise the bundled Arc entry from the real left menu.
                    Send-FixtureKey '{HOME}{DOWN}{RIGHT}'
                    [void](Wait-Until {
                        $items = @(Get-MenuNames)
                        ($items -match '^Arc Workspace') -and ($items -match '^Other Browsers')
                    } 'Arc and generic importer submenu entries were not both exposed')
                    $expected = Join-Path (Split-Path (Resolve-Path $Executable).Path) 'arc-importer/pythonw.exe'
                    $prior = @(Get-Process pythonw -ErrorAction SilentlyContinue | ForEach-Object Id)
                    Send-FixtureKey '{ENTER}'
                    $importer = Wait-Until {
                        Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object {
                            $prior -notcontains $_.Id -and $_.Path -eq [IO.Path]::GetFullPath($expected) -and
                            $_.MainWindowTitle -like 'Import from Arc*Browsr'
                        } | Select-Object -First 1
                    } 'The installed Arc importer did not open'
                    [void]$importer.CloseMainWindow()
                    if (!$importer.WaitForExit(12000)) { throw 'The importer failed to close normally' }
                    if (![BrowsrFixtureFocus]::Select($handle,$process.Id)) { throw 'Could not refocus the fixture' }
                    Write-Output 'PASS Arc Workspace launches the version-local importer; Other Browsers is available beside it.'
                } else {
                    Send-FixtureKey '{ESC}'
                }
            }
        } else {
            $buttons = @(Get-Controls $window $controlType::Button)
            if ($buttons.Current.Name -contains 'Browsr menu') { throw 'Arc menu leaked into stock frame.' }
            Send-FixtureKey '%f'
            $null = Wait-Until { @(Get-MenuNames) -match '^Settings' } 'Standard frame menu failed to open.'
            if (@(Get-MenuNames) -match '^Spaces$') { throw 'Standard frame showed Arc menu.' }
            Send-FixtureKey '{ESC}'
        }
    } finally {
        if (!$process.HasExited) { [void]$process.CloseMainWindow(); [void]$process.WaitForExit(20000) }
    }
}
Write-Output 'PASS one Arc menu in anchored/folded modes, F10/Enter and Alt+F open it, standard frame retains its native menu.'
