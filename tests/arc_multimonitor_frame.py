"""Move one disposable restored browser window to every attached monitor."""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import tempfile
import time

from tests.arc_visual_smoke import visible_window, windows

user32 = ctypes.windll.user32
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
user32.GetDpiForWindow.argtypes = [wintypes.HWND]
user32.GetDpiForWindow.restype = wintypes.UINT

class MonitorInfo(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('monitor', wintypes.RECT),
                ('work', wintypes.RECT), ('flags', wintypes.DWORD),
                ('device', wintypes.WCHAR * 32)]


def monitors():
    result = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                  ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    @callback
    def visit(handle, dc, bounds, data):
        info = MonitorInfo(); info.size = ctypes.sizeof(info)
        if not user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            raise ctypes.WinError()
        result.append((info.device, info.work.left, info.work.top,
                       info.work.right, info.work.bottom))
        return True
    if not user32.EnumDisplayMonitors(None, None, visit, 0):
        raise ctypes.WinError()
    return result


def check(executable, output):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='browsr-monitor-') as temporary:
        root = Path(temporary)
        page = root / 'fixture.html'
        page.write_text('<title>Browsr monitor fixture</title><body style="background:white">monitor fixture</body>', encoding='utf-8')
        process = subprocess.Popen([str(executable), '--user-data-dir=' + str(root / 'profile'),
                                    '--no-first-run',
                                      '--disable-features=CalculateNativeWinOcclusion', '--disable-backgrounding-occluded-windows', '--disable-renderer-backgrounding',
                                      '--no-default-browser-check',
                                    '--force-renderer-accessibility', '--window-size=1100,760', page.as_uri()])
        handle = None
        results = []
        try:
            for _ in range(150):
                matches = [(h,t) for h,t in windows(process.pid) if t.startswith('Browsr monitor fixture')]
                if matches:
                    handle = matches[0][0]; break
                time.sleep(.2)
            if not handle:
                raise RuntimeError('Disposable browser did not load the local page')
            for name, left, top, right, bottom in monitors():
                width, height = min(1500, right-left-120), min(1050, bottom-top-120)
                user32.ShowWindow(wintypes.HWND(handle), 9)  # SW_RESTORE
                if not user32.SetWindowPos(wintypes.HWND(handle), None, left+60, top+60,
                                           width, height, 0x0004 | 0x0010):
                    raise ctypes.WinError()
                time.sleep(.8)
                subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass',
                                '-File','tests/arc_monitor_hit.ps1','-BrowserProcessId',str(process.pid)], check=True)
                if not any(h == handle and t.startswith('Browsr monitor fixture') for h,t in windows(process.pid)):
                    raise AssertionError('Local page was not preserved after the move')
                frame = visible_window(handle)
                if frame is None:
                    raise AssertionError('Fixture window was not unobscured for capture')
                slug = name.rsplit('\\',1)[-1]
                frame.save(output / f'{slug}.png')
                rect = wintypes.RECT(); user32.GetWindowRect(wintypes.HWND(handle), ctypes.byref(rect))
                result = dict(display=name, dpi=user32.GetDpiForWindow(wintypes.HWND(handle)),
                              window=[rect.left,rect.top,rect.right,rect.bottom], image=list(frame.size))
                results.append(result); print('PASS',json.dumps(result),flush=True)
            (output/'measurements.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
        finally:
            if handle:
                user32.PostMessageW(wintypes.HWND(handle), 0x10, 0, 0)  # WM_CLOSE
            try: process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait()
                raise RuntimeError('Disposable browser did not close cleanly')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('executable', type=Path)
    parser.add_argument('evidence', type=Path)
    args = parser.parse_args()
    check(args.executable.resolve(), args.evidence.resolve())
