param([Parameter(Mandatory)][int]$BrowserProcessId)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$uia=[Windows.Automation.AutomationElement]
$scope=[Windows.Automation.TreeScope]
$owner=[Windows.Automation.PropertyCondition]::new($uia::ProcessIdProperty,$BrowserProcessId)
$restore=[Windows.Automation.AndCondition]::new(
    [Windows.Automation.PropertyCondition]::new($uia::NameProperty,'Restore'),
    [Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty,[Windows.Automation.ControlType]::Button))
$heading=[Windows.Automation.PropertyCondition]::new($uia::NameProperty,'Restore pages?')
$deadline=(Get-Date).AddSeconds(12)
do {
    foreach ($window in $uia::RootElement.FindAll($scope::Children,$owner)) {
        $prompt=$window.FindFirst($scope::Descendants,$heading)
        if (!$prompt -and $window.Current.Name -ne 'Restore pages?') {continue}
        $button=$window.FindFirst($scope::Descendants,$restore)
        if ($button -and $button.Current.IsEnabled -and $button.Current.ProcessId -eq $BrowserProcessId) {
            $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
            Write-Output 'Invoked the native Restore pages? prompt in the disposable browser'
            return
        }
    }
    Start-Sleep -Milliseconds 200
} while ((Get-Date) -lt $deadline)
throw 'The fixture process did not expose a Restore button in its crash recovery prompt.'