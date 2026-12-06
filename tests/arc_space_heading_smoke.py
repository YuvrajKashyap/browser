"""Exercise the Space heading using an isolated, synthetic Windows profile."""
import argparse
from http.server import ThreadingHTTPServer
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import ctypes
from tests.arc_visual_smoke import FixturePage, make_profile, require_private_desktop, windows

parser = argparse.ArgumentParser()
parser.add_argument('browser')
parser.add_argument('scratch')
parser.add_argument('--picker-only', action='store_true')
args = parser.parse_args()
require_private_desktop()
with tempfile.TemporaryDirectory(dir=args.scratch) as temp, ThreadingHTTPServer(('127.0.0.1', 0), FixturePage) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = make_profile(Path(temp), server.server_port)
    process = subprocess.Popen([args.browser, '--enable-features=NetworkServiceInProcess2',
        '--user-data-dir=' + str(profile), '--browsr-import-workspace', '--browsr-import-launcher',
        '--no-first-run', '--no-default-browser-check', '--force-renderer-accessibility',
        '--start-maximized', 'about:blank'])
    try:
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline and process.poll() is None:
            match = next(((hwnd, title) for hwnd, title in windows(process.pid)
                          if title.startswith('Browsr visual fixture /site/8')), None)
            if match:
                break
            time.sleep(.2)
        else:
            raise RuntimeError('Synthetic fixture window did not open')
        subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
            str(Path(__file__).with_name('arc_space_heading_input.ps1')),
            str(process.pid), '🎓  Space 3', 'Space 3', 'Space 4', '💵  Space 4',
            '💵  Renamed Space', 'Renamed Space', '-PrivateDesktop',
            *(['-PickerOnly'] if args.picker_only else [])], check=True, timeout=90)
    finally:
        for hwnd, _ in windows(process.pid):
            ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
        try:
            process.wait(timeout=12)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=20)
        server.shutdown()
