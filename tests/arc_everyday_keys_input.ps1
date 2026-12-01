# Send a shortcut only to the explicitly identified disposable browser window.
param([int]$BrowserProcessId,[ValidateSet('find','zoom','reset','private','downloads','print','escape')][string]$Action)
$ErrorActionPreference='Stop'
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms
$process=Get-Process -Id $BrowserProcessId
if (![BrowsrFixtureFocus]::Select($process.MainWindowHandle,$BrowserProcessId)) { throw 'Fixture could not take foreground' }
$keys=@{find='^f';zoom='^=';reset='^0';private='^+n';downloads='^j';print='^p';escape='{ESC}'}
[System.Windows.Forms.SendKeys]::SendWait($keys[$Action])
if($Action -eq 'find') { [System.Windows.Forms.SendKeys]::SendWait('needleword') }
Start-Sleep -Milliseconds 600
if($Action -eq 'find') {
 $window=[System.Windows.Automation.AutomationElement]::FromHandle($process.MainWindowHandle)
 $all=$window.FindAll([System.Windows.Automation.TreeScope]::Descendants,[System.Windows.Automation.Condition]::TrueCondition)
 $found=$false
 foreach($element in $all) {
  if ($element.Current.ControlType -eq [System.Windows.Automation.ControlType]::Edit) {
   try { $v=$element.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value; if($v -eq 'needleword'){$found=$true;break} } catch {}
  }
 }
 if(!$found){throw 'Find field did not contain the test query'}
 Write-Output 'PASS Find field accepted the test query'
}
