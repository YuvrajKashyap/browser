# Run in a disposable Windows VM as a newly created standard user named BrowsrCheck.
# This test installs and uninstalls the candidate, retaining its test profile.
param(
    [Parameter(Mandatory)][string]$Setup,
    [Parameter(Mandatory)][ValidatePattern('^[a-fA-F0-9]{64}$')][string]$Sha256
)
$ErrorActionPreference='Stop'
if($env:USERNAME -ne 'BrowsrCheck' -or ([Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())).IsInRole('Administrator')){throw 'Expected standard account'}
"Standard account $env:USERNAME"
$root=Join-Path $env:LOCALAPPDATA Browsr
$link=Join-Path ([Environment]::GetFolderPath('Programs')) Browsr.lnk
$key='HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Browsr'
if((Test-Path $root) -or (Test-Path $link) -or (Test-Path $key)){throw 'Requires a Windows account with no previous Browsr installation.'}
$Setup=(Resolve-Path -LiteralPath $Setup).ProviderPath
if((Get-FileHash -Algorithm SHA256 -LiteralPath $Setup).Hash -ne $Sha256){throw 'Installer hash mismatch'}
$evidence=Join-Path $env:TEMP ('BrowsrClean-'+[guid]::NewGuid())
New-Item -ItemType Directory -Path $evidence|Out-Null
$receipt=Join-Path $evidence install.json
$proc=Start-Process -FilePath $Setup -ArgumentList ('--quiet --evidence "'+$receipt+'"') -WindowStyle Hidden -PassThru -Wait
if($proc.ExitCode -ne 0){throw 'Setup failed'}
$r=Get-Content $receipt -Raw|ConvertFrom-Json
$profile=Join-Path $root 'User Data'
$s=(New-Object -ComObject WScript.Shell).CreateShortcut($link)
if(![IO.Path]::GetFullPath($r.executable).StartsWith("$root\Application\") -or $r.profile -ne $profile -or $r.import_pending -or $s.TargetPath -ne $r.executable -or $s.Arguments -ne ('--user-data-dir="'+$profile+'" --no-default-browser-check --no-first-run')){throw 'Shortcut mismatch'}
if(Get-ChildItem $profile -Force -ErrorAction SilentlyContinue){throw 'Profile was populated before startup'}
if(!(Test-Path $key)){throw 'Missing uninstall entry'}
$space=$null
foreach($pass in 1,2){
  "Launching pass $pass";Start-Process $link
  $until=(Get-Date).AddSeconds(480)
  do {
    Start-Sleep -Milliseconds 500
    $browser=@(Get-Process chrome -ErrorAction SilentlyContinue|Where-Object {$_.Path -eq $r.executable -and $_.MainWindowTitle -eq 'New Tab - Browsr'})
  }while(!$browser.Count -and (Get-Date) -lt $until)
  if($browser.Count -ne 1){throw 'Missing fresh window'}
  Start-Sleep -Seconds 45
  if(!$browser[0].CloseMainWindow() -or !$browser[0].WaitForExit(120000)){throw 'Shutdown failed'}
  $prefs=Get-Content (Join-Path $profile 'Default\Preferences') -Raw -Encoding UTF8|ConvertFrom-Json
  $catalog=$prefs.browsr.spaces.catalog.spaces
  if($catalog.Count -ne 1 -or $catalog[0].name -or !$catalog[0].id -or ($space -and $space -ne $catalog[0].id)){throw 'Unexpected Space catalog'}
  if($prefs.pinned_tabs -or $prefs.browsr.favorites -or $prefs.browsr.pins -or (Test-Path (Join-Path $profile 'Default\Bookmarks'))){throw 'Unexpected user data'}
  $space=$catalog[0].id
}
$script=Join-Path (Split-Path ([IO.Path]::GetFullPath($r.executable))) 'Uninstall Browsr.ps1'
if(!$script.StartsWith("$root\Application\") -or !(Test-Path $script)){throw 'Unexpected uninstall location'}
& powershell.exe -NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File $script -Quiet
if($LASTEXITCODE -ne 0 -or (Test-Path $link) -or (Test-Path $key) -or (Test-Path $r.executable) -or !(Test-Path (Join-Path $profile 'Default\Preferences'))){throw 'Uninstall verification failed'}
"PASS Windows $([Environment]::OSVersion.Version) Browsr $($r.version) fresh install, first launch, restart, uninstall and retained user data"
