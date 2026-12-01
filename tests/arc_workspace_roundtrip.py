"""Round-trip a used native workspace into a fresh Windows browser profile."""
import argparse
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading

from tests.timed_archive_smoke import launched, wait_for
from tools.browsr_workspace import export_workspace, restore_workspace


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<title>Browsr recovery fixture</title>")

    def log_message(self, *_):
        pass


def check(executable, scratch):
    with tempfile.TemporaryDirectory(dir=scratch) as temp, ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            root = Path(temp)
            source = root / "initial"
            source.mkdir()
            restored = root / "recovered"
            backup = root / "workspace.zip"
            space = "01234567012345670123456701234567"
            origin = f"http://127.0.0.1:{server.server_port}"
            tabs = [dict(kind=kind, source=kind, title=kind, space=space,
                         url=origin + "/" + kind, home=origin + "/" + kind)
                    for kind in ("pin", "today")]
            (source / "Browsr import.json").write_text(json.dumps(dict(
                version=1, selected="pin", active=space, tabs=tabs,
                hierarchy={"sections": [], "items": {}},
                spaces=[dict(id=space, name="Recovered", color=-1, icon="")],
                archive=[dict(source="archived", url=origin + "/archived", title="Archived")])))
            urls = Counter(tab["url"] for tab in tabs)
            for profile in (source, restored):
                if profile == restored:
                    files = export_workspace(source, backup)
                    assert restore_workspace(backup, restored) == files
                with launched(executable, profile, importing=profile == source, headless=True) as pages:
                    wait_for(lambda: Counter(url for url in pages() if url.startswith(origin)) == urls)
                    if profile == source:
                        wait_for(lambda: "Opened the expected number" in (source / "Browsr import result.txt").read_text())
                        wait_for(lambda: (source / "Default/Bookmarks").exists())
            assert (restored / "Default/Bookmarks").read_bytes().count(b'"browsr.arc.source": "archived"') == 1
            print("PASS native pin, Today tab and archived entry survived portable export, restore and relaunch")
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    check(args.executable, args.scratch)
