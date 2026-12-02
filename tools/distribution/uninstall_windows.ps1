# SPDX-License-Identifier: GPL-3.0-only
[CmdletBinding()]
param(
    [switch]$Quiet,
    [string]$RegistryPrefix = ''
)
$ErrorActionPreference = 'Stop'

function Report([string]$Text, [bool]$Problem = $false) {
    if ($Quiet) { Write-Output $Text; return }
    Add-Type -AssemblyName System.Windows.Forms
    $icon = if ($Problem) { 'Error' } else { 'Information' }
    [void][Windows.Forms.MessageBox]::Show($Text, 'Uninstall Browsr', 'OK', $icon)
}
function Direct([string]$Path) {
    $full = [IO.Path]::GetFullPath($Path)
    for ($part = $full; $part; $part = [IO.Path]::GetDirectoryName($part)) {
        if ((Test-Path -LiteralPath $part) -and
            ((Get-Item -Force -LiteralPath $part).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Uninstall stopped at a redirected path: $part"
        }
    }
    return $full
}
function Digest([string]$Path) {
    $algorithm = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($Path)
    try { return [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }
    finally { $stream.Dispose(); $algorithm.Dispose() }
}
function Value([string]$Key, [string]$Name) {
    $item = Get-Item -LiteralPath "$script:hive\$Key" -ErrorAction SilentlyContinue
    if ($item) { return $item.GetValue($Name) }
}
function OwnsHandler([string]$Key) {
    $command = Value "$Key\shell\open\command" ''
    if ((Value $Key 'BrowsrInstallRoot') -ne $script:root -or !$command -or
        $command -notmatch '^"([^"]+)" --user-data-dir=') { return $false }
    $exe = $Matches[1]
    return (Split-Path -Leaf $exe) -eq 'chrome.exe' -and (Split-Path -Parent $exe) -in $script:releases.Folder
}
function Remove-OwnedKey([string]$Key) {
    if (OwnsHandler $Key) {
        Remove-Item -LiteralPath "$script:hive\$Key" -Recurse
    }
}
try {
    if ($RegistryPrefix -and $RegistryPrefix -notmatch '^Software\\BrowsrUninstallFixture-[0-9a-f]{32}$') {
        throw 'Invalid uninstall fixture registry prefix'
    }
    $hive = 'Registry::HKEY_CURRENT_USER'
    if ($RegistryPrefix) { $hive += "\$RegistryPrefix" }
    $root = Direct (Split-Path -Parent $PSScriptRoot)
    $entry = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\Browsr'
    $registered = Value $entry 'InstallLocation'
    if (!$registered -or (Direct $registered) -ne $root) { throw 'Windows uninstall entry belongs to a different installation' }
    if (!$RegistryPrefix -and $root -ne (Direct (Join-Path $env:LOCALAPPDATA 'Browsr\Application'))) {
        throw 'Unexpected Browsr install folder'
    }
    if (!(Value $entry 'UninstallString').EndsWith(' -File "'+$PSCommandPath+'"', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'This uninstaller was superseded by a newer installation'
    }
    if (!$Quiet) {
        Add-Type -AssemblyName System.Windows.Forms
        if ([Windows.Forms.MessageBox]::Show('Uninstall Browsr? Your profiles, Spaces and personal data will be kept.',
            'Uninstall Browsr', 'OKCancel', 'Question') -ne 'OK') { exit 0 }
    }
    $lockPath = Direct (Join-Path $root '.browsr-install.lock')
    $lock = [IO.File]::Open($lockPath, 'Open', 'ReadWrite', 'ReadWrite')
    try {
        $lock.Lock(0, 1)
        $prefix = $root + [IO.Path]::DirectorySeparatorChar
        foreach ($process in Get-Process -Name chrome,notification_helper,pythonw -ErrorAction SilentlyContinue) {
            $file = $process.Path
            if ($file -and $file.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
                throw 'Close Browsr and the Browsr importer, then run Uninstall again.'
            }
        }
        $releases = @()
        foreach ($dir in Get-ChildItem -LiteralPath $root -Directory) {
            if ($dir.Name -notmatch '^\d+\.\d+\.\d+\.\d+-([0-9a-f]{16})$') { continue }
            $expected = $Matches[1]
            $manifest = Direct (Join-Path $dir.FullName 'browsr-runtime.json')
            if (!(Test-Path -LiteralPath $manifest -PathType Leaf) -or !(Digest $manifest).StartsWith($expected)) {
                continue
            }
            $inventory = Get-Content -LiteralPath $manifest -Raw -Encoding UTF8 | ConvertFrom-Json
            if (!$inventory.'chrome.exe' -or !$inventory.'chrome.dll') { continue }
            $releases += [PSCustomObject]@{Folder=$dir.FullName; Manifest=$manifest; Inventory=$inventory}
        }
        if ($PSScriptRoot -notin $releases.Folder) { throw 'Could not verify the installed runtime manifest' }
        # Runtime manifests enumerate the only files this operation may remove.
        # Check all paths before touching files. Changed and unlisted data stay in place.
        $remove = [Collections.Generic.List[string]]::new()
        $folders = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
        $kept = 0
        foreach ($release in $releases) {
            foreach ($record in $release.Inventory.PSObject.Properties) {
                $rel = $record.Name
                if ($rel -match '(^[\\/]|:|\\|(^|/)\.\.?(/|$))') { throw 'Invalid runtime manifest path' }
                $file = Direct (Join-Path $release.Folder $rel)
                if (!$file.StartsWith($release.Folder+'\', [StringComparison]::OrdinalIgnoreCase)) {
                    throw 'File outside release directory'
                }
                if (Test-Path -LiteralPath $file -PathType Leaf) {
                    if ((Get-Item -LiteralPath $file).Length -eq $record.Value.bytes -and
                            (Digest $file) -eq $record.Value.sha256) { $remove.Add($file) }
                    else { $kept++ }
                }
                for ($dir = [IO.Path]::GetDirectoryName($file); $dir -ne $root; $dir = [IO.Path]::GetDirectoryName($dir)) {
                    [void]$folders.Add($dir)
                }
            }
            $remove.Add($release.Manifest)
        }
        if (!$remove.Contains($PSCommandPath)) { throw 'The registered uninstall script failed verification' }
        # Handle prior release files first; keep the current uninstall script until last.
        foreach ($file in $remove) {
            if ($file -ne $PSCommandPath -and $file -ne (Join-Path $PSScriptRoot 'browsr-runtime.json')) {
                [IO.File]::Delete($file)
            }
        }
        $link = Value $entry 'BrowsrShortcut'
        if ($link -and [IO.Path]::GetExtension($link) -eq '.lnk' -and (Test-Path -LiteralPath $link -PathType Leaf)) {
            $link = Direct $link
            $item = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
            if ($item.Description -eq 'Browsr web browser' -and
                (Split-Path -Leaf $item.TargetPath) -eq 'chrome.exe' -and
                (Split-Path -Parent $item.TargetPath) -in $releases.Folder) { [IO.File]::Delete($link) }
        }
        $client = 'Software\Clients\StartMenuInternet\Browsr'
        $registeredApps = 'Software\RegisteredApplications'
        if ((OwnsHandler $client) -and
            (Value $registeredApps 'Browsr') -eq "$client\Capabilities") {
            Remove-ItemProperty -LiteralPath "$hive\$registeredApps" -Name Browsr
        }
        Remove-OwnedKey $client
        Remove-OwnedKey 'Software\Classes\Browsr.URL'
        Remove-OwnedKey 'Software\Classes\Browsr.HTML'
        $com = 'Software\Classes\CLSID\{47596AF4-21B9-4C91-BF63-FD8D93E40E53}\LocalServer32'
        $helper = Value $com 'ServerExecutable'
        if ($helper -and (Split-Path -Leaf $helper) -eq 'notification_helper.exe' -and
            (Split-Path -Parent $helper) -in $releases.Folder -and (Value $com '') -eq ('"'+$helper+'"')) {
            Remove-Item -LiteralPath "$hive\$com"
        }
        Remove-Item -LiteralPath "$hive\$entry"
        [IO.File]::Delete($PSCommandPath)
        [IO.File]::Delete((Join-Path $PSScriptRoot 'browsr-runtime.json'))
        foreach ($dir in $folders | Sort-Object Length -Descending) {
            if ([IO.Directory]::Exists($dir) -and ![IO.Directory]::EnumerateFileSystemEntries($dir).GetEnumerator().MoveNext()) {
                [IO.Directory]::Delete($dir)
            }
        }
    } finally { $lock.Dispose() }
    if (@(Get-ChildItem -LiteralPath $root -Force).Count -eq 1 -and (Test-Path -LiteralPath $lockPath)) {
        [IO.File]::Delete($lockPath)
        [IO.Directory]::Delete($root)
    }
    $message = 'Browsr has been uninstalled. Your profiles and workspaces were kept.'
    if ($kept) { $message += " $kept modified runtime files were kept." }
    Report $message
    exit 0
} catch {
    Report $_.Exception.Message $true
    exit 1
}
