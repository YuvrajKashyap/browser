"""Exercise a synthetic Space pin across close, restart and removal.

Run on the isolated desktop:
  python -m tests.private_desktop python -m tests.arc_sidebar_pin_lifecycle BROWSER_EXE SCRATCH EVIDENCE
Screenshots require visual inspection for the minus, X and New Tab hover artwork.
"""
import ctypes
from contextlib import nullcontext
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import urlopen

from tests.arc_context_menu_smoke import require_private_desktop
from tests.arc_visual_smoke import print_window, windows
from tests.timed_archive_smoke import launched, wait_for


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        body = (b'<title>Pin lifecycle</title>' if self.path == '/pin'
                else b'<title>Today lifecycle</title>')
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def target(root, address):
    port = int((root / 'DevToolsActivePort').read_text().splitlines()[0])
    with urlopen(f'http://127.0.0.1:{port}/json/list', timeout=3) as response:
        return next((p['id'] for p in json.load(response)
                     if p['type'] == 'page' and p['url'] == address), None)


def probe(pid, check, evidence, physical=False):
    hwnd = wait_for(lambda: next((handle for handle, title in windows(pid) if 'lifecycle' in title.lower()), None))
    ctypes.windll.user32.ShowWindow(hwnd, 9)
    time.sleep(1)
    evidence.mkdir(parents=True, exist_ok=True)
    if physical:
        focus = Path(__file__).with_name('focus_fixture_window.ps1')
        env = dict(__import__('os').environ, BROWSR_FOCUS_HELPER=str(focus),
                   BROWSR_HWND=str(hwnd), BROWSR_FIXTURE_PID=str(pid))
        script = (". $env:BROWSR_FOCUS_HELPER; "
                  "if (![BrowsrFixtureFocus]::Select([IntPtr][long]$env:BROWSR_HWND, "
                  "[uint32]$env:BROWSR_FIXTURE_PID)) { exit 1 }")
        subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                        '-Command', script], check=True, timeout=20, env=env)
    capture = print_window(hwnd)
    if capture:
        capture.save(evidence / 'window-before-probe.png')
    subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                    '-File', str(Path(__file__).with_name('arc_sidebar_controls_probe.ps1')),
                    '-BrowserProcessId', str(pid), '-WindowHandle', str(hwnd), '-Check', check,
                    '-PinPattern', 'Pin lifecycle', '-EvidenceDirectory', str(evidence),
                    *(['-PhysicalInput'] if physical else []),
                    *(['-HoldEditor'] if '--hold-editor' in sys.argv and check == 'HeadingHover' else [])],
                   check=True, timeout=150 if '--hold-editor' in sys.argv else 45)


def catalog(root):
    prefs = json.loads((root / 'Default' / 'Preferences').read_text(encoding='utf-8'))
    return prefs.get('browsr', {}).get('pins', {}).get('catalog', {}).get('records', {})


def main():
    physical = '--physical-input' in sys.argv
    if not physical:
        require_private_desktop()
    exe, scratch, evidence = map(Path, sys.argv[1:4])
    exe = exe.resolve(strict=True)
    scratch.mkdir(parents=True, exist_ok=True)
    evidence.mkdir(parents=True, exist_ok=True)
    with nullcontext(tempfile.mkdtemp(prefix='sidebar-pin-', dir=scratch)) as tmp, \
            ThreadingHTTPServer(('127.0.0.1', 0), Site) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        root = Path(tmp)
        print(f'Fixture profile: {root}', flush=True)
        (root / 'Default').mkdir()
        home = f'http://127.0.0.1:{server.server_port}/pin'
        today = f'http://127.0.0.1:{server.server_port}/today'
        space = '01234567012345670123456701234567'
        fixture = {'version': 1, 'active': space, 'selected': 'pin',
                   'spaces': [{'id': space, 'name': 'Test', 'color': -1, 'icon': ''}],
                   'tabs': [{'kind': 'pin', 'space': space, 'home': home, 'url': home,
                             'source': 'pin', 'title': 'Pin lifecycle'},
                            {'kind': 'today', 'space': space, 'url': today,
                             'source': 'today', 'title': 'Today lifecycle'}]}
        (root / 'Browsr import.json').write_text(json.dumps(fixture), encoding='utf-8')
        with launched(exe, root, importing=True, extra_args=['--force-renderer-accessibility']) as pages:
            old_id = wait_for(lambda: target(root, home))
            probe(pages.browser_pid, 'NewTabHover', evidence / 'new-tab', physical)
            probe(pages.browser_pid, 'PreviewTiming', evidence / 'preview', physical) if '--preview' in sys.argv else None
            probe(pages.browser_pid, 'HeadingHover', evidence / 'heading', physical) if '--heading' in sys.argv else None
            probe(pages.browser_pid, 'PinClose', evidence / 'live-pin', physical)
            wait_for(lambda: target(root, home) and target(root, home) != old_id)
            time.sleep(4)  # Allow debounced session writes to reach disk.
        assert any(record.get('home') == home for record in catalog(root).values()), 'closing live pin removed its catalog entry'
        if '--first-phase-only' in sys.argv:
            server.shutdown()
            return
        with launched(exe, root, extra_args=['--force-renderer-accessibility']) as pages:
            wait_for(lambda: target(root, home))
            probe(pages.browser_pid, 'HeadingVerify', evidence / 'heading-after-restart', physical) if '--heading' in sys.argv else None
            probe(pages.browser_pid, 'PinClose', evidence / 'restored-pin', physical)
            time.sleep(4)
        assert not any(record.get('home') == home for record in catalog(root).values()), 'removing restored pin left its catalog entry'
        with launched(exe, root, extra_args=['--force-renderer-accessibility']) as pages:
            wait_for(lambda: today in pages())
            time.sleep(2)
            assert home not in pages(), 'removed pin returned after restart'
        server.shutdown()
    print('PASS pin catalog survives live close and is removed after restored-pin close')
    print('Inspect live-pin/pin-before-close.png for minus, restored-pin/pin-before-close.png for X, and new-tab/new-tab-hover.png for spacing and shortcut peek')


if __name__ == '__main__':
    main()
