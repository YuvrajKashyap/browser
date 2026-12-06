param([Parameter(Mandatory)][int]$BrowserProcessId,
      [Parameter(Mandatory)][string]$ExpectedHost,
      [switch]$ExpectClosed)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$uia = [System.Windows.Automation.AutomationElement]
$owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty, $BrowserProcessId)
$addressName = New-Object System.Windows.Automation.PropertyCondition($uia::NameProperty, 'Address and search bar')
$deadline = (Get-Date).AddSeconds(15)
do {
  $window = $uia::RootElement.FindFirst([System.Windows.Automation.TreeScope]::Children, $owned)
  if ($window) {
    $address = $window.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $addressName)
    $value = $null
    if ($address) {
      $pattern = $null
      if ($address.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) {
        $value = $pattern.Current.Value
      }
    }
    if ($value -and $value.Contains($ExpectedHost)) {
      Write-Output "PASS Peek address identity for $ExpectedHost"
      exit 0
    }
  }
  Start-Sleep -Milliseconds 150
} while ((Get-Date) -lt $deadline)
throw "Peek identity mismatch, expected host $ExpectedHost; address was '$value'"
