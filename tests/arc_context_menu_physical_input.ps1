# Physical input is restricted to the foreground disposable fixture process.
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BrowsrContextMenuPhysicalInput {
  [StructLayout(LayoutKind.Sequential)] public struct Point { public int X, Y; }
  [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint pid);
  [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point point);
  [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extra);
  [DllImport("user32.dll")] static extern void keybd_event(byte key, byte scan, uint flags, UIntPtr extra);
  static void Validate(int process, int x, int y) {
    uint foreground, underPointer;
    GetWindowThreadProcessId(GetForegroundWindow(), out foreground);
    GetWindowThreadProcessId(WindowFromPoint(new Point { X=x, Y=y }), out underPointer);
    if (foreground != (uint)process || underPointer != (uint)process)
      throw new InvalidOperationException("Physical input is allowed only while the disposable Browsr fixture owns focus and the target point.");
  }
  public static void RightClick(int process, int x, int y) {
    Validate(process,x,y);
    if (!SetCursorPos(x,y)) throw new InvalidOperationException("Could not position the pointer over the fixture row.");
    System.Threading.Thread.Sleep(80);
    Validate(process,x,y);
    mouse_event(0x0008,0,0,0,UIntPtr.Zero);
    System.Threading.Thread.Sleep(80);
    mouse_event(0x0010,0,0,0,UIntPtr.Zero);
    System.Threading.Thread.Sleep(200);
  }
  public static void LeftClick(int process, int x, int y) {
    Validate(process,x,y);
    if (!SetCursorPos(x,y)) throw new InvalidOperationException("Could not position the pointer over the fixture control.");
    System.Threading.Thread.Sleep(80);
    Validate(process,x,y);
    mouse_event(0x0002,0,0,0,UIntPtr.Zero);
    System.Threading.Thread.Sleep(80);
    mouse_event(0x0004,0,0,0,UIntPtr.Zero);
    System.Threading.Thread.Sleep(200);
  }
  public static void Hover(int process, int x, int y) {
    Validate(process,x,y);
    if (!SetCursorPos(x,y)) throw new InvalidOperationException("Could not position the pointer over the submenu row.");
    System.Threading.Thread.Sleep(600);
  }
  public static void Escape(int process) {
    uint foreground;
    GetWindowThreadProcessId(GetForegroundWindow(), out foreground);
    if (foreground != (uint)process)
      throw new InvalidOperationException("Escape is allowed only while the disposable Browsr fixture owns focus.");
    keybd_event(0x1b,0,0,UIntPtr.Zero);
    keybd_event(0x1b,0,2,UIntPtr.Zero);
    System.Threading.Thread.Sleep(180);
  }
  public static void RightArrow(int process) {
    PressKey(process,0x27);
  }
  public static void Key(int process, byte key) {
    PressKey(process,key);
  }
  static void PressKey(int process, byte key) {
    uint foreground;
    GetWindowThreadProcessId(GetForegroundWindow(), out foreground);
    if (foreground != (uint)process)
      throw new InvalidOperationException("Keyboard input is allowed only while the disposable Browsr fixture owns focus.");
    keybd_event(key,0,0,UIntPtr.Zero);
    keybd_event(key,0,2,UIntPtr.Zero);
    System.Threading.Thread.Sleep(180);
  }
}
"@
