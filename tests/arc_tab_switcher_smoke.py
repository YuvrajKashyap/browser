"""Exercise the Windows tab switcher and pinned-home action against loopback pages."""
import argparse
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
import time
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
        if name == "anchor.png":
            # Force the initially empty icon to arrive after palette creation.
            deadline = time.monotonic() + 30
            while not self.server.palette_open.exists() and time.monotonic() < deadline:
                time.sleep(.05)
            icon = io.BytesIO()
            Image.new("RGB", (32, 32), (253, 35, 142)).save(icon, format="PNG")
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.end_headers()
            self.wfile.write(icon.getvalue())
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=UTF-8")
        self.end_headers()
        html = "<title>" + name + "</title>"
        if name == "AnchorHome":
            html += '<link rel="icon" href="/anchor.png">'
            html += '<a href="/AnchorAway">Navigate inside this pin</a>'
        self.wfile.write(html.encode())

    def log_message(self, *args):
        pass


def seed_visit(executable, root, base):
            # Seed actual visit history with the browser on a separate disposable profile.
            # Copying its closed database keeps that page out of both open tabs and Archive.
            seed = root / "visit-seed"
            seed.mkdir()
            visited = base + "PaletteVisitUnique"
            with launched(executable, seed, headless=True, extra_args=[visited]) as pages:
                wait_for(lambda: visited in pages())
                # A DevTools target URL can appear before navigation has committed.
                # Wait for the actual fixture document, then close cleanly so its
                # history backend flushes before the database is copied.
                port = int((seed / "DevToolsActivePort").read_text().splitlines()[0])
                script = r"""
    const base = process.argv[1], expected = process.argv[2];
    (async () => {
      const deadline = Date.now() + 25000;
      while (Date.now() < deadline) {
        const tabs = await (await fetch(base + '/json/list')).json();
        const tab = tabs.find(t => t.type === 'page' && t.url === expected);
        if (tab) {
          const ready = await new Promise((resolve, reject) => {
            const ws = new WebSocket(tab.webSocketDebuggerUrl);
            ws.onerror = reject;
            ws.onopen = () => ws.send(JSON.stringify({id:1,method:'Runtime.evaluate',params:{expression:"document.readyState === 'complete' && document.title === 'PaletteVisitUnique'",returnByValue:true}}));
            ws.onmessage = e => { const msg = JSON.parse(e.data); if (msg.id === 1) { resolve(msg.result?.result?.value === true); ws.close(); } };
          });
          if (ready) return;
        }
        await new Promise(r => setTimeout(r, 100));
      }
      throw new Error('History fixture document did not finish loading');
    })().catch(e => { console.error(e); process.exitCode = 1; });
    """
                subprocess.run(["node", "-e", script, f"http://127.0.0.1:{port}", visited],
                               timeout=30, check=True)
            history_db = seed / "Default" / "History"
            with closing(sqlite3.connect(history_db)) as db:
                assert db.execute("select 1 from urls where url=? and visit_count>0", (visited,)).fetchone()
            shutil.copy2(history_db, root / "Default" / "History")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--private-mru", action="store_true", help="Run only native held-key MRU checks on a private desktop")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", 0), Page) as server, ExitStack() as cleanup:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cleanup.callback(server.shutdown)
        root = Path(tempfile.mkdtemp(prefix="browsr-tab-switcher-", dir=args.scratch))
        server.palette_open = root / "palette-open"
        if args.private_mru:
            server.palette_open.touch()
        (root / "Default").mkdir()
        base = f"http://127.0.0.1:{server.server_port}/"
        if not args.private_mru:
            seed_visit(args.executable, root, base)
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
                                 *(["--enable-features=NetworkServiceInProcess2"] if args.private_mru else []),
                                 "--force-renderer-accessibility", "--no-first-run", "--no-default-browser-check",
                                 "--disable-features=CalculateNativeWinOcclusion",
                                 "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
                                 "--disable-background-mode", "--disable-background-networking",
                                 "--browsr-import-workspace", "--browsr-import-launcher", "about:blank"])
        try:
            result = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            str(Path(__file__).with_suffix(".ps1")), "-BrowserProcessId", str(proc.pid),
                            "-CommandCapture", str(root / "command-window.png"),
                            *(["-PrivateMru"] if args.private_mru else [])],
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
