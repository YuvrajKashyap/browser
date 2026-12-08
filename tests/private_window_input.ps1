# SPDX-License-Identifier: GPL-3.0-only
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
  [StructLayout(LayoutKind.Sequential)] struct Point { public int x, y; }
  [DllImport("user32.dll")] static extern bool ScreenToClient(IntPtr hwnd, ref Point point);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr hwnd, uint message, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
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
  static uint ValidatePrivateWindow(IntPtr window, int process) {
    uint owner;
    uint target = GetWindowThreadProcessId(window, out owner);
    uint self = GetCurrentThreadId();
    var desktop = DesktopName(self);
    if (owner != process || !desktop.StartsWith("BrowsrFixture", StringComparison.Ordinal) ||
        DesktopName(target) != desktop)
      throw new InvalidOperationException("Private keys require the named fixture desktop and process.");
    return target;
  }
  public static void Click(IntPtr window, int process, int x, int y) {
    ValidatePrivateWindow(window, process);
    var point = new Point { x = x, y = y };
    if (!ScreenToClient(window, ref point)) throw new InvalidOperationException("Could not map fixture point.");
    var location = (IntPtr)((point.x & 65535) | (point.y << 16));
    if (!PostMessage(window, 0x200, IntPtr.Zero, location) ||
        !PostMessage(window, 0x201, (IntPtr)1, location) ||
        !PostMessage(window, 0x202, IntPtr.Zero, location))
      throw new InvalidOperationException("Could not click the private fixture window.");
  }
  public static void Drag(IntPtr window, int process, int x, int y, int endX, int endY) {
    uint target = ValidatePrivateWindow(window, process);
    uint self = GetCurrentThreadId();
    if (!AttachThreadInput(self,target,true)) throw new InvalidOperationException("Cannot attach fixture input.");
    var saved = new byte[256];
    bool captured = false;
    try {
      captured = GetKeyboardState(saved);
      if (!captured) throw new InvalidOperationException("Cannot read fixture buttons.");
      var down = (byte[])saved.Clone();
      down[1] = 0x80;
      for (int i = -1; i <= 21; ++i) {
        int n = Math.Max(0, Math.Min(i, 20));
        bool held = i >= 0 && i <= 20;
        var point = new Point { x = x + (endX-x)*n/20, y = y + (endY-y)*n/20 };
        IntPtr result;
        if (!ScreenToClient(window, ref point) || !SetKeyboardState(held ? down : saved) ||
            SendMessageTimeout(window, i == 0 ? 0x201u : i == 21 ? 0x202u : 0x200u,
              held ? (IntPtr)1 : IntPtr.Zero, (IntPtr)((point.x & 65535) | (point.y << 16)),
              2, 4000, out result) == IntPtr.Zero)
          throw new InvalidOperationException("Fixture drag failed at step " + i);
        System.Threading.Thread.Sleep(25);
      }
    } finally {
      if (captured) SetKeyboardState(saved);
      AttachThreadInput(self,target,false);
    }
  }
  public static void Dispatch(IntPtr window, int process, int key, bool pressed, bool alt, bool control, bool shift) {
    uint target = ValidatePrivateWindow(window, process);
    uint self = GetCurrentThreadId();
    if (!AttachThreadInput(self,target,true))
      throw new InvalidOperationException("Cannot attach to the private fixture's input queue.");
    var saved = new byte[256];
    bool captured = false;
    try {
      if (!GetKeyboardState(saved)) throw new InvalidOperationException("Cannot read private key state.");
      captured = true;
      var down = (byte[])saved.Clone();
      down[0x12] = down[0xa4] = (byte)(alt ? 0x80 : 0);
      down[0x11] = down[0xa2] = (byte)(control ? 0x80 : 0);
      down[0x10] = down[0xa0] = (byte)(shift ? 0x80 : 0);
      if (!SetKeyboardState(down)) throw new InvalidOperationException("Cannot set private key state.");
      uint message = (uint)((alt ? 0x104 : 0x100) + (pressed ? 0 : 1));
      int flags = (alt ? 0x20000000 : 0) | (pressed ? 1 : unchecked((int)0xc0000001));
      IntPtr result;
      if (SendMessageTimeout(window, message, (IntPtr)key, (IntPtr)flags, 2, 4000, out result) == IntPtr.Zero)
        throw new InvalidOperationException("Private key dispatch failed.");
    } finally {
      if (captured) SetKeyboardState(saved);
      AttachThreadInput(self,target,false);
    }
  }
  public static void SendPrivateKey(IntPtr window, int process, int key, bool control) {
    Dispatch(window, process, key, true, true, control, false);
    Dispatch(window, process, key, false, true, control, false);
  }
}
"@
