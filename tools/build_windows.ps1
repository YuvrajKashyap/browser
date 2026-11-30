# SPDX-License-Identifier: GPL-3.0-only
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$SourceDirectory,
    [Parameter(Mandatory)][string]$DepotToolsDirectory,
    [switch]$PrepareOnly
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot
$revision = (Get-Content (Join-Path $repo CHROMIUM_REVISION) -Raw).Trim()
$patch = Join-Path $repo 'patches/windows-brand.patch'
$git = (Get-Command git.exe).Source
$env:PATH = "$(Resolve-Path $DepotToolsDirectory);$env:PATH"
$env:DEPOT_TOOLS_WIN_TOOLCHAIN = '0'

function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE" }
}

Push-Location -LiteralPath $SourceDirectory
try {
    $head = & $git rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or $head -ne $revision) {
        throw "Expected a dedicated Chromium checkout at $revision."
    }
    if (!(Test-Path -LiteralPath ../.gclient)) { throw 'Missing parent .gclient configuration.' }
    & $git apply --reverse --check $patch 2>$null
    $alreadyPatched = $LASTEXITCODE -eq 0
    if ($alreadyPatched) { Invoke-Checked $git @('apply','--reverse',$patch) }
    try {
        Invoke-Checked gclient.bat @('sync','--no-history','--shallow','--nohooks','--jobs','6','--revision',"src@$revision")
    } finally {
        if ($alreadyPatched) { Invoke-Checked $git @('apply',$patch) }
    }
    if (!$alreadyPatched) { Invoke-Checked $git @('apply',$patch) }
    if ($PrepareOnly) { return }

    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    $vs = & $vswhere -latest -products '*' -version '[18.0,19.0)' -requires Microsoft.VisualStudio.Component.VC.ATLMFC -property installationPath
    if (!$vs) { throw 'Install Visual Studio 2026 Build Tools with C++ and ATL/MFC.' }
    $env:vs2026_install = $vs
    Invoke-Checked gclient.bat @('runhooks')
    New-Item -ItemType Directory -Force out/Browsr | Out-Null
    if (!(Test-Path out/Browsr/args.gn)) {
        Set-Content out/Browsr/args.gn -Encoding ascii -Value @(
            'is_debug = false', 'is_component_build = false', 'symbol_level = 0',
            'blink_symbol_level = 0', 'v8_symbol_level = 0', 'target_cpu = "x64"'
        )
    }
    Invoke-Checked gn.bat @('gen','out/Browsr')
    Invoke-Checked autoninja.bat @('-C','out/Browsr','chrome')
} finally {
    Pop-Location
}
