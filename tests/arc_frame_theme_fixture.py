"""Capture synthetic empty Space colors on a private desktop."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from tests.arc_visual_smoke import make_profile, print_window, require_private_desktop, windows


def main(executable, output, tint):
    require_private_desktop()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix='browsr-theme-fixture-') as tmp:
        profile = make_profile(Path(tmp), 1, empty_space=True, tint_override=tint,
                               light_theme=tint != (50, 41, 71))
        proc = subprocess.Popen([executable, '--user-data-dir=' + str(profile),
            '--browsr-import-workspace', '--browsr-import-launcher', '--no-first-run',
            '--no-default-browser-check', '--start-maximized', 'about:blank'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            # The importer replaces its launcher window; wait for that handoff
            # before choosing a handle for capture.
            time.sleep(7)
            deadline = time.monotonic() + 50
            hwnd = None
            while time.monotonic() < deadline and proc.poll() is None:
                for handle, _ in windows(proc.pid):
                    rect = wintypes.RECT()
                    if (ctypes.windll.user32.GetWindowRect(wintypes.HWND(handle), ctypes.byref(rect))
                            and rect.right - rect.left >= 500 and rect.bottom - rect.top >= 300):
                        hwnd = handle
                        break
                if hwnd:
                    break
                time.sleep(.2)
            if not hwnd:
                raise RuntimeError('No drawable fixture window')
            time.sleep(2)
            print_window(hwnd).save(output / 'window.png')
            print('Captured theme', tint, 'to', output)
        finally:
            for handle, _ in windows(proc.pid):
                ctypes.windll.user32.PostMessageW(wintypes.HWND(handle), 0x0010, 0, 0)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[3] not in ('yellow', 'purple'):
        raise SystemExit('Usage: python -m tests.arc_frame_theme_fixture EXE OUTPUT yellow|purple')
    main(str(Path(sys.argv[1]).resolve(strict=True)), sys.argv[2],
         (196, 170, 48) if sys.argv[3] == 'yellow' else (50, 41, 71))
