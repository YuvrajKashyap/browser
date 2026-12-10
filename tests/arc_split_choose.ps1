param([int]$BrowserProcessId,[string]$Direction,[string]$EvidenceDirectory,[switch]$ViaPalette,[switch]$PrivateMenu)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms
$root=[System.Windows.Automation.AutomationElement]::RootElement
$scope=[System.Windows.Automation.TreeScope]::Descendants
$prop=[System.Windows.Automation.AutomationElement]::ProcessIdProperty
$condition=[System.Windows.Automation.PropertyCondition]::new($prop,$BrowserProcessId)
if ($PrivateMenu) {
    if ($ViaPalette) { throw 'Private menu mode exercises only the native menu' }
    . (Join-Path $PSScriptRoot 'private_window_input.ps1')
    [void][BrowsrSmokeWindow]::SetThreadDpiAwarenessContext([IntPtr](-4))
    function Find-OwnedControl([string]$label) {
        $named=[Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::NameProperty,$label)
        foreach ($hwnd in [BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId)) {
            $surface=[Windows.Automation.AutomationElement]::FromHandle($hwnd)
            # The toolbar tooltip has the same name as its button.
            $control=$surface.FindAll($scope,$named) | Where-Object {
                $_.Current.ControlType -ne [Windows.Automation.ControlType]::ToolTip
            } | Select-Object -First 1
            if ($control) { return @{item=$control;hwnd=$hwnd} }
        }
    }
    function Await-OwnedControl([string]$label) {
        $limit=(Get-Date).AddSeconds(8)
        do {
            $item=Find-OwnedControl $label
            if ($item) { return $item }
            Start-Sleep -Milliseconds 100
        } while ((Get-Date) -lt $limit)
        throw "Missing fixture control $label"
    }
    function Click-OwnedControl($result) {
        $rect=$result.item.Current.BoundingRectangle
        [BrowsrSmokeWindow]::Click($result.hwnd,$BrowserProcessId,
            [int]($rect.Left+$rect.Width/2),[int]($rect.Top+$rect.Height/2))
    }
    if ($Direction -in 'CloseKey','SpacePin' -or $Direction -like 'Fill:*') {
        $window = [BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId) | Where-Object {
            [Windows.Automation.AutomationElement]::FromHandle($_).Current.Name -like '* - Browsr'
        } | Select-Object -First 1
        function Key([int]$key,[bool]$control) {
            foreach ($down in @($true,$false)) {
                [BrowsrSmokeWindow]::Dispatch($window,$BrowserProcessId,$key,$down,$false,$control,$false)
            }
        }
        if ($Direction -eq 'SpacePin') { Key 0x44 $true; return }
        if ($Direction -eq 'CloseKey') { Key 0x57 $true; return }
        Key 0x4C $true
        Start-Sleep -Milliseconds 500
        $surface=[Windows.Automation.AutomationElement]::FromHandle($window)
        $bar = Await-OwnedControl 'Command bar'
        $condition=[Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::Edit)
        $edit=$bar.item.FindFirst($scope,$condition)
        if (!$edit -or $edit.Current.ControlType -ne [Windows.Automation.ControlType]::Edit) { throw 'Address input not focused' }
        $value=$edit.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern)
        if ($value.Current.Value) { throw 'Empty pane exposed an internal address' }
        $value.SetValue($Direction.Substring(5))
        Start-Sleep -Milliseconds 400
        Key 0x0D $false
        return
    }
    $topPane = $Direction -in 'CloseTop','DropTop'
    if ($topPane -or $Direction -in 'Drop','DropFirst' -or $Direction -eq 'ClosePane' -or $Direction -eq 'CloseFirst') {
        $named=[Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::NameProperty,'Close this view')
        $buttons = foreach ($hwnd in [BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId)) {
            $surface=[Windows.Automation.AutomationElement]::FromHandle($hwnd)
            $surface.FindAll($scope,$named) | Where-Object {
                !$_.Current.IsOffscreen -and $_.Current.ControlType -eq [Windows.Automation.ControlType]::Button
            } | ForEach-Object { @{item=$_;hwnd=$hwnd} }
        }
        if ($topPane) {
            # Stacked panes share a right edge. Exclude inactive toolbar controls.
            $right = ($buttons | ForEach-Object { $_.item.Current.BoundingRectangle.Right } | Measure-Object -Maximum).Maximum
            $buttons = $buttons | Where-Object { $_.item.Current.BoundingRectangle.Right -ge $right - 3 }
        }
        $button = $buttons | Sort-Object { $_.item.Current.BoundingRectangle.Right + $_.item.Current.BoundingRectangle.Bottom } -Descending:($Direction -notin 'CloseFirst','DropFirst','CloseTop','DropTop') | Select-Object -First 1
        if (!$button) { throw 'Missing split close button' }
        Write-Output "$Direction at $($button.item.Current.BoundingRectangle)"
        if ($Direction -in 'Drop','DropFirst','DropTop') {
            $surface=[Windows.Automation.AutomationElement]::FromHandle($button.hwnd)
            $tabType=[Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::TabItem)
            $tabs=$surface.FindAll($scope,$tabType)
            $source=$tabs | Where-Object { $_.Current.Name -like '*DragSource*' } | Select-Object -First 1
            if (!$source) { throw "Missing source tab $($tabs | ForEach-Object { $_.Current.Name })" }
            $r=$source.Current.BoundingRectangle
            Write-Output "Source $r $($source.Current.Name)"
            $dest=$button.item.Current.BoundingRectangle
            [BrowsrSmokeWindow]::Drag($button.hwnd,$BrowserProcessId,[int]($r.Left+$r.Width/2),[int]($r.Top+$r.Height/2),[int]($dest.Left-160),[int]($dest.Top-160))
            return
        }
        Click-OwnedControl $button
        return
    }
    if ($Direction -in 'Grow','Limit') {
        $button = Find-OwnedControl 'Arrange split view'
        foreach ($side in 'right','left','top','bottom') {
            if (!$button) { $button = Find-OwnedControl "Arrange split view - $side view active" }
        }
        if (!$button) { throw 'Missing split controls' }
        for ($attempt=0; $attempt -lt 3; $attempt++) {
            $invoke=$null
            if ($button.item.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern,[ref]$invoke)) {
                $invoke.Invoke()
            } else {
                Click-OwnedControl $button
            }
            Start-Sleep -Milliseconds 700
            $choice = Find-OwnedControl 'Add pane'
            if ($Direction -eq 'Limit') {
                if ($choice) { throw 'Fifth pane offered' }
                if (Find-OwnedControl 'Separate views') {
                    foreach ($down in @($true,$false)) {
                        [BrowsrSmokeWindow]::Dispatch($button.hwnd,$BrowserProcessId,0x1B,$down,$false,$false,$false)
                    }
                    return
                }
                continue
            }
            if ($choice) { break }
        }
        if ($Direction -eq 'Limit') { throw 'Split menu did not open' }
        if (!$choice) { throw 'Missing Add pane after opening split controls' }
    } else {
        Click-OwnedControl (Await-OwnedControl 'Open tab in split view')
        foreach ($side in 'Right','Left','Top','Bottom') {
            $item=Await-OwnedControl "Add $side Split"
            if ($side -eq $Direction) { $choice=$item }
        }
    }
    $invoke=$null
    if ($choice.item.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern,[ref]$invoke)) {
        $invoke.Invoke()
    } else {
        Click-OwnedControl $choice
    }
    Write-Output "Selected $Direction from the private fixture menu"
    return
}
$handle=(Get-Process -Id $BrowserProcessId).MainWindowHandle
if ($handle -eq [IntPtr]::Zero) { throw 'Fixture window not found' }
$window=[System.Windows.Automation.AutomationElement]::FromHandle($handle)
if ($ViaPalette) {
    . (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
    if (![BrowsrFixtureFocus]::Select($handle,$BrowserProcessId)) { throw 'Fixture lost focus' }
    [Windows.Forms.SendKeys]::SendWait('^t')
    $deadline = (Get-Date).AddSeconds(8)
    do {
        $edit = [Windows.Automation.AutomationElement]::FocusedElement
        if ($edit -and $edit.Current.ProcessId -eq $BrowserProcessId -and
            $edit.Current.ControlType -eq [Windows.Automation.ControlType]::Edit) { break }
        if ((Get-Date) -gt $deadline) { throw 'Split command field did not receive focus' }
        Start-Sleep -Milliseconds 100
    } while ($true)
    [Windows.Forms.SendKeys]::SendWait("Add $Direction Split")
    [Windows.Forms.SendKeys]::SendWait('{ENTER}')
    return
}
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
if (![BrowsrFixtureFocus]::Select($handle,$BrowserProcessId)) { throw 'Split fixture lost focus' }
function items { return $window.FindAll($scope,[System.Windows.Automation.Condition]::TrueCondition) }
$expand = $Direction -in @('Grow','Limit')
$pattern = if ($expand) { '^Arrange split view' } else { '^Open tab in split view$' }
$button=$null
for($i=0;$i -lt 30 -and !$button;$i++){ $button=items | Where-Object {$_.Current.Name -match $pattern} | Select-Object -First 1; if(!$button){Start-Sleep -Milliseconds 500} }
if (!$button) { items | ForEach-Object { Write-Output ($_.Current.Name + ' | ' + $_.Current.ControlType.ProgrammaticName) }; throw 'Split button not found' }
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class SplitMouse {
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")] public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr extra);
}
"@
[SplitMouse]::SetThreadDpiAwarenessContext([IntPtr](-4)) | Out-Null
function Click-FixtureControl($control) {
  $rect = $control.Current.BoundingRectangle
  $x = [int]($rect.Left + $rect.Width / 2)
  $y = [int]($rect.Top + $rect.Height / 2)
  [SplitMouse]::SetCursorPos($x,$y) | Out-Null
  Start-Sleep -Milliseconds 150
  $hit = [Windows.Automation.AutomationElement]::FromPoint([System.Windows.Point]::new($x,$y))
  if ($hit.Current.ProcessId -ne $BrowserProcessId) { throw 'Split fixture obscured' }
  [SplitMouse]::mouse_event(2,0,0,0,[UIntPtr]::Zero)
  [SplitMouse]::mouse_event(4,0,0,0,[UIntPtr]::Zero)
}
Click-FixtureControl $button
Start-Sleep -Milliseconds 700
Add-Type -AssemblyName System.Drawing
$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bitmap=New-Object System.Drawing.Bitmap $b.Width,$b.Height
$graphics=[System.Drawing.Graphics]::FromImage($bitmap)
$graphics.CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size)
$bitmap.Save((Join-Path $EvidenceDirectory ('menu-' + $Direction + '.png')))
$graphics.Dispose();$bitmap.Dispose()
$owned=$root.FindAll([System.Windows.Automation.TreeScope]::Children,$condition)
$wanted = "Add $Direction Split"
$labels = @('Add Right Split','Add Left Split','Add Top Split','Add Bottom Split')
if ($expand) { $wanted = 'Add pane'; $labels = @($wanted) }
foreach($label in $labels) {
  $named=[System.Windows.Automation.PropertyCondition]::new([System.Windows.Automation.AutomationElement]::NameProperty,$label)
  $element=$null
  foreach($surface in $owned) {
    $element=$surface.FindFirst($scope,$named)
    if ($element) { break }
  }
  if ($Direction -eq 'Limit') {
    if ($element) { throw 'Fifth pane offered' }
    if (-not ($owned | ForEach-Object { $_.FindAll($scope,[System.Windows.Automation.Condition]::TrueCondition) } |
        Where-Object { $_.Current.Name -eq 'Separate views' })) { throw 'Split menu did not open' }
    [Windows.Forms.SendKeys]::SendWait('{ESC}')
    return
  }
  if (-not $element) { throw "Missing menu item: $label" }
  if ($label -eq $wanted) { $choice = $element }
}
if (-not $choice) { throw "Direction argument was: $Direction" }
Click-FixtureControl $choice
Write-Output "selected $Direction"
