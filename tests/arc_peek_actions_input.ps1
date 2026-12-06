param(
  [Parameter(Mandatory)][int]$BrowserProcessId,
  [Parameter(Mandatory)][ValidateSet('Share','QRCode','Click','Popup','Dismiss','PeekAbsent','Save')][string]$Action,
  [Parameter(Mandatory)][string]$ExpectedUrl
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms
$uia = [System.Windows.Automation.AutomationElement]
$owner = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty, $BrowserProcessId)
function Find-Control([string]$name) {
  $label = New-Object System.Windows.Automation.PropertyCondition($uia::NameProperty, $name)
  foreach ($window in $uia::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $owner)) {
    $result = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $label)
    if ($result) { return $result }
  }
  return $null
}
function Wait-Control([string]$name) {
  $deadline = (Get-Date).AddSeconds(35)
  do {
    $result = Find-Control $name
    if ($result) { return $result }
    Start-Sleep -Milliseconds 150
  } while ((Get-Date) -lt $deadline)
  throw "Control not found: $name"
}
function Invoke-Control($element) {
  if (!$element.Current.IsEnabled) { throw "Control disabled: $($element.Current.Name)" }
  $element.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
}
if ($Action -eq 'PeekAbsent') {
  if (Find-Control 'Close Peek') { throw 'Peek control remained after promotion' }
  exit 0
}
if ($Action -eq 'Dismiss') {
  # Close an extension popup first, then close Peek through its own button.
  [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
  Invoke-Control (Wait-Control 'Close Peek')
  exit 0
}
Invoke-Control (Wait-Control 'Site controls')
if ($Action -eq 'Click') {
  Invoke-Control (Wait-Control 'Peek Click Probe')
} elseif ($Action -eq 'Popup') {
  Invoke-Control (Wait-Control 'Peek Popup Probe')
  $null = Wait-Control 'Peek Popup Probe Result'
} elseif ($Action -eq 'Save') {
  Invoke-Control (Wait-Control 'Share URL')
  Invoke-Control (Wait-Control ('Save page as' + [char]0x2026))
  $dialog = Wait-Control 'Save As'
  $hasDestination = $false
  $deadline = (Get-Date).AddSeconds(20)
  do {
    $text = $dialog.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($element in $text) {
      if ($element.Current.Name -match '^Example Domain(\.html)?$') { $hasDestination = $true; break }
    }
    if (!$hasDestination) { Start-Sleep -Milliseconds 200 }
  } while (!$hasDestination -and (Get-Date) -lt $deadline)
  if (!$hasDestination) { throw 'Save dialog did not propose Peek destination title' }
  [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
  Write-Output 'PASS Peek Save dialog targets destination title'
} elseif ($Action -eq 'QRCode') {
  Invoke-Control (Wait-Control 'Share URL')
  Invoke-Control (Wait-Control 'Create QR Code')
  $deadline = (Get-Date).AddSeconds(20)
  $found = $false
  do {
    foreach ($window in $uia::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $owner)) {
      foreach ($element in $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
          [System.Windows.Automation.Condition]::TrueCondition)) {
        $pattern = $null
        if ($element.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern) -and
            $pattern.Current.Value -eq $ExpectedUrl) { $found = $true; break }
      }
      if ($found) { break }
    }
    if (!$found) { Start-Sleep -Milliseconds 150 }
  } while (!$found -and (Get-Date) -lt $deadline)
  if (!$found) { throw 'QR code did not show the Peek destination URL' }
  [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
  Write-Output 'PASS Peek QR code targets the destination URL'
} else {
  $priorClipboard = [System.Windows.Forms.Clipboard]::GetDataObject()
  try {
    Invoke-Control (Wait-Control 'Share URL')
    Invoke-Control (Wait-Control 'Copy link')
    $deadline = (Get-Date).AddSeconds(10)
    do {
      $value = [System.Windows.Forms.Clipboard]::GetText()
      if ($value -eq $ExpectedUrl) { break }
      Start-Sleep -Milliseconds 150
    } while ((Get-Date) -lt $deadline)
    if ($value -ne $ExpectedUrl) { throw 'Share copied a URL other than the Peek destination' }
    Write-Output 'PASS Peek share copied the destination URL'
  } finally {
    if ($priorClipboard) { [System.Windows.Forms.Clipboard]::SetDataObject($priorClipboard, $true) }
  }
}
