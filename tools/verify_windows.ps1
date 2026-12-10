# SPDX-License-Identifier: GPL-3.0-only
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Executable,
    [Parameter(Mandatory)][string]$EvidenceDirectory,
    [switch]$Installed,
    [switch]$IncludePublicSite
)
$ErrorActionPreference = 'Stop'
$browser = (Resolve-Path -LiteralPath $Executable).Path
$root = Split-Path $PSScriptRoot
$evidence = (New-Item -ItemType Directory -Path $EvidenceDirectory -ErrorAction Stop).FullName
$checks = [ordered]@{
    'Populated Space without selection through restart' = @('python', '-m', 'tests.arc_import_no_selection', $browser, $evidence)
    'Populated empty Space and scrolling window frame' = @('python', '-m', 'tests.private_desktop', 'python', '-m', 'tests.arc_empty_space_visual', $browser, (Join-Path $evidence 'empty-and-scrolling'))
    'Space context export and recovery' = @('python', '-m', 'tests.private_desktop', 'python', '-m', 'tests.arc_space_export_smoke', $browser, '--scratch', $evidence)
    'Space theme Apply and Cancel' = @('python', '-m', 'tests.private_desktop', 'python', '-m', 'tests.arc_space_theme_smoke', $browser, $evidence)
    'Today, pin and empty sidebar menus' = @('python', '-m', 'tests.private_desktop', 'python', '-m', 'tests.arc_context_menu_smoke', $browser, (Join-Path $evidence 'sidebar-menus'))
    'Existing imported Space themes' = @('python', '-m', 'tests.arc_legacy_theme_smoke', $browser, $evidence)
    'Restore with 63 tabs and load a sleeping Favorite' = @('python', '-m', 'tests.arc_restore_loading', $browser)
    'Windows sign-in capability discovery' = @('python', '-m', 'tests.windows_signin_capability_smoke', $browser, '--scratch', $evidence)
    'Windows locale controls navigation and shutdown' = @('python', '-m', 'tests.windows_form_navigation_smoke', $browser, '--scratch', $evidence)
    'Registered Windows external URL handler' = @('python', '-m', 'tests.windows_default_handler_smoke', $browser, $evidence)
    'Offline migration and recovery' = @('python', '-m', 'unittest', 'discover', '-s', 'tests')
    'Native workspace backup and recovery' = @('python', '-m', 'tests.arc_workspace_roundtrip', $browser, '--scratch', $evidence)
    'Normal launch after browser process loss' = @('python', '-m', 'tests.private_desktop',
        'node', 'tests/arc_crash_restore.mjs', $browser, $evidence, '--repeat-interruption', '--private-desktop')
    'Fresh migration shortcut' = @('python', '-m', 'tests.arc_shortcut_smoke', $browser, '--scratch', $evidence)
    'Windows notification attribution' = @('python', '-m', 'tests.arc_notification_smoke', $browser, '--scratch', $evidence)
    'Everyday keyboard actions' = @('node', 'tests/arc_everyday_keys.cjs', $browser, $evidence)
    'Meadow day night and interaction' = @('node', 'tests/arc_meadow_smoke.mjs', $browser, $evidence)
    'New tab palettes and reduced motion' = @('node', 'tests/arc_home_smoke.mjs', $browser, $evidence)
    'Saved wallpaper on both home pages' = @('node', 'tests/arc_home_smoke.mjs', $browser, $evidence, '--wallpaper')
    'Recent tabs and pin home' = @('python', '-m', 'tests.arc_tab_switcher_smoke', $browser, $evidence)
    'Imported tab audio and restart' = @('python', '-m', 'tests.arc_audio_smoke', $browser, '--scratch', $evidence)
    'Populated native window capture' = @('python', '-m', 'tests.private_desktop', 'python', '-m', 'tests.arc_visual_smoke',
        $browser, (Join-Path $evidence 'visual'), '--private-capture')
    'Physical pointer feedback on normal browser' = @('python', '-m', 'tests.arc_visual_smoke',
        $browser, (Join-Path $evidence 'visual-pointer'), '--pointer-only')
    'Favorite artwork across redirects' = @('python', '-m', 'tests.arc_favorite_art_smoke', $browser, '--scratch', $evidence)
    'Forced contrast and fullscreen' = @('python', '-m', 'tests.arc_high_contrast_frame', $browser, (Join-Path $evidence 'contrast'))
    'Home wordmark contrast in forced colors' = @('python', '-m', 'tests.arc_web_high_contrast', $browser)
    'Restored frame across connected monitors' = @('python', '-m', 'tests.arc_multimonitor_frame', $browser, (Join-Path $evidence 'monitors'))
    'Normal page outline and fullscreen' = @('python', '-m', 'tests.arc_outline_native', $browser, (Join-Path $evidence 'outline'))
    'Space switching and restart' = @('python', '-m', 'tests.private_desktop', 'node', 'tests/arc_browser_smoke.mjs', $browser, $evidence, '--private-keys')
    'Imported Space cookie sharing and isolation' = @('node', 'tests/arc_space_cookie_smoke.mjs', $browser, $evidence)
    'Multi-window migration' = @('node', 'tests/arc_multiwindow_smoke.mjs', $browser, $evidence, '--split-pairs')
    'Split directions focus resize and archive' = @('node', 'tests/arc_split_smoke.cjs', $browser, (Join-Path $evidence 'split'))
    'Split row menus preserve both tabs and history' = @('python', '-m', 'tests.private_desktop', 'node', 'tests/arc_split_smoke.cjs', $browser, (Join-Path $evidence 'split-rows'), '--row-menu', '--private-menu')
    'Split moves between profiles use destination cookies' = @('python', '-m', 'tests.private_desktop', 'node', 'tests/arc_split_smoke.cjs', $browser, (Join-Path $evidence 'split-profile'), '--profile-move', '--private-menu')
    'Close shortcut restores recent tab and keeps last window' = @('python', '-m', 'tests.private_desktop', 'powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        'tests/arc_close_shortcut.ps1', '-Executable', $browser, '-Scratch', $evidence, '-PrivateKeys')
    'Command bar directional splits' = @('node', 'tests/arc_split_smoke.cjs', $browser, (Join-Path $evidence 'palette-split'), '--palette')
    'Drag rename and delete Spaces across windows' = @('python', '-m', 'tests.arc_remove_space_smoke', $browser, $evidence, '--drag-spaces')
    'Library and archive' = @('python', '-m', 'tests.private_desktop', 'node', 'tests/arc_library_smoke.mjs',
        $browser, $evidence, '--live-archive', '--private-keys')
    'Automatic archive and protected pages' = @('python', '-m', 'tests.timed_archive_smoke', $browser, '--scratch', $evidence)
    'Shared pins in separate windows' = @('node', 'tests/arc_shared_pins_smoke.mjs', $browser, $evidence, '--transfer')
    'Drag a pin between windows' = @('node', 'tests/arc_shared_pins_smoke.mjs', $browser, $evidence, '--transfer', '--pointer')
    'Peek promotion and dismissal' = @('python', '-m', 'tests.private_desktop',
        'node', 'tests/arc_peek_smoke.mjs', $browser, $evidence, '--private-desktop')
    'Peek promotion into a live split' = @('python', '-m', 'tests.private_desktop',
        'node', 'tests/arc_peek_smoke.mjs', $browser, $evidence, '--split', '--private-desktop')
    'Shift-click Peek from an ordinary page' = @('python', '-m', 'tests.private_desktop',
        'node', 'tests/arc_shift_peek_smoke.mjs', $browser, $evidence, '--private-desktop', '--compact')
    'Imported folder interactions' = @('python', '-m', 'tests.arc_folders_smoke', $browser, $evidence)
    'Empty Space and home' = @('powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        'tests/arc_empty_space_smoke.ps1', '-Executable', $browser)
    'Application menu and keyboard access' = @('powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        'tests/arc_app_menu_smoke.ps1', '-Executable', $browser, '-EvidenceDirectory', (Join-Path $evidence 'app-menu'))
    'Hidden sidebar and hover' = @('powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        'tests/arc_edge_smoke.ps1', '-Executable', $browser, '-CaptureDirectory', (Join-Path $evidence 'frame'))

}
# Exercise the production split menu on isolated desktops with disposable tabs.
foreach ($scenario in 'grid', 'restart', 'vacancy', 'first-pane', 'pair-close',
                       'drop', 'pinned-drop', 'grouped-drop', 'space-drop', 'mixed-drop') {
    $checks["Split layout $scenario"] = @('python', '-m', 'tests.private_desktop',
        'node', 'tests/arc_split_smoke.cjs', $browser, (Join-Path $evidence "layout-$scenario"),
        "--$scenario", '--private-menu')
}
if (Test-Path -LiteralPath (Join-Path $env:ProgramFiles 'GitHub CLI/gh.exe')) {
    $checks['Offline GitHub Live Folder subscription'] = @('python', '-m', 'tests.private_desktop',
        'python', '-m', 'tests.arc_github_live_folder', $browser, '--scratch', $evidence)
}
if ($Installed) {
    $checks['Registered Windows external URL handler'] += '--installed'
}
if ($IncludePublicSite) {
    $checks['Secure address bar'] = @('powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        'tests/arc_secure_address_smoke.ps1', '-Executable', $browser, '-CaptureDirectory', (Join-Path $evidence 'address'))
}
$failed = @()
Push-Location $root
try {
    foreach ($name in $checks.Keys) {
        $program, $arguments = $checks[$name]
        Write-Host $name
        $log = Join-Path $evidence ($name.Replace(' ', '-') + '.log')
        # Windows PowerShell 5 wraps redirected native stderr as error records.
        # unittest prints progress there even on success. Use the process exit
        # code and still retain both streams in the evidence log.
        Get-Command $program -ErrorAction Stop | Out-Null
        try {
            $ErrorActionPreference = 'Continue'
            & $program @arguments *> $log
            $code = $LASTEXITCODE
        } finally {
            $ErrorActionPreference = 'Stop'
        }
        if ($code -ne 0) {
            $failed += $name
            Write-Warning "$name exited with $code. See $log"
        }
    }
} finally {
    Pop-Location
}
if ($failed.Count) { throw ("Failed checks: " + ($failed -join ', ')) }
Write-Host "All checks passed. Native window captures are in $evidence\visual."
