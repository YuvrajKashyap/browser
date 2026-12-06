"""Capture a disposable Home and slow page on the private Windows desktop.

python -m tests.private_desktop python -m tests.toolbar_native_fixture EXE OUTPUT
The output is evidence for visual review; a capture alone is not a pass.
"""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from http.server import ThreadingHTTPServer
from PIL import ImageChops

from tests.arc_visual_smoke import print_window, require_private_desktop, windows
from tests.slow_loading_fixture import Handler


def wait_for(call, label, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = call()
            if value:
                return value
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        time.sleep(.15)
    raise RuntimeError(f"Timed out waiting for {label}")


def main(executable, output, mode=''):
    require_private_desktop()
    executable = Path(executable).resolve(strict=True)
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    with tempfile.TemporaryDirectory(prefix='browsr-toolbar-fixture-') as profile:
        proc = subprocess.Popen([str(executable), '--no-first-run',
            '--no-default-browser-check', '--start-maximized',
            *(['--force-prefers-reduced-motion'] if mode == '--reduced' else []),
            '--user-data-dir=' + profile, '--remote-debugging-port=0',
            'chrome://new-tab-page/'], stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL)
        try:
            def drawable_window():
                for handle, _ in windows(proc.pid):
                    rect = wintypes.RECT()
                    if (ctypes.windll.user32.GetWindowRect(wintypes.HWND(handle),
                                                          ctypes.byref(rect)) and
                            rect.right - rect.left >= 500 and
                            rect.bottom - rect.top >= 300):
                        return handle
                return None
            hwnd = wait_for(drawable_window, 'drawable fixture window')
            portfile = Path(profile) / 'DevToolsActivePort'
            port = wait_for(lambda: int(portfile.read_text().splitlines()[0]),
                            'debugging endpoint')
            base = f'http://127.0.0.1:{port}'
            def page():
                with urllib.request.urlopen(base + '/json/list', timeout=3) as response:
                    return next((item for item in json.load(response)
                                 if item.get('type') == 'page' and
                                 item.get('url', '').startswith(
                                     ('chrome://new-tab-page', 'chrome://newtab'))),
                                None)
            target = wait_for(page, 'Home page')
            time.sleep(3)
            home = print_window(hwnd)
            home.save(output / 'home.png')
            dpi = ctypes.windll.user32.GetDpiForWindow(wintypes.HWND(hwnd))
            with urllib.request.urlopen(base + '/json/version', timeout=3) as response:
                browser_endpoint = json.load(response)['webSocketDebuggerUrl']
            navigator = subprocess.Popen(['node', str(Path(__file__).with_name(
                'toolbar_navigate_fixture.mjs')), target['webSocketDebuggerUrl'],
                f'http://127.0.0.1:{server.server_port}/', mode, browser_endpoint,
                target['id']])
            frames = []
            started = time.monotonic()
            for number in range(30):
                time.sleep(.24)
                frame = print_window(hwnd)
                frame.save(output / f'loading-{number:02}.png')
                frames.append(frame)
            if navigator.wait(timeout=15) != 0:
                raise RuntimeError('Navigation request failed')
            time.sleep(1)
            final = print_window(hwnd)
            final.save(output / 'loaded.png')
            # The candidate paints the pulse centered in the address field.
            # Save differences without treating them as proof of a pulse.
            scale = dpi / 96
            w = home.width
            crop = (max(0, w // 2 - round(100 * scale)), 0,
                    min(w, w // 2 + round(100 * scale)), round(45 * scale))
            diffs = [ImageChops.difference(a.crop(crop), b.crop(crop)).getbbox()
                     for a, b in zip(frames, frames[1:])]
            (output / 'capture.json').write_text(json.dumps({
                'executable': str(executable), 'dpi': dpi,
                'size': list(home.size), 'crop': crop,
                'elapsed_seconds': time.monotonic() - started,
                'consecutive_differences': sum(d is not None for d in diffs),
                'note': 'Inspect frames for pulse and disappearance; differences alone are not a pass.'
            }, indent=2), encoding='utf-8')
            print(f'Captured Home, 30 loading frames, and final state: {output}')
        finally:
            for hwnd, _ in windows(proc.pid):
                ctypes.windll.user32.PostMessageW(wintypes.HWND(hwnd), 0x0010, 0, 0)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            server.shutdown()
            server.server_close()


if __name__ == '__main__':
    if len(sys.argv) not in (3, 4) or (len(sys.argv) == 4 and sys.argv[3] not in ('--stop', '--switch', '--reduced')):
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
