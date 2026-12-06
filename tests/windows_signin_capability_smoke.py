# SPDX-License-Identifier: GPL-3.0-only
"""Exercise a sign-in page's passkey discovery without signing in or accessing a credential."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
from contextlib import contextmanager
from urllib.parse import quote
from urllib.request import Request, urlopen

from tests.timed_archive_smoke import launched, wait_for


@contextmanager
def sign_in_profile(scratch):
    directory = tempfile.TemporaryDirectory(dir=scratch)
    try:
        yield Path(directory.name)
    finally:
        # Crashpad can hold the log briefly after the main Windows process exits.
        deadline = time.monotonic() + 45
        while True:
            try:
                directory.cleanup()
                break
            except PermissionError as error:
                if error.winerror != 32 or time.monotonic() >= deadline:
                    raise
                time.sleep(.25)


def check(executable, scratch):
    result = []
    class SigninPage(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"""<!doctype html><title>Passkey capability check</title>
              <form><input autocomplete="username webauthn"></form>
              <script>(async () => {
                const platform = await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
                const conditional = await PublicKeyCredential.isConditionalMediationAvailable();
                await fetch('/result', {method:'POST', body:JSON.stringify([platform,conditional])});
              })()</script>""")

        def do_POST(self):
            data = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/result":
                result.append(json.loads(data))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    with sign_in_profile(scratch) as profile, ThreadingHTTPServer(("127.0.0.1", 0), SigninPage) as site:
        worker = threading.Thread(target=site.serve_forever, daemon=True)
        worker.start()
        try:
            log = profile / "chrome.log"
            with launched(executable, profile, headless=True, extra_args=["--enable-logging", "--log-file=" + str(log)]) as pages:
                wait_for(pages)
                port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
                address = f"http://127.0.0.1:{site.server_port}/signin"
                request = Request(f"http://127.0.0.1:{port}/json/new?{quote(address, safe='')}", method="PUT")
                with urlopen(request, timeout=10):
                    pass
                wait_for(lambda: result)
                assert len(result[0]) == 2 and all(type(value) is bool for value in result[0])
                assert address in pages()
            assert "FATAL:" not in log.read_text(errors="replace")
            assert not any((profile / "Crashpad").rglob("*.dmp"))
        finally:
            site.shutdown()
            worker.join()
    print("PASS normal Windows passkey capability queries completed and the browser closed cleanly")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    check(args.executable, args.scratch)
