"""Exercise the Windows tab switcher and pinned-home action against loopback pages."""
import argparse
import base64
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import subprocess
import tempfile
import threading
from PIL import Image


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
        space = "01234567012345670123456701234567"
        names = ["AnchorHome"] + [f"Recent{i}" for i in range(1, 9)]
        tabs = [dict(source=name, kind="pin" if i == 0 else "today", space=space, title=name,
                     url=base+name, home=base+name if i == 0 else "") for i, name in enumerate(names)]
        tabs[7]["url"] += "?cataloguecode"
        transfer = dict(version=1, spaces=[dict(id=space, source="fixture-space", name="QA", icon="", color=-1)],
                        active=space, selected=names[0], tabs=tabs,
                        sidebar={}, hierarchy=dict(sections=[], items={}),
                        archive=[dict(source="archived-id", space="fixture-space", title="ArchivedFixture",
                                      url=base+"ArchivedFixture", reason="manual")])
        (root / "Browsr import.json").write_text(json.dumps(transfer), encoding="utf-8")
        proc = subprocess.Popen([str(args.executable), "--user-data-dir="+str(root),
                                 "--force-renderer-accessibility", "--no-first-run", "--no-default-browser-check",
                                 "--browsr-import-workspace", "--browsr-import-launcher", "about:blank"])
        try:
            result = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            str(Path(__file__).with_suffix(".ps1")), "-BrowserProcessId", str(proc.pid),
                            "-CommandCapture", str(root / "command-window.png")],
                           timeout=120, creationflags=subprocess.CREATE_NO_WINDOW, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            print(result.stdout, flush=True)
            result.check_returncode()
            proc.wait(timeout=20)
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)


if __name__ == "__main__":
    main()
