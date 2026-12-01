# SPDX-License-Identifier: GPL-3.0-only
"""Dispatch a loopback URL using the actual registered command in a temporary hive."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import uuid
import winreg

from tests.timed_archive_smoke import launched, wait_for
from tools.windows_browser_registration import browser_registration, URL_CLASS


def check(exe, scratch):
    route = "/external%20link?q=%22two%20words%22&item=--notes%3Done%26two"
    seen = threading.Event()
    received = []
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<title>External URL fixture</title>")
            if self.path == route:
                seen.set()
        def log_message(self, *args):
            pass

    with tempfile.TemporaryDirectory(dir=scratch, prefix="browsr-external-") as tmp, \
            ThreadingHTTPServer(("127.0.0.1", 0), Page) as site:
        thread = threading.Thread(target=site.serve_forever, daemon=True)
        thread.start()
        profile = Path(tmp) / "Selected Workspace"
        profile.mkdir()
        url = f"http://127.0.0.1:{site.server_port}{route}#details"
        key_path = r"Software\BrowsrDispatchTest-" + uuid.uuid4().hex
        try:
            # Headless Chromium explicitly discards second-process URL launches.
            # Use a separate regular browser with a disposable, minimized window.
            with launched(exe, profile) as pages:
                wait_for(lambda: bool(pages()))
                try:
                    # Forced rollback removes only the registration that this
                    # test created beneath its own temporary root.
                    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as root:
                        with browser_registration(exe, profile, root=root):
                            with winreg.OpenKey(root, URL_CLASS + r"\shell\open\command") as key:
                                template = winreg.QueryValueEx(key, "")[0]
                            command = template.removesuffix("%1") + url
                            forwarded = subprocess.run(command, executable=str(exe), timeout=30)
                            if forwarded.returncode not in (0, 21):  # NORMAL_EXIT_PROCESS_NOTIFIED
                                forwarded.check_returncode()
                            assert seen.wait(12), (received, pages())
                            wait_for(lambda: url in pages())
                            time.sleep(1)  # Let navigation and the singleton forwarding process settle.
                            raise RollbackFixture()
                except RollbackFixture:
                    pass
            print("PASS the shell handler forwarded the entire URL into the selected running workspace.")
        finally:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)
            site.shutdown()
            thread.join(timeout=4)


class RollbackFixture(Exception):
    pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    check(args.executable.resolve(), args.scratch)
