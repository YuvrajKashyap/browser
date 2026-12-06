param(
  [Parameter(Mandatory)][int]$BrowserProcessId,
  [Parameter(Mandatory)][long]$WindowHandle,
  [Parameter(Mandatory)][ValidateSet('NewTabHover','PinClose','HeadingHover','HeadingVerify','PreviewTiming')][string]$Check,
  [Parameter(Mandatory)][string]$EvidenceDirectory,
  [string]$PinPattern = 'Pin favicon',
  [switch]$PhysicalInput,
  [switch]$HoldEditor
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'arc_context_menu_private_input.ps1')
if ($PhysicalInput) { . (Join-Path $PSScriptRoot 'arc_context_menu_physical_input.ps1') }
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Drawing,System.Windows.Forms
Add-Type @"
using System; using System.Drawing; using System.Drawing.Imaging; using System.Runtime.InteropServices;
public static class BrowsrSidebarControlCapture {
 public delegate bool EnumProc(IntPtr w,IntPtr param);
 [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc cb,IntPtr param);
 [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr w);
 [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr w,out uint pid);
 public static string[] Windows(int pid) {
   var rows=new System.Collections.Generic.List<string>();
   EnumWindows((w,p)=>{uint owner; GetWindowThreadProcessId(w,out owner); Rect r;
     if(owner==pid && IsWindowVisible(w) && GetWindowRect(w,out r)) rows.Add(w.ToInt64()+":"+r.l+","+r.t+","+r.r+","+r.b);
     return true;},IntPtr.Zero); return rows.ToArray();
 }
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr value);
 [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr w,out Rect r);
 [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr w,IntPtr dc,uint flags);
 [StructLayout(LayoutKind.Sequential)] struct Rect { public int l,t,r,b; }
 public static void Save(IntPtr w,string path) { Rect r; if(!GetWindowRect(w,out r)) throw new InvalidOperationException("window bounds");
   using(var b=new Bitmap(r.r-r.l,r.b-r.t)) using(var g=Graphics.FromImage(b)) { var dc=g.GetHdc(); bool ok;
   try {ok=PrintWindow(w,dc,2);} finally {g.ReleaseHdc(dc);} if(!ok) throw new InvalidOperationException("PrintWindow"); b.Save(path,ImageFormat.Png); } }
}
"@ -ReferencedAssemblies System.Drawing
[void][BrowsrSidebarControlCapture]::SetThreadDpiAwarenessContext([IntPtr](-4))
New-Item -ItemType Directory -Force -Path $EvidenceDirectory | Out-Null
$uia = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]
$ct = [System.Windows.Automation.ControlType]
$handle = [IntPtr]$WindowHandle
if (!$handle) { throw 'Fixture window not found' }
$window = $uia::FromHandle($handle)
function Find-Control([string]$Name, $Type) {
  foreach ($el in $window.FindAll($scope::Descendants,[Windows.Automation.Condition]::TrueCondition)) {
    if (!$el.Current.IsOffscreen -and $el.Current.ControlType -eq $Type -and $el.Current.Name -match $Name) { return $el }
  }
}
function Await([scriptblock]$Check,[string]$Label) {
  $deadline=(Get-Date).AddSeconds(15)
  do { $result=& $Check; if ($result) { return $result }; Start-Sleep -Milliseconds 100 } while ((Get-Date) -lt $deadline)
  $debug=@($window.FindAll($scope::Descendants,[Windows.Automation.Condition]::TrueCondition) | ForEach-Object {
    [ordered]@{ name=$_.Current.Name; type=$_.Current.ControlType.ProgrammaticName; offscreen=$_.Current.IsOffscreen; bounds=$_.Current.BoundingRectangle.ToString() }
  })
  $debug | ConvertTo-Json -Depth 4 | Set-Content -Encoding utf8 (Join-Path $EvidenceDirectory 'controls-debug.json')
  try { [BrowsrSidebarControlCapture]::Save($handle,(Join-Path $EvidenceDirectory 'controls-debug.png')) } catch { Write-Warning $_ }
  throw "Timed out waiting for $Label"
}
function Hover($El) {
  $box=$El.Current.BoundingRectangle; $x=[int]($box.Left+$box.Width/2); $y=[int]($box.Top+$box.Height/2)
  Write-Output "Hover target: $($El.Current.Name) at $x,$y, bounds $box"
  if ($PhysicalInput) {
    # A restarted window can appear under an unchanged cursor. Move within the
    # same safe target first so Windows dispatches a fresh pointer event.
    [BrowsrContextMenuPhysicalInput]::Hover($BrowserProcessId,($x - 3),$y)
    [BrowsrContextMenuPhysicalInput]::Hover($BrowserProcessId,$x,$y)
  } else { [BrowsrContextMenuPrivateInput]::HoverAt($BrowserProcessId,$x,$y) }
}
if ($Check -eq 'NewTabHover') {
  $button=Await { Find-Control '^New Tab$' $ct::Button } 'New Tab row'
  Hover $button
  Start-Sleep -Seconds 2
  [BrowsrSidebarControlCapture]::Save($handle,(Join-Path $EvidenceDirectory 'new-tab-hover.png'))
  $owned=[Windows.Automation.PropertyCondition]::new($uia::ProcessIdProperty,$BrowserProcessId)
  $tooltips=@(foreach ($surface in $uia::RootElement.FindAll($scope::Children,$owned)) {
    @($surface) + @($surface.FindAll($scope::Descendants,[Windows.Automation.Condition]::TrueCondition)) | Where-Object {
      !$_.Current.IsOffscreen -and $_.Current.ControlType -eq $ct::ToolTip -and $_.Current.Name -match 'New Tab'
    }
  })
  if ($tooltips.Count) { throw 'New Tab tooltip is visible on hover' }
  Write-Output 'PASS no accessible New Tab tooltip; inspect screenshot for spacing, hover and shortcut peek'
} elseif ($Check -eq 'PreviewTiming') {
  if (!$PhysicalInput) { throw 'Preview timing requires guarded physical input' }
  $neutral=Await { Find-Control '^New Tab$' $ct::Button } 'neutral New Tab row'
  Hover $neutral
  Start-Sleep -Seconds 2
  $row=Await { Find-Control '^Today lifecycle' $ct::TabItem } 'inactive Today row'
  $box=$row.Current.BoundingRectangle; $x=[int]($box.Left+$box.Width/2); $y=[int]($box.Top+$box.Height/2)
  $clock=[Diagnostics.Stopwatch]::StartNew()
  $owned=[Windows.Automation.PropertyCondition]::new($uia::ProcessIdProperty,$BrowserProcessId)
  function Snapshot([string]$Label) {
    $rows=@(foreach($surface in $uia::RootElement.FindAll($scope::Children,$owned)) {
      @($surface) + @($surface.FindAll($scope::Descendants,[Windows.Automation.Condition]::TrueCondition)) | ForEach-Object {
        [ordered]@{name=$_.Current.Name; type=$_.Current.ControlType.ProgrammaticName; offscreen=$_.Current.IsOffscreen; bounds=$_.Current.BoundingRectangle.ToString()}
      }
    })
    $native=[BrowsrSidebarControlCapture]::Windows($BrowserProcessId)
    [ordered]@{elapsedMs=$clock.ElapsedMilliseconds; controls=$rows; nativeWindows=$native} | ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8 (Join-Path $EvidenceDirectory ($Label+'.json'))
    foreach ($entry in $native) {
      $parts=$entry.Split(':'); $popup=[IntPtr][long]$parts[0]
      if ($popup -ne $handle) { try { [BrowsrSidebarControlCapture]::Save($popup,(Join-Path $EvidenceDirectory ($Label+'-'+$parts[0]+'.png')) ) } catch {} }
    }
  }
  Snapshot 'preview-before'
  $clock.Restart()
  [BrowsrContextMenuPhysicalInput]::Hover($BrowserProcessId,($x-3),$y)
  [BrowsrContextMenuPhysicalInput]::Hover($BrowserProcessId,$x,$y)
  while($clock.ElapsedMilliseconds -lt 2500){ Start-Sleep -Milliseconds 40 }
  Snapshot 'preview-2s'
  while($clock.ElapsedMilliseconds -lt 5000){ Start-Sleep -Milliseconds 40 }
  Snapshot 'preview-5s'
  Write-Output 'Captured preview accessibility tree at 2.5s and 5s; compare before claiming timing'
} elseif ($Check -eq 'HeadingVerify') {
  [void](Await { Find-Control '^renamedfixture$' $ct::Button } 'persisted renamed Space heading')
  Write-Output 'PASS renamed Space heading persisted after restart'
} elseif ($Check -eq 'HeadingHover') {
  $heading=Await { Find-Control '^Test$' $ct::Button } 'Space heading'
  Hover $heading
  Start-Sleep -Seconds 1
  [BrowsrSidebarControlCapture]::Save($handle,(Join-Path $EvidenceDirectory 'heading-hover.png'))
  $edit=Await {
    $candidate=Find-Control '^Edit$' $ct::Button
    if ($candidate -and !$candidate.Current.BoundingRectangle.IsEmpty -and
        $candidate.Current.BoundingRectangle.Width -gt 0) { return $candidate }
  } 'Space Edit control with usable bounds'
  if (!$PhysicalInput) { throw 'Heading verification requires guarded physical input' }
  $editBounds=$edit.Current.BoundingRectangle
  [BrowsrContextMenuPhysicalInput]::LeftClick($BrowserProcessId,[int]($editBounds.Left+$editBounds.Width/2),[int]($editBounds.Top+$editBounds.Height/2))
  if ($HoldEditor) {
    $visibleEditor=Await { Find-Control '^Space name$' $ct::Edit } 'visible Space name editor'
    Start-Sleep -Milliseconds 500
    [BrowsrSidebarControlCapture]::Save($handle,(Join-Path $EvidenceDirectory 'editor-ready.png'))
    Write-Output "EDITOR_READY pid=$BrowserProcessId hwnd=$WindowHandle"
    Start-Sleep -Seconds 120
    return
  }
  $field=Await { Find-Control '^Space name$' $ct::Edit } 'Space rename input'
  if (!$PhysicalInput) { throw 'Heading rename verification requires guarded physical input' }
  $valuePattern=$field.GetCurrentPattern([Windows.Automation.ValuePattern]::Pattern)
  if ($valuePattern.Current.Value -ne 'Test') { throw "Editor did not open with Space name; got '$($valuePattern.Current.Value)'" }
  $focused=$uia::FocusedElement
  if ($focused) { Write-Output "Focused control: $($focused.Current.Name) $($focused.Current.ControlType.ProgrammaticName) pid=$($focused.Current.ProcessId)" }
  $bounds=$field.Current.BoundingRectangle
  [BrowsrContextMenuPhysicalInput]::LeftClick($BrowserProcessId,[int]($bounds.Left+$bounds.Width/2),[int]($bounds.Top+$bounds.Height/2))
  $focused=$uia::FocusedElement
  if($focused) { Write-Output "Focused after click: $($focused.Current.Name) $($focused.Current.ControlType.ProgrammaticName) pid=$($focused.Current.ProcessId)" }
  [BrowsrContextMenuPhysicalInput]::SelectAll($BrowserProcessId)
  foreach($character in 'RENAMEDFIXTURE'.ToCharArray()) {
    [BrowsrContextMenuPhysicalInput]::Key($BrowserProcessId,[byte][char]$character)
  }
  $typed=$valuePattern.Current.Value
  Write-Output "Space editor after physical typing: $typed"
  if ($typed -cne 'renamedfixture') { throw "Physical typing did not update Space editor: '$typed'" }
  [BrowsrContextMenuPhysicalInput]::Key($BrowserProcessId,0x0d)
  [void](Await { Find-Control '^renamedfixture$' $ct::Button } 'renamed heading')
  [BrowsrSidebarControlCapture]::Save($handle,(Join-Path $EvidenceDirectory 'heading-renamed.png'))
  Write-Output 'PASS Space Edit control appears, renames and updates the heading'
} else {
  $row=Await { Find-Control $PinPattern $ct::TabItem } 'Space pin row'
  Hover $row
  $button=Await {
    $row=Find-Control $PinPattern $ct::TabItem
    if ($row) { foreach ($candidate in $row.FindAll($scope::Descendants,[Windows.Automation.Condition]::TrueCondition)) {
      if (!$candidate.Current.IsOffscreen -and $candidate.Current.ControlType -eq $ct::Button -and $candidate.Current.Name -match 'Close') { return $candidate }
    }}
  } 'visible close control on Space pin'
  [BrowsrSidebarControlCapture]::Save($handle,(Join-Path $EvidenceDirectory 'pin-before-close.png'))
  $pattern=$button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern)
  $pattern.Invoke()
  Write-Output 'PASS pin close control invoked; inspect screenshot for minus or X and verify catalog/targets separately'
}
