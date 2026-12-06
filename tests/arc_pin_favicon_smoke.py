# SPDX-License-Identifier: GPL-3.0-only
"""A closed Space pin keeps its cached home favicon without loading home."""
import base64
import ctypes
import io
import json
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen
import sys

from PIL import Image
from tests.arc_visual_smoke import print_window, windows
from tests.timed_archive_smoke import launched, wait_for

exe, scratch = map(Path, sys.argv[1:3])
image = io.BytesIO()
Image.new('RGB', (32, 32), (245, 25, 18)).save(image, format='PNG')
icon = image.getvalue()
requests = []

class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        requests.append(self.path)
        body = (icon if self.path.endswith('.png') else
                b'<title>Today</title><link rel="icon" href="data:,">' if self.path.endswith('-today') else
                b'<title>Pin favicon</title><link rel="icon" href="/icon.png">')
        self.send_response(200)
        self.send_header('Content-Type', 'image/png' if self.path.endswith('.png') else 'text/html')
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *_):
        pass

with tempfile.TemporaryDirectory(dir=scratch) as tmp, ThreadingHTTPServer(('127.0.0.1', 0), Site) as site:
    threading.Thread(target=site.serve_forever, daemon=True).start()
    root = Path(tmp)
    (root / 'Default').mkdir()
    home = f'http://127.0.0.1:{site.server_port}/home'
    current = home + '-current' if '--different-home' in sys.argv else home
    space = '01234567012345670123456701234567'
    fixture = {'version': 1, 'active': space, 'selected': 'pin',
               'spaces': [{'id': space, 'name': 'Test', 'color': -1, 'icon': ''}],
               'tabs': [{'kind': 'pin', 'space': space, 'home': home, 'url': current,
                         'source': 'pin', 'title': 'Pin favicon',
                         'favicon': {'png': base64.b64encode(icon).decode(), 'width': 32, 'height': 32}},
                        {'kind': 'today', 'space': space, 'url': home + '-today', 'source': 'today', 'title': 'Today'}]}
    (root / 'Browsr import.json').write_text(json.dumps(fixture))
    with launched(exe, root, importing=True, extra_args=['--force-device-scale-factor=1']) as pages:
        print('Waiting for imported pin', flush=True)
        wait_for(lambda: current in pages())
        def targets():
            port = int((root / 'DevToolsActivePort').read_text().splitlines()[0])
            with urlopen(f'http://127.0.0.1:{port}/json/list', timeout=3) as response:
                return port, json.load(response)
        def target_at(url):
            _, entries = targets()
            return next((p['id'] for p in entries if p['type'] == 'page' and p['url'] == url), None)
        target = wait_for(lambda: target_at(current))
        # The importer seeds the local favicon service asynchronously.
        time.sleep(3)
        before = requests.count('/home')
        port, _ = targets()
        with urlopen(f'http://127.0.0.1:{port}/json/close/{target}', timeout=5):
            pass
        print('Waiting for replacement pin', flush=True)
        wait_for(lambda: target_at(home) and target_at(home) != target)
        hwnd = wait_for(lambda: next((h for h, _ in windows(pages.browser_pid)), None))
        ctypes.windll.user32.ShowWindow(hwnd, 4)
        def favicon_visible():
            frame = print_window(hwnd)
            if not frame:
                return False
            area = frame.crop((0, 24, min(290, frame.width), min(300, frame.height)))
            return sum(1 for p in area.getdata() if max(abs(a-b) for a,b in zip(p, (245,25,18))) <= 10) >= 40
        print('Waiting for replacement favicon', flush=True)
        wait_for(favicon_visible, 15)
        assert requests.count('/home') == before, 'replacement must remain unloaded'
        print('PASS closed Space pin retains cached favicon without loading home')
    site.shutdown()
