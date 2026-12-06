param([Parameter(Mandatory)][long]$WindowHandle, [switch]$FocusNewTab, [switch]$OpenAddress)
$ErrorActionPreference = 'Stop'
# Preserve Unicode UI labels when emitting JSON through a redirected pipe.
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$window = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$WindowHandle)
if ($OpenAddress) {
    . (Join-Path $PSScriptRoot 'private_window_input.ps1')
    foreach ($down in @($true,$false)) {
        [BrowsrSmokeWindow]::Dispatch([IntPtr]$WindowHandle,$window.Current.ProcessId,76,$down,$false,$true,$false)
    }
    Start-Sleep -Milliseconds 350
}
$scope = [System.Windows.Automation.TreeScope]::Descendants
$nodes = $window.FindAll($scope, [System.Windows.Automation.Condition]::TrueCondition)
$controls = foreach ($element in $nodes) {
    $info = $element.Current
    $box = $info.BoundingRectangle
    if ($info.IsOffscreen -or $box.Width -le 0 -or $box.Height -le 0) { continue }
    if ($info.Name -eq 'Command bar' -or
        $info.ControlType -eq [System.Windows.Automation.ControlType]::Button -or
        $info.ControlType -eq [System.Windows.Automation.ControlType]::Edit -or
        $info.ControlType -eq [System.Windows.Automation.ControlType]::Document) {
        if ($FocusNewTab -and $info.Name -eq 'New Tab' -and $box.Left -lt 230) {
            $element.SetFocus()
        }
        $value=$null
        $pattern=$null
        if ($info.ControlType -eq [System.Windows.Automation.ControlType]::Edit -and
            $element.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$pattern)) {
            $value=$pattern.Current.Value
        }
        [pscustomobject]@{name=$info.Name;kind=$info.ControlType.ProgrammaticName;value=$value
            viewClass=$info.ClassName; framework=$info.FrameworkId; automationId=$info.AutomationId
            help=$info.HelpText;enabled=$info.IsEnabled;left=$box.Left;top=$box.Top
            width=$box.Width;height=$box.Height}
    }
}
ConvertTo-Json -InputObject @($controls) -Depth 2 -Compress
