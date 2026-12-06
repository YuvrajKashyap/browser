param([Parameter(Mandatory)][long]$WindowHandle)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$window=[System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$WindowHandle)
$scope=[System.Windows.Automation.TreeScope]::Descendants
$bar=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty,'Command bar')
$button=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::ControlTypeProperty,[System.Windows.Automation.ControlType]::Button)
[Console]::WriteLine('READY')
while ($null -ne ($instruction = [Console]::ReadLine())) {
    $palette=$window.FindFirst($scope,$bar)
    $names = @()
    if ($null -ne $palette) {
        $names = @($palette.FindAll($scope,$button) | ForEach-Object { $_.Current.Name })
    }
    [Console]::WriteLine((ConvertTo-Json -InputObject $names -Compress))
}
