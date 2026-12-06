param([Parameter(Mandatory)][int]$BrowserProcessId,[ValidateSet("Duplicate","Separate tabs","Cancel transfer","Confirm transfer")][string]$Action="Separate tabs",[string]$ProfileName,[string]$CapturePath,[switch]$PrivateMenu)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, WindowsBase, System.Drawing
. (Join-Path $PSScriptRoot 'focus_fixture_window.ps1')
Add-Type @"
using System;
using System.Drawing;
using System.Runtime.InteropServices;
public class SplitRowMouse {
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr c);
 [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h,uint m,IntPtr w,IntPtr l);
 [StructLayout(LayoutKind.Sequential)] public struct Rect { public int left,top,right,bottom; }
 [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h,out Rect rect);
 [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h,IntPtr dc,uint flags);
 [DllImport("user32.dll")] public static extern bool ScreenToClient(IntPtr h,ref Point pt);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")] public static extern void mouse_event(uint f,int x,int y,uint data,UIntPtr extra);
 [DllImport("user32.dll")] public static extern IntPtr WindowFromPoint(Point pt);
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
}
"@ -ReferencedAssemblies System.Drawing
[void][SplitRowMouse]::SetThreadDpiAwarenessContext([IntPtr](-4))
$uia=[Windows.Automation.AutomationElement]
$scope=[Windows.Automation.TreeScope]
$types=[Windows.Automation.ControlType]
$owned=[Windows.Automation.PropertyCondition]::new($uia::ProcessIdProperty,$BrowserProcessId)
function Named($name) {return [Windows.Automation.PropertyCondition]::new($uia::NameProperty,$name)}
if ($PrivateMenu) {
    . (Join-Path $PSScriptRoot 'private_window_input.ps1')
    $handle=[BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId) | Where-Object {
        $uia::FromHandle($_).Current.Name -like '*Browsr*'
    } | Select-Object -First 1
    if (!$handle) {throw 'Private split fixture window missing'}
} else {
    $handle=(Get-Process -Id $BrowserProcessId).MainWindowHandle
    if (![BrowsrFixtureFocus]::Select($handle,$BrowserProcessId)) {throw 'Cannot focus the split fixture'}
}
function OwnedSurfaces {
    if ($PrivateMenu) {
        foreach ($h in [BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId)) {$uia::FromHandle($h)}
    } else {$uia::RootElement.FindAll($scope::Children,$owned)}
}
$window=$uia::FromHandle($handle)
$leaf=$window.FindAll($scope::Descendants,[Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty,$types::TabItem)) |
    Where-Object {$_.Current.Name -match 'left|first-fallback' -and !$_.Current.IsOffscreen} | Select-Object -First 1
