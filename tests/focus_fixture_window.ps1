# Bring only a window belonging to the disposable browser process to the front.
# A verifier started in the background may not otherwise own the input queue.
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BrowsrFixtureFocus {
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool BringWindowToTop(IntPtr hwnd);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
    [DllImport("user32.dll")] static extern bool AttachThreadInput(uint from, uint to, bool attach);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    public static bool Select(IntPtr hwnd, uint expectedPid) {
        uint owner;
        if (hwnd == IntPtr.Zero || GetWindowThreadProcessId(hwnd, out owner) == 0 || owner != expectedPid)
            return false;
        IntPtr current = GetForegroundWindow();
        if (current == hwnd) return true;
        uint thread = GetCurrentThreadId();
        uint foreground = GetWindowThreadProcessId(current, out owner);
        bool attached = foreground != 0 && foreground != thread && AttachThreadInput(thread, foreground, true);
        try {
            BringWindowToTop(hwnd);
            SetForegroundWindow(hwnd);
        } finally {
            if (attached) AttachThreadInput(thread, foreground, false);
        }
        return GetForegroundWindow() == hwnd;
    }
}
"@
