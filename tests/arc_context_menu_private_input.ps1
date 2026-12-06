# Private-desktop mouse and key messages targeted only at Browsr fixture HWNDs.
Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class BrowsrContextMenuPrivateInput {
  [StructLayout(LayoutKind.Sequential)] public struct Point { public int X, Y; }
  [DllImport("user32.dll")] static extern IntPtr GetThreadDesktop(uint thread);
  [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
  [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern bool GetUserObjectInformationW(IntPtr obj,int index,StringBuilder name,int size,out int needed);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window,out uint pid);
  [DllImport("user32.dll")] static extern bool ScreenToClient(IntPtr window,ref Point point);
  [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point point);
  [DllImport("user32.dll")] static extern bool PostMessageW(IntPtr window,uint message,IntPtr w,IntPtr l);
  [DllImport("user32.dll")] static extern IntPtr SendMessageTimeoutW(IntPtr window,uint message,IntPtr w,IntPtr l,uint flags,uint timeout,out IntPtr result);
  static string DesktopName(uint thread) {
    var name = new StringBuilder(256); int needed;
    if (!GetUserObjectInformationW(GetThreadDesktop(thread),2,name,name.Capacity*2,out needed))
      throw new InvalidOperationException("Cannot identify isolated fixture desktop.");
    return name.ToString();
  }
  static uint Validate(IntPtr window,int process) {
    uint owner; uint target = GetWindowThreadProcessId(window,out owner);
    uint self = GetCurrentThreadId(); string desktop = DesktopName(self);
    if (window == IntPtr.Zero || owner != process || !desktop.StartsWith("BrowsrFixture",StringComparison.Ordinal) ||
        DesktopName(target) != desktop)
      throw new InvalidOperationException("Input requires an HWND owned by Browsr on the private fixture desktop.");
    return target;
  }
  static IntPtr Pack(Point point) { return (IntPtr)((point.X & 65535) | (point.Y << 16)); }
  public static void RightClick(IntPtr window,int process,int screenX,int screenY) {
    var point = new Point { X=screenX,Y=screenY };
    IntPtr target = WindowFromPoint(point);
    if (target == IntPtr.Zero) target=window;
    Validate(target,process);
    if (!ScreenToClient(target,ref point)) throw new InvalidOperationException("Could not map private click point.");
    IntPtr packed = Pack(point);
    if (!PostMessageW(target,0x0200,(IntPtr)2,packed) ||
        !PostMessageW(target,0x0204,(IntPtr)2,packed) ||
        !PostMessageW(target,0x0205,IntPtr.Zero,packed))
      throw new InvalidOperationException("Could not post a private right-click to the fixture HWND.");
  }
  public static void HoverAt(int process,int screenX,int screenY) {
    var point = new Point { X=screenX,Y=screenY };
    IntPtr window = WindowFromPoint(point);
    Validate(window,process);
    if (!ScreenToClient(window,ref point) || !PostMessageW(window,0x0200,IntPtr.Zero,Pack(point)))
      throw new InvalidOperationException("Could not post a private hover to the menu HWND.");
  }
  public static void EscapeAt(int process,int screenX,int screenY) {
    var point = new Point { X=screenX,Y=screenY };
    IntPtr window = WindowFromPoint(point);
    Validate(window,process);
    IntPtr result;
    if (SendMessageTimeoutW(window,0x0100,(IntPtr)0x1b,(IntPtr)1,2,2500,out result) == IntPtr.Zero ||
        SendMessageTimeoutW(window,0x0101,(IntPtr)0x1b,(IntPtr)0xc0000001,2,2500,out result) == IntPtr.Zero)
      throw new InvalidOperationException("Could not dispatch Escape to the private menu HWND.");
  }
  public static void KeyAt(int process,int screenX,int screenY,int key) {
    var point = new Point { X=screenX,Y=screenY };
    IntPtr window = WindowFromPoint(point);
    Validate(window,process);
    IntPtr result;
    if (SendMessageTimeoutW(window,0x0100,(IntPtr)key,(IntPtr)1,2,2500,out result) == IntPtr.Zero ||
        SendMessageTimeoutW(window,0x0101,(IntPtr)key,(IntPtr)0xc0000001,2,2500,out result) == IntPtr.Zero)
      throw new InvalidOperationException("Could not dispatch a keyboard key to the private menu HWND.");
  }
}
"@