if (!$leaf) {throw 'Neither synthetic pane had a sidebar tab row'}
$b=$leaf.Current.BoundingRectangle
$point=[Drawing.Point]::new([int]($b.X+$b.Width*0.43),[int]($b.Y+$b.Height/2))
if ($PrivateMenu) {
    $packed=[IntPtr](($point.Y -shl 16) -bor ($point.X -band 65535))
    $client=$point
    if (![SplitRowMouse]::ScreenToClient($handle,[ref]$client)) {throw 'Cannot locate the split row'}
    $location=[IntPtr](($client.Y -shl 16) -bor ($client.X -band 65535))
    [void][SplitRowMouse]::PostMessage($handle,0x204,[IntPtr]2,$location)
    [void][SplitRowMouse]::PostMessage($handle,0x205,[IntPtr]0,$location)
} else {
[uint32]$pidAtPoint=0
[void][SplitRowMouse]::GetWindowThreadProcessId([SplitRowMouse]::WindowFromPoint($point),[ref]$pidAtPoint)
if ($pidAtPoint -ne $BrowserProcessId) {throw 'A different process covers the synthetic row'}
[void][SplitRowMouse]::SetCursorPos($point.X,$point.Y)
[SplitRowMouse]::mouse_event(8,0,0,0,[UIntPtr]::Zero)
[SplitRowMouse]::mouse_event(16,0,0,0,[UIntPtr]::Zero)
}
function MenuItem($name) {
    foreach ($surface in (OwnedSurfaces)) {
        $found=$surface.FindFirst($scope::Descendants,[Windows.Automation.AndCondition]::new((Named $name),
            [Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty,$types::MenuItem)))
        if ($found) {return $found}
    }
}
$until=(Get-Date).AddSeconds(6)
do {$separate=MenuItem 'Separate tabs'; if (!$separate) {Start-Sleep -Milliseconds 100}} while (!$separate -and (Get-Date) -lt $until)
if (!$separate) {throw 'The native split sidebar menu did not open'}
foreach ($name in @('Pin','Duplicate','New group with tab','Move to profile','Move to window','left','first-fallback','Close','Close other tabs','Close tabs below')) {
    $item=MenuItem $name
    if (!$item) {throw "Missing split menu entry: $name"}
    if ($name -eq 'Pin' -and $item.Current.IsEnabled) {throw 'Pin should be disabled for this split'}
}
if ($CapturePath) {
    $menu = [Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($separate)
    while ($menu -and $menu.Current.ControlType -ne $types::Menu) {
        $menu = [Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($menu)
    }
    if (!$menu -or $menu.Current.ProcessId -ne $BrowserProcessId) {throw 'Cannot locate the owned popup for capture'}
    $bounds = $menu.Current.BoundingRectangle
    $picture = [Drawing.Bitmap]::new([int][Math]::Ceiling($bounds.Width), [int][Math]::Ceiling($bounds.Height))
    $graphics = [Drawing.Graphics]::FromImage($picture)
    try {
        if ($PrivateMenu) {
            $ancestor=$menu
            while ($ancestor -and !$ancestor.Current.NativeWindowHandle) {$ancestor=[Windows.Automation.TreeWalker]::RawViewWalker.GetParent($ancestor)}
            if (!$ancestor -or $ancestor.Current.ProcessId -ne $BrowserProcessId) {throw 'Cannot identify native popup window'}
            $popup=[IntPtr]$ancestor.Current.NativeWindowHandle
            $rect=[SplitRowMouse+Rect]::new()
            if (![SplitRowMouse]::GetWindowRect($popup,[ref]$rect)) {throw 'Cannot measure popup capture bounds'}
            $full=[Drawing.Bitmap]::new(($rect.right-$rect.left),($rect.bottom-$rect.top))
            $fullGraphics=[Drawing.Graphics]::FromImage($full)
            try {
                $dc=$fullGraphics.GetHdc()
                try {
                    if (![SplitRowMouse]::PrintWindow($popup,$dc,2)) {throw 'Cannot capture native popup'}
                } finally {$fullGraphics.ReleaseHdc($dc)}
                $crop=[Drawing.Rectangle]::new(([int]$bounds.Left-$rect.left),([int]$bounds.Top-$rect.top),$picture.Width,$picture.Height)
                $target=[Drawing.Rectangle]::new(0,0,$picture.Width,$picture.Height)
                $graphics.DrawImage($full,$target,$crop,[Drawing.GraphicsUnit]::Pixel)
            } finally {$fullGraphics.Dispose();$full.Dispose()}
        } else {
            $graphics.CopyFromScreen([int]$bounds.Left,[int]$bounds.Top,0,0,$picture.Size)
        }
        $picture.Save($CapturePath,[Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $picture.Dispose()
    }
}
if ($Action -like '*transfer') {
    $entry = MenuItem 'Move to profile'
    if (!$entry.Current.IsEnabled) {throw 'Move to profile disabled in a two-profile web fixture'}
    $entry.GetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern).Expand()
    $until=(Get-Date).AddSeconds(5)
    do {
        $destination=MenuItem $ProfileName
        if(!$destination) {Start-Sleep -Milliseconds 100}
    } while (!$destination -and (Get-Date) -lt $until)
    if (!$destination) {throw "Eligible profile missing: $ProfileName"}
    $destination.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    $buttonName = if ($Action -eq 'Cancel transfer') {'Cancel'} else {'Move split'}
    $until = (Get-Date).AddSeconds(6)
    do {
        foreach ($surface in (OwnedSurfaces)) {
            $button=$surface.FindFirst($scope::Descendants,[Windows.Automation.AndCondition]::new((Named $buttonName),
                [Windows.Automation.PropertyCondition]::new($uia::ControlTypeProperty,$types::Button)))
            if ($button -and $button.Current.IsEnabled) {
                Start-Sleep -Milliseconds 900
                $button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
                Start-Sleep -Milliseconds 300
                return
            }
        }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $until)
    throw 'The profile move confirmation failed to appear'
}
$item = MenuItem $Action
$item.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
if ($Action -eq 'Duplicate') {return}
$until=(Get-Date).AddSeconds(6)
while ($window.FindFirst($scope::Descendants,(Named 'Split View Resize Handle (draggable)'))) {
    if ((Get-Date) -gt $until) {throw 'The split divider survived Separate tabs'}
    Start-Sleep -Milliseconds 100
}