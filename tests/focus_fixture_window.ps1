# Bring only a window belonging to the disposable browser process to the front.
# A verifier started in the background may not otherwise own the input queue.
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class BrowsrFixtureFocus {
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool BringWindowToTop(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] static extern bool ShowWindowAsync(IntPtr hwnd, int mode);
    [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int w, int h, uint flags);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid);
    [DllImport("user32.dll")] static extern bool AttachThreadInput(uint from, uint to, bool attach);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [StructLayout(LayoutKind.Sequential)] struct Point { public int x, y; }
    [StructLayout(LayoutKind.Sequential)] struct Rect { public int left, top, right, bottom; }
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr hwnd, out Rect rect);
    [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Point point);
    [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr hwnd, uint flag);
    [DllImport("user32.dll")] static extern bool GetCursorPos(out Point p);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] static extern IntPtr SendMessageTimeout(IntPtr hwnd, uint msg, IntPtr wp, IntPtr lp, uint flags, uint timeout, out IntPtr result);
    [DllImport("user32.dll")] static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extra);
    static bool ActivateExposedCaption(IntPtr hwnd) {
        Rect r;
        Point saved;
        if (!GetWindowRect(hwnd, out r) || !GetCursorPos(out saved)) return false;
        // A verified empty caption can activate an exposed fixture when Windows
        // has granted the foreground lock to another app.
        for (int x = r.left + 24; x < r.right - 24; x += 20) {
            Point p = new Point { x = x, y = r.top + 22 };
            IntPtr hit;
            IntPtr coords = (IntPtr)((p.x & 65535) | (p.y << 16));
            if (GetAncestor(WindowFromPoint(p), 2) != hwnd ||
                SendMessageTimeout(hwnd, 0x84, IntPtr.Zero, coords, 2, 150, out hit) == IntPtr.Zero ||
                hit.ToInt32() != 2) continue;
            try {
                if (!SetCursorPos(p.x,p.y) || GetAncestor(WindowFromPoint(p),2) != hwnd) return false;
                mouse_event(2,0,0,0,UIntPtr.Zero);
                mouse_event(4,0,0,0,UIntPtr.Zero);
                System.Threading.Thread.Sleep(100);
                return GetForegroundWindow() == hwnd;
            } finally { SetCursorPos(saved.x, saved.y); }
        }
        return false;
    }
    public static bool Select(IntPtr hwnd, uint expectedPid) {
        uint owner;
        if (hwnd == IntPtr.Zero || GetWindowThreadProcessId(hwnd, out owner) == 0 || owner != expectedPid)
            return false;
        if (IsIconic(hwnd)) ShowWindowAsync(hwnd, 9);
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
        if (GetForegroundWindow() == hwnd || ActivateExposedCaption(hwnd)) return true;
        // Put the disposable fixture above an obscuring window only long
        // enough to activate its own title bar, then remove topmost status.
        const uint flags = 0x13; // NOMOVE | NOSIZE | NOACTIVATE
        if (!SetWindowPos(hwnd, new IntPtr(-1), 0, 0, 0, 0, flags)) return false;
        try { return ActivateExposedCaption(hwnd); }
        finally { SetWindowPos(hwnd, new IntPtr(-2), 0, 0, 0, 0, flags); }
    }
}
"@
