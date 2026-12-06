param([long]$WindowHandle, [int]$BrowserProcess)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$uia = [System.Windows.Automation.AutomationElement]
$window = $uia::FromHandle([IntPtr]$WindowHandle)
if ($window.Current.ProcessId -ne $BrowserProcess) { throw 'Unexpected accessibility window owner' }
$all = $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                       [System.Windows.Automation.Condition]::TrueCondition)
$rows = foreach ($element in $all) {
    $position = $element.GetCurrentPropertyValue($uia::PositionInSetProperty)
    $total = $element.GetCurrentPropertyValue($uia::SizeOfSetProperty)
    if ($total -gt 1 -and $position -gt 0) {
        [pscustomobject]@{title=$element.Current.Name; position=$position; total=$total}
    }
}
ConvertTo-Json -InputObject @($rows) -Compress
