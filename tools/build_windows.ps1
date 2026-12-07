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
$patches = Get-Content (Join-Path $repo 'patches/series') | ForEach-Object {
    Join-Path $repo "patches/$_"
}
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
    $removed = [System.Collections.Generic.Stack[string]]::new()
    try {
        for ($i = $patches.Count - 1; $i -ge 0; $i--) {
            $patch = $patches[$i]
            & $git apply --reverse --check $patch 2>$null
            if ($LASTEXITCODE -eq 0) {
                Invoke-Checked $git @('apply','--reverse',$patch)
                $removed.Push($patch)
            }
        }
        Invoke-Checked gclient.bat @('sync','--no-history','--shallow','--nohooks','--jobs','4','--revision',"src@$revision")
    } catch {
        while ($removed.Count) {
            Invoke-Checked $git @('apply',$removed.Pop())
        }
        throw
    }
    foreach ($patch in $patches) {
        & $git apply --reverse --check $patch 2>$null
        if ($LASTEXITCODE -ne 0) { Invoke-Checked $git @('apply',$patch) }
    }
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
    # Developer builds otherwise embed Chromium's placeholder license page.
    $argsFile = 'out/Browsr/args.gn'
    if (!(Select-String -Path $argsFile -Pattern '^\s*generate_about_credits\s*=')) {
        Add-Content -Path $argsFile -Encoding ascii -Value "`ngenerate_about_credits = true"
    }
    Invoke-Checked gn.bat @('gen','out/Browsr')
    Invoke-Checked autoninja.bat @('-j','4','-C','out/Browsr','chrome','notification_helper')
} finally {
    Pop-Location
}
