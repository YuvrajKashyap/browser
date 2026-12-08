"""Exercise only synthetic loopback cookies in disposable profiles."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from contextlib import ExitStack
from unittest.mock import patch
from tools.arc_migrate import preview, stage


def run(exe):
    seen = []
    class Site(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            if self.path == "/seed":
                for name in ("first", "second"):
                    self.send_header("Set-Cookie", f"{name}=fixture; HttpOnly; SameSite=Lax; Max-Age=3600; Path=/")
                self.send_header("Set-Cookie", "temporary=fixture; Path=/")
            elif self.path == "/check":
                seen.append(set(self.headers.get("Cookie", "").split("; ")))
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<title>Fixture</title>")

    with tempfile.TemporaryDirectory() as temp, ThreadingHTTPServer(("127.0.0.1", 0), Site) as server, ExitStack() as stack:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)

        def visit(root, route):
            proc = subprocess.Popen([exe, "--user-data-dir="+str(root), "--no-first-run",
                                     "--disable-background-networking", "--no-default-browser-check",
                                     f"http://127.0.0.1:{server.server_port}/{route}"])
            try:
                subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                                f"$p=Get-Process -Id {proc.pid}; $p.WaitForInputIdle(30000)|Out-Null;"
                                "Start-Sleep 8; $p.Refresh(); if(!$p.CloseMainWindow()){exit 1}"],
                               check=True, timeout=45)
                assert proc.wait(timeout=30) == 0
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
        local = Path(temp).resolve()
        arc = local / "Packages/TheBrowserCompany.Arc_ttt1ap7aakyb4/LocalCache/Local/Arc"
        arc.mkdir(parents=True)
        (arc/"StorableSidebar.json").write_text(json.dumps({"sidebar":{"containers":[{"spaces":[
            "one", {"title":"First","profile":{"default":{}}}]}]}}))
        visit(arc/"User Data", "seed")
        scratch = local / "scratch"
        scratch.mkdir()
        with patch.dict(os.environ, LOCALAPPDATA=str(local)):
            frozen = preview(arc, scratch)
            dest = local/"Browsr/Workspaces/test"
            dest.parent.mkdir(parents=True)
            [profile] = stage(frozen, dest, [1], sites=True)
            print(json.loads((dest/"Import summary.json").read_bytes())["profiles"][0]["site_cookies"])
            [clean] = stage(frozen, local/"clean", [1])
        for root in (profile, profile, clean):
            visit(root, "check")
        expected = {"first=fixture", "second=fixture"}
        assert seen == [expected, expected, {""}], "Cookie persistence or isolation failed"
        print("PASS two persistent HttpOnly cookies on launch and restart, no session cookie, clean default")



if __name__ == "__main__":
    run(sys.argv[1])
