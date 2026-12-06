param([Parameter(Mandatory)][int]$BrowserProcessId)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$uia = [System.Windows.Automation.AutomationElement]
$owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty, $BrowserProcessId)
function Find-Name([string]$name) {
  $label = New-Object System.Windows.Automation.PropertyCondition($uia::NameProperty, $name)
  foreach ($window in $uia::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $owned)) {
    $element = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $label)
    if ($element) { return $element }
  }
  return $null
}
function Wait-Name([string]$name) {
  $deadline = (Get-Date).AddSeconds(20)
  do {
    $element = Find-Name $name
    if ($element) { return $element }
    Start-Sleep -Milliseconds 150
  } while ((Get-Date) -lt $deadline)
  throw "Control not found: $name"
}
$site = Wait-Name 'Site controls'
$site.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
$share = Wait-Name 'Share URL'
if ($share.Current.IsEnabled) { throw 'Peek Share URL incorrectly remained enabled' }
$pip = Wait-Name 'Automatic Picture-In-Picture'
if (!$pip.Current.IsEnabled) { throw 'Peek site permission switch unexpectedly disabled' }
$toggle = $pip.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern)
$prior = $toggle.Current.ToggleState
$toggle.Toggle()
$deadline = (Get-Date).AddSeconds(10)
do {
  if ($toggle.Current.ToggleState -ne $prior) { break }
  Start-Sleep -Milliseconds 100
} while ((Get-Date) -lt $deadline)
if ($toggle.Current.ToggleState -eq $prior) { throw 'Peek permission did not change' }
$toggle.Toggle()
$deadline = (Get-Date).AddSeconds(10)
do {
  if ($toggle.Current.ToggleState -eq $prior) { break }
  Start-Sleep -Milliseconds 100
} while ((Get-Date) -lt $deadline)
if ($toggle.Current.ToggleState -ne $prior) { throw 'Peek permission did not reset' }
$secure = Wait-Name 'Secure'
$secure.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
$deadline = (Get-Date).AddSeconds(15)
do {
  $target = Find-Name 'example.com'
  if ($target) {
    Write-Output 'PASS Peek site controls disable sharing, toggle the site permission and show destination security details'
    exit 0
  }
  Start-Sleep -Milliseconds 150
} while ((Get-Date) -lt $deadline)
throw 'Page Info did not expose the Peek destination hostname'
