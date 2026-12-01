# SPDX-License-Identifier: GPL-3.0-only
param([Parameter(Mandatory)][int]$BrowserProcessId,
      [Parameter(Mandatory)][ValidateSet('Import','Restore')][string]$Phase,
      [Parameter(Mandatory)][string]$Profile, [Parameter(Mandatory)][string]$NewTabUrl)
$ErrorActionPreference = 'Stop'
trap { Write-Error "Folder fixture failed at line $($_.InvocationInfo.ScriptLineNumber): $($_.Exception.Message)" -ErrorAction Continue; exit 1 }
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$uia = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]
$owned = New-Object System.Windows.Automation.PropertyCondition($uia::ProcessIdProperty, $BrowserProcessId)

function Find-Row([string]$Name, [bool]$Tab) {
    foreach ($window in $uia::RootElement.FindAll($scope::Children, $owned)) {
        $type = if ($Tab) { [System.Windows.Automation.ControlType]::TabItem } else { [System.Windows.Automation.ControlType]::Button }
        $condition = New-Object System.Windows.Automation.PropertyCondition($uia::ControlTypeProperty, $type)
        foreach ($row in $window.FindAll($scope::Descendants, $condition)) {
            if ($row.Current.Name -like "$Name*" -and !$row.Current.IsOffscreen -and $row.Current.BoundingRectangle.Height -gt 0) {
                return $row
            }
        }
    }
}

function Check-Row([string]$Name, [bool]$Tab = $false, [bool]$Visible = $true) {
    $end = (Get-Date).AddSeconds(12)
    do {
        $row = Find-Row $Name $Tab
        if ([bool]$row -eq $Visible) { return $row }
        Start-Sleep -Milliseconds 150
    } while ((Get-Date) -lt $end)
    throw "Expected $Name visibility $Visible in fixture PID $BrowserProcessId"
}
function Toggle([string]$Name) {
    $folder = (Check-Row $Name).GetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern)
    if ($folder.Current.ExpandCollapseState -eq [System.Windows.Automation.ExpandCollapseState]::Expanded) {
        $folder.Collapse()
    } else {
        $folder.Expand()
    }
    Start-Sleep -Milliseconds 450
}
function Open-AddMenu {
    (Check-Row 'Add').GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
    Start-Sleep -Milliseconds 250
}
function Menu-Item([string]$Name, [bool]$Expand = $false) {
    $label = New-Object System.Windows.Automation.PropertyCondition($uia::NameProperty, $Name)
    foreach ($window in $uia::RootElement.FindAll($scope::Children, $owned)) {
        foreach ($element in $window.FindAll($scope::Descendants, $label)) {
            if ($element.Current.ControlType -ne [System.Windows.Automation.ControlType]::MenuItem) { continue }
            if ($Expand) {
                $element.GetCurrentPattern([System.Windows.Automation.ExpandCollapsePattern]::Pattern).Expand()
            } else {
                $element.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
            }
            Start-Sleep -Milliseconds 250
            return
        }
    }
    throw "Missing folder menu item $Name"
}
function Name-Folder([string]$Name) {
    $focus = $uia::FocusedElement
    if ($focus.Current.ProcessId -ne $BrowserProcessId -or $focus.Current.ControlType -ne [System.Windows.Automation.ControlType]::Edit) {
        throw 'Folder naming field did not take focus'
    }
    $focus.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue($Name)
    Add-Type -AssemblyName System.Windows.Forms
    if ($uia::FocusedElement.Current.ProcessId -ne $BrowserProcessId) { throw 'Focus left fixture' }
    [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
    Start-Sleep -Milliseconds 350
}
$parent = Check-Row 'ResearchFolder'
$mainWindow = Get-Process -Id $BrowserProcessId
if (![BrowsrFixtureFocus]::Select($mainWindow.MainWindowHandle, $BrowserProcessId)) {
    throw 'Could not focus the synthetic browser before testing its folder controls'
}
if ($Phase -eq 'Restore') {
    [void](Check-Row 'NestedFolder' $false $false)
    [void](Check-Row 'NestedPin' $true $false)
    Toggle 'ResearchFolder'
}
$rows = @(
    (Check-Row 'FirstPin' $true), (Check-Row 'ResearchFolder'), (Check-Row 'NestedFolder'),
    (Check-Row 'NestedPin' $true), (Check-Row 'EmptyFolder'), (Check-Row 'TodayFolder'),
    (Check-Row 'TodayEntry' $true)
)
for ($i = 1; $i -lt $rows.Count; $i++) {
    if ($rows[$i].Current.BoundingRectangle.Top -le $rows[$i-1].Current.BoundingRectangle.Top) {
        throw "Rows overlap or have incorrect order at $($rows[$i].Current.Name)"
    }
}
$rows[3].GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Select()
Start-Sleep -Milliseconds 400
if (!(Check-Row 'NestedPin' $true).GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern).Current.IsSelected) {
    throw 'The nested row did not activate its native tab.'
}
Toggle 'TodayFolder'
[void](Check-Row 'TodayEntry' $true $false)
Toggle 'TodayFolder'
[void](Check-Row 'TodayEntry' $true)
Toggle 'ResearchFolder'
[void](Check-Row 'NestedFolder' $false $false)
[void](Check-Row 'NestedPin' $true $false)
[void](Check-Row 'EmptyFolder')
if ($Phase -eq 'Import') {
    Open-AddMenu
    Menu-Item 'New Folder'
    Name-Folder 'CreatedFolder'
    [void](Check-Row 'CreatedFolder')
    Open-AddMenu
    Menu-Item 'Rename Folder' $true
    Menu-Item 'CreatedFolder'
    Name-Folder 'RenamedFolder'
    [void](Check-Row 'RenamedFolder')
    Open-AddMenu
    Menu-Item 'Move Current Tab to Folder' $true
    Menu-Item 'RenamedFolder'
    Toggle 'RenamedFolder'
    [void](Check-Row 'NestedPin' $true $false)
    Toggle 'RenamedFolder'
    [void](Check-Row 'NestedPin' $true)
    Open-AddMenu
    Menu-Item 'Remove Current Tab from Folder'
    Toggle 'RenamedFolder'
    [void](Check-Row 'NestedPin' $true)
    Open-AddMenu
    Menu-Item 'Move Current Tab to Folder' $true
    Menu-Item 'ResearchFolder / NestedFolder'
    [void](Check-Row 'NestedPin' $true $false)
    $port = (Get-Content (Join-Path $Profile 'DevToolsActivePort'))[0]
    $newTab = Invoke-RestMethod -Method Put -Uri ("http://127.0.0.1:$port/json/new?" + [Uri]::EscapeDataString($NewTabUrl))
    if (!$newTab.id) { throw 'Could not open a synthetic native tab' }
    [void](Check-Row 'NativeToday' $true)
    Open-AddMenu
    Menu-Item 'Move Current Tab to Folder' $true
    Menu-Item 'TodayFolder'
    Toggle 'TodayFolder'
    [void](Check-Row 'NativeToday' $true $false)
    Toggle 'TodayFolder'
    [void](Check-Row 'NativeToday' $true)
} else {
    [void](Check-Row 'RenamedFolder')
    [void](Check-Row 'NativeToday' $true)
    Toggle 'TodayFolder'
    [void](Check-Row 'NativeToday' $true $false)
}
foreach ($window in $uia::RootElement.FindAll($scope::Children, $owned)) {
    $window.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close()
}
