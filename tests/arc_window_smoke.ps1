# SPDX-License-Identifier: GPL-3.0-only
# Exercise the native accelerators only in the dedicated smoke-test window.
param([Parameter(Mandatory)][int]$BrowserProcessId,
      [ValidateSet("First","Second")][string]$ChooseSpace, [switch]$PrivateDesktop)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot "focus_fixture_window.ps1")
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Collections.Generic;
using System.Text;
public static class BrowsrSmokeWindow {
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr handle);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  public delegate bool EnumProc(IntPtr hwnd, IntPtr unused);
  [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc callback, IntPtr unused);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
  [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
  [DllImport("user32.dll")] static extern IntPtr GetThreadDesktop(uint thread);
  [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern bool GetUserObjectInformation(IntPtr obj, int index, StringBuilder name, int size, out int needed);
  [DllImport("user32.dll")] static extern bool AttachThreadInput(uint source, uint target, bool attach);
  [DllImport("user32.dll")] static extern bool GetKeyboardState(byte[] state);
  [DllImport("user32.dll")] static extern bool SetKeyboardState(byte[] state);
  [DllImport("user32.dll")] static extern IntPtr SendMessageTimeout(IntPtr hwnd, uint message, IntPtr w, IntPtr l, uint flags, uint ms, out IntPtr result);
  public static IntPtr[] OwnedWindows(int process) {
    var windows = new List<IntPtr>();
    EnumWindows((hwnd, unused) => {
      uint pid;
      GetWindowThreadProcessId(hwnd, out pid);
      if (pid == process && IsWindowVisible(hwnd)) windows.Add(hwnd);
      return true;
    }, IntPtr.Zero);
    return windows.ToArray();
  }
  static string DesktopName(uint thread) {
    var name = new StringBuilder(256);
    int needed;
    if (!GetUserObjectInformation(GetThreadDesktop(thread), 2, name, name.Capacity * 2, out needed))
      throw new InvalidOperationException("Cannot identify isolated desktop.");
    return name.ToString();
  }
  public static void SendPrivateKey(IntPtr window, int process, int key, bool control) {
    uint owner;
    uint target = GetWindowThreadProcessId(window, out owner);
    uint self = GetCurrentThreadId();
    var desktop = DesktopName(self);
    if (owner != process || !desktop.StartsWith("BrowsrFixture", StringComparison.Ordinal) ||
        DesktopName(target) != desktop)
      throw new InvalidOperationException("Private keys require the named fixture desktop and process.");
    if (!AttachThreadInput(self,target,true))
      throw new InvalidOperationException("Cannot attach to the private fixture's input queue.");
    var saved = new byte[256];
    bool captured = false;
    try {
      if (!GetKeyboardState(saved)) throw new InvalidOperationException("Cannot read private key state.");
      captured = true;
      var down = (byte[])saved.Clone();
      down[0x12] = down[0xa4] = 0x80;
      if (control) down[0x11] = down[0xa2] = 0x80;
      if (!SetKeyboardState(down)) throw new InvalidOperationException("Cannot set private key state.");
      IntPtr result;
      if (SendMessageTimeout(window, 0x104, (IntPtr)key, (IntPtr)0x20000001, 2, 4000, out result) == IntPtr.Zero)
        throw new InvalidOperationException("Private key dispatch failed.");
      SendMessageTimeout(window, 0x105, (IntPtr)key, (IntPtr)unchecked((int)0xe0000001), 2, 4000, out result);
    } finally {
      if (captured) SetKeyboardState(saved);
      AttachThreadInput(self,target,false);
    }
  }
}
"@
function Find-TestWindow([string]$Title) {
    foreach ($owned in [BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId)) {
        $window = [System.Windows.Automation.AutomationElement]::FromHandle($owned)
        if ($window.Current.Name.StartsWith($Title, [StringComparison]::Ordinal)) { return $window }
    }
}
function Wait-TestWindow([string]$Title) {
    $deadline = (Get-Date).AddSeconds(12)
    do {
        $window = Find-TestWindow $Title
        if ($window) { return $window }
        Start-Sleep -Milliseconds 100
    } while ((Get-Date) -lt $deadline)
    $observed = @([BrowsrSmokeWindow]::OwnedWindows($BrowserProcessId) | ForEach-Object {
        [System.Windows.Automation.AutomationElement]::FromHandle($_).Current.Name }) -join ' | '
    Write-Output "Observed window titles: $observed" | Out-Host
    throw "The synthetic test window did not show '$Title'."
}
if ($ChooseSpace) {
    $prior = if ($ChooseSpace -eq 'Second') { 'Pin home' } else { 'Other space' }
    $window = Wait-TestWindow $prior
    $name = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::NameProperty,$ChooseSpace)
    $type = [Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::Button)
    $chip = $window.FindFirst([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.AndCondition]::new($name,$type))
    if (!$chip) { throw "Fixture has no '$ChooseSpace' Space button" }
    $chip.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
    return
}
$testWindow = Wait-TestWindow 'Pin home'
$handle = [IntPtr]$testWindow.Current.NativeWindowHandle
$original = [BrowsrSmokeWindow]::GetForegroundWindow()
try {
    if (!$PrivateDesktop -and [BrowsrSmokeWindow]::GetForegroundWindow() -ne $handle) {
        [void][BrowsrFixtureFocus]::Select($handle, $BrowserProcessId)
        Start-Sleep -Milliseconds 300
    }
    foreach ($step in @(
        @{ Keys = '%2'; VK = 0x32; Title = 'Other space' },
        @{ Keys = '^%{RIGHT}'; VK = 0x27; Title = 'Pin home' },
        @{ Keys = '^%{LEFT}'; VK = 0x25; Title = 'Other space' },
        @{ Keys = '%1'; VK = 0x31; Title = 'Pin home' }
    )) {
        if (!$PrivateDesktop -and [BrowsrSmokeWindow]::GetForegroundWindow() -ne $handle) {
            throw 'Keyboard check stopped because focus left the synthetic window.'
        }
        Write-Output "Checking $($step.Keys) -> $($step.Title)"
        if ($PrivateDesktop) {
            [BrowsrSmokeWindow]::SendPrivateKey($handle, $BrowserProcessId, $step.VK, $step.Keys.StartsWith('^'))
        } else {
            [System.Windows.Forms.SendKeys]::SendWait($step.Keys)
        }
        $result = Wait-TestWindow $step.Title
        if ([IntPtr]$result.Current.NativeWindowHandle -ne $handle) {
            throw 'Switching Spaces changed the active test window.'
        }
    }
    Write-Output 'PASS Alt+number and Ctrl+Alt+arrow wrap in both directions'
} finally {
    if (!$PrivateDesktop -and $original -ne $handle -and [BrowsrSmokeWindow]::GetForegroundWindow() -eq $handle) {
        [void][BrowsrSmokeWindow]::SetForegroundWindow($original)
    }
}
