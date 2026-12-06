"""Time a sidebar click through two animation frames in the destination page."""
import argparse
import ctypes
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from statistics import median
import subprocess
import tempfile
import threading
import time

from tests.arc_empty_space_visual import require_fixture_desktop
from tests.arc_import_no_selection import target_action, visible_surface
from tests.arc_restore_loading import prepare_restore_fixture
from tests.arc_visual_smoke import windows
from tests.timed_archive_smoke import launched, wait_for


def check(executable):
    require_fixture_desktop()
    user = ctypes.windll.user32
    user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    frames = {}
    condition = threading.Condition()

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/frame/page/"):
                with condition:
                    frames[self.path.removeprefix("/frame")] = time.perf_counter()
                    condition.notify_all()
                self.send_response(204)
                self.end_headers()
                return
            body = b"""<!doctype html><title>Space frame fixture</title><h1>Ready</h1>
                <script>function painted() {
                    if (!document.hidden) requestAnimationFrame(() => requestAnimationFrame(() => {
                        if (!document.hidden) fetch('/frame' + location.pathname, {cache:'no-store'});
                    }));
                } document.addEventListener('visibilitychange', painted); painted();</script>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Page) as server, tempfile.TemporaryDirectory() as tmp:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            profile = prepare_restore_fixture(Path(tmp), origin)
            with launched(executable, profile, importing=True,
                          extra_args=["--force-renderer-accessibility"]) as pages:
                wait_for(lambda: len(pages()) >= 63)
                hwnd = wait_for(lambda: next((h for h, title in windows(pages.browser_pid)
                                             if "Space frame fixture" in title), None))
                handle = wintypes.HWND(hwnd)
                user.ShowWindow(handle, 9)
                user.SetWindowPos(handle, None, 8, 8, 1920, 1080, 0x14)
                controls = json.loads(subprocess.check_output([
                    "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(Path(__file__).with_name("read_blank_space_controls.ps1")), str(hwnd)
                ], encoding="utf-8", timeout=30))
                points = []
                for name in ("Space 0", "Space 1"):
                    row = next(item for item in controls if item["name"] == name and
                               item["kind"] == "ControlType.Button")
                    p = wintypes.POINT(round(row["left"] + row["width"] / 2),
                                       round(row["top"] + row["height"] / 2))
                    assert user.ScreenToClient(handle, ctypes.byref(p))
                    points.append((p.y << 16) | (p.x & 0xffff))

                def click(index):
                    assert user.PostMessageW(handle, 0x201, 1, points[index])
                    assert user.PostMessageW(handle, 0x202, 0, points[index])

                # Give each Space an explicitly selected page before timing warm switches.
                for index in range(2):
                    click(index)
                    page = origin + f"/page/{14 + index}"
                    if index:
                        wait_for(lambda: visible_surface(profile, "chrome://new-tab-page/browsr-empty.html"))
                    target_action(profile, page, "activate")
                    wait_for(lambda: visible_surface(profile, page))
                samples = []
                for iteration in range(22):
                    index = iteration % 2
                    path = f"/page/{14 + index}"
                    with condition:
                        frames.pop(path, None)
                        start = time.perf_counter()
                        click(index)
                        assert condition.wait_for(lambda: path in frames, 5), path
                        elapsed = (frames[path] - start) * 1000
                    if iteration >= 2:
                        samples.append(elapsed)
                    time.sleep(.1)
                print(json.dumps({"tabs": 63, "switches": len(samples),
                                  "medianMs": round(median(samples), 2),
                                  "p90Ms": round(sorted(samples)[17], 2)}))
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    check(parser.parse_args().executable.resolve())
