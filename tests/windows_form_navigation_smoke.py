# SPDX-License-Identifier: GPL-3.0-only
"""Verify native date/time/number fields across navigation, history and shutdown."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
from urllib.parse import quote
from urllib.request import Request, urlopen

from tests.timed_archive_smoke import launched, wait_for


def check(executable, scratch):
    finished = threading.Event()
    stages = []
    class Page(SimpleHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/verified/"):
                self.send_response(204)
                self.end_headers()
                stages.append(self.path)
                if self.path == "/verified/returned":
                    finished.set()
                return
            super().do_GET()

        def log_message(self, *args):
            pass

    with tempfile.TemporaryDirectory(dir=scratch) as working:
        files = Path(working) / "site"
        files.mkdir()
        markup = """<!doctype html><html lang="fr"><meta charset="utf-8">
          <input type=date value=2026-12-02><input type=time value=09:30>
          <input type=number value=-3.5><script>
          onpageshow = async () => {
            const [d,t,n] = document.querySelectorAll('input');
            if (d.getBoundingClientRect().width === 0 || d.valueAsDate?.getUTCDate() !== 2 ||
                t.valueAsNumber !== 34200000 || n.valueAsNumber !== -3.5) return;
            await fetch('/verified' + location.pathname);
            if (location.pathname === '/details.html') history.back();
            else if (sessionStorage.visited) fetch('/verified/returned');
            else { sessionStorage.visited = '1'; location.href = '/details.html'; }
          };
          </script>"""
        for page in ("start.html", "details.html"):
            (files / page).write_text(markup)
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(Page, directory=files)) as site:
            worker = threading.Thread(target=site.serve_forever, daemon=True)
            worker.start()
            try:
                url = f"http://127.0.0.1:{site.server_port}/start.html"
                for run in range(3):
                    finished.clear()
                    stages.clear()
                    profile = Path(working) / f"profile-{run}"
                    profile.mkdir()
                    log = profile / "browser.log"
                    with launched(executable, profile, headless=True,
                                  extra_args=["--enable-logging", "--log-file=" + str(log)]) as pages:
                        wait_for(pages)
                        port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
                        request = Request(f"http://127.0.0.1:{port}/json/new?{quote(url, safe='')}", method="PUT")
                        with urlopen(request, timeout=10):
                            pass
                        assert finished.wait(20), f"Form controls did not survive navigation and Back: {stages}"
                        assert url in pages()
                    assert "FATAL:" not in log.read_text(errors="replace"), "Fatal during page use or shutdown"
                    assert not any((profile / "Crashpad").rglob("*.dmp")), "Crash report in the isolated profile"
            finally:
                site.shutdown()
                worker.join()
    print("PASS date, time and number controls, Back, and native shutdown in three independent sessions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    check(args.executable, args.scratch)
