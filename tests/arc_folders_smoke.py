# SPDX-License-Identifier: GPL-3.0-only
"""Exercise imported, live Windows sidebar folders in a throwaway Browsr."""
import argparse
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit

from tools.arc_transfer import prepare_profile


def source_fixture(base):
    def tab(title):
        return {"title": title, "data": {"tab": {"savedURL": base + "/" + title}}}

    def folder(title, *children):
        return {"title": title, "data": {"list": {}}, "childrenIds": list(children)}

    items = {
        "pins": {"childrenIds": ["first", "parent", "empty"]},
        "first": tab("FirstPin"), "parent": folder("ResearchFolder", "nested"),
        "nested": folder("NestedFolder", "inside"), "inside": tab("NestedPin"),
        "empty": folder("EmptyFolder"), "today": {"childrenIds": ["current"]},
        "current": folder("TodayFolder", "ordinary"), "ordinary": tab("TodayEntry"),
    }
    return {"sidebar": {"containers": [{
        "spaces": ["s", {"title": "Workspace", "containerIDs": ["pinned", "pins", "unpinned", "today"]}],
        "items": [v for pair in items.items() for v in pair],
    }]}}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        title = urlsplit(self.path).path.lstrip("/")
        body = ("<title>" + title + "</title>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, ExitStack() as cleanup:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cleanup.callback(server.shutdown)
        root = Path(tempfile.mkdtemp(prefix="browsr-folders-", dir=args.scratch))
        source, profile = root / "source", root / "profile"
        source.mkdir()
        data = source_fixture(f"http://127.0.0.1:{server.server_port}")
        (source / "StorableSidebar.json").write_text(json.dumps(data), encoding="utf-8")
        prepare_profile(source, profile, None)
        for mode, flags in (("Import", ["--browsr-import-workspace", "--browsr-import-launcher", "about:blank"]),
                            ("Restore", ["--restore-last-session"])):
            process = subprocess.Popen([str(args.executable), "--user-data-dir=" + str(profile),
                                        "--remote-debugging-port=0", "--force-renderer-accessibility", "--no-first-run",
                                          "--disable-features=CalculateNativeWinOcclusion", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
                                        "--disable-background-mode", "--no-default-browser-check", *flags])
            try:
                subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                "-File", str(Path(__file__).with_suffix(".ps1")),
                                "-BrowserProcessId", str(process.pid), "-Phase", mode, "-Profile", str(profile),
                                "-NewTabUrl", f"http://127.0.0.1:{server.server_port}/NativeToday"], check=True, timeout=100)
                if process.wait(timeout=65) != 0:
                    raise RuntimeError(f"Folder fixture did not exit cleanly after {mode}")
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)
    print("PASS nested pin and Today rows, empty folder, sibling order, collapse across restart")


if __name__ == "__main__":
    main()
