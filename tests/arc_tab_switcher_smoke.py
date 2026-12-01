"""Exercise the Windows tab switcher and pinned-home action against loopback pages."""
import argparse
import base64
from contextlib import ExitStack, closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import threading
from PIL import Image

from tests.timed_archive_smoke import launched, wait_for


class Page(BaseHTTPRequestHandler):
    def handle(self):
        try:
            super().handle()
        except ConnectionResetError:
            # Closing an isolated fixture can reset a spare keep-alive socket.
            pass

    def do_GET(self):
        name = self.path.partition("?")[0].strip("/")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=UTF-8")
        self.end_headers()
        html = "<title>" + name + "</title>"
        if name == "AnchorHome":
            icon = io.BytesIO()
            Image.new("RGB", (32, 32), (253, 35, 142)).save(icon, format="PNG")
            encoded = base64.b64encode(icon.getvalue()).decode("ascii")
            html += f'<link rel="icon" href="data:image/png;base64,{encoded}">'
            html += '<a href="/AnchorAway">Navigate inside this pin</a>'
        self.wfile.write(html.encode())

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", 0), Page) as server, ExitStack() as cleanup:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cleanup.callback(server.shutdown)
        root = Path(tempfile.mkdtemp(prefix="browsr-tab-switcher-", dir=args.scratch))
        (root / "Default").mkdir()
        base = f"http://127.0.0.1:{server.server_port}/"
        # Seed actual visit history with the browser on a separate disposable profile.
        # Copying its closed database keeps that page out of both open tabs and Archive.
        seed = root / "visit-seed"
        seed.mkdir()
        visited = base + "PaletteVisitUnique"
        with launched(args.executable, seed, headless=True, extra_args=[visited]) as pages:
            wait_for(lambda: visited in pages())
        history_db = seed / "Default" / "History"
        with closing(sqlite3.connect(history_db)) as db:
            assert db.execute("select 1 from urls where url=? and visit_count>0", (visited,)).fetchone()
        shutil.copy2(history_db, root / "Default" / "History")
        bookmark_roots = {
            key: dict(id=str(index), name=key, type="folder", children=[])
            for index, key in enumerate(("bookmark_bar", "other", "synced"), 1)
        }
        bookmark_roots["bookmark_bar"]["children"].append(dict(
            id="4", type="url", name="PaletteSavedUnique", url=base + "PaletteSavedUnique"))
        (root / "Default" / "Bookmarks").write_text(
            json.dumps({"version": 1, "roots": bookmark_roots}), encoding="utf-8")
        space = "01234567012345670123456701234567"
        names = ["AnchorHome"] + [f"Recent{i}" for i in range(1, 9)]
        tabs = [dict(source=name, kind="pin" if i == 0 else "today", space=space, title=name,
                     url=base+name, home=base+name if i == 0 else "") for i, name in enumerate(names)]
        tabs[7]["url"] += "?cataloguecode"
        transfer = dict(version=1, spaces=[dict(id=space, source="fixture-space", name="QA", icon="", color=int.from_bytes(bytes((255, 52, 105, 60)), "big", signed=True))],
                        active=space, selected=names[0], tabs=tabs,
                        sidebar={}, hierarchy=dict(sections=[], items={}),
                        archive=[dict(source="archived-id", space="fixture-space", title="ArchivedFixture",
                                      url=base+"ArchivedFixture", reason="manual")])
        (root / "Browsr import.json").write_text(json.dumps(transfer), encoding="utf-8")
        proc = subprocess.Popen([str(args.executable), "--user-data-dir="+str(root),
                                 "--force-renderer-accessibility", "--no-first-run", "--no-default-browser-check",
                                 "--disable-background-mode", "--disable-background-networking",
                                 "--browsr-import-workspace", "--browsr-import-launcher", "about:blank"])
        try:
            result = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            str(Path(__file__).with_suffix(".ps1")), "-BrowserProcessId", str(proc.pid),
                            "-CommandCapture", str(root / "command-window.png")],
                           timeout=180, creationflags=subprocess.CREATE_NO_WINDOW, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            print(result.stdout, flush=True)
            result.check_returncode()
            if proc.wait(timeout=65) != 0:
                raise RuntimeError("The tab switcher fixture did not exit cleanly")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)


if __name__ == "__main__":
    main()
