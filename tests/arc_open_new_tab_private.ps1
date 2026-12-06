param([Parameter(Mandatory)][int]$BrowserProcessId)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,WindowsBase
$uia = [Windows.Automation.AutomationElement]
$scope = [Windows.Automation.TreeScope]
$owner = [Windows.Automation.PropertyCondition]::new($uia::ProcessIdProperty, $BrowserProcessId)
$condition = [Windows.Automation.AndCondition]::new(
    [Windows.Automation.PropertyCondition]::new($uia::NameProperty, 'New Tab'),
    [Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty, [Windows.Automation.ControlType]::Button))
$deadline = (Get-Date).AddSeconds(20)
do {
    foreach ($window in $uia::RootElement.FindAll($scope::Children, $owner)) {
        $button = $window.FindFirst($scope::Descendants, $condition)
        if ($button -and !$button.Current.IsOffscreen -and $button.Current.IsEnabled) {
            $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
            exit 0
        }
    }
    Start-Sleep -Milliseconds 100
} while ((Get-Date) -lt $deadline)
throw 'New Tab button was not available in the isolated fixture'
