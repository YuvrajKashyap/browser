"""Round-trip a used native workspace into a fresh Windows browser profile."""
import argparse
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from urllib.request import Request, urlopen

from tests.arc_folders_smoke import source_fixture
from tools.arc_transfer import prepare_profile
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


def interrupted_session(executable, profile, origin, expected):
    """Interrupt only a new, test-owned process after its new tab is journaled."""
    port_file = profile / "DevToolsActivePort"
    port_file.unlink(missing_ok=True)
    process = subprocess.Popen([
        str(executable), "--user-data-dir=" + str(profile), "--headless",
        "--restore-last-session", "--remote-debugging-port=0", "--no-first-run",
        "--no-default-browser-check", "--disable-background-networking",
        "--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1",
    ])
    added = origin + "/interrupted-session"
    try:
        port = wait_for(lambda: next(iter(port_file.read_text().splitlines()), None))
        base = f"http://127.0.0.1:{port}/json/"
        def restored():
            with urlopen(base + "list", timeout=3) as response:
                return Counter(page["url"] for page in json.load(response)
                               if page["url"].startswith(origin)) == expected
        wait_for(restored)
        with urlopen(Request(base + "new?" + added, method="PUT"), timeout=5) as response:
            assert json.load(response)["type"] == "page"
        def navigated():
            with urlopen(base + "list", timeout=3) as response:
                return any(page["url"] == added for page in json.load(response))
        wait_for(navigated)
        # Windows locks live journals. Let the normal delayed save run and
        # verify the new page by reopening the actual interrupted profile.
        time.sleep(8)
    finally:
        process.kill()
        process.wait(timeout=30)
    with launched(executable, profile, headless=True) as pages:
        wait_for(lambda: Counter(url for url in pages() if url.startswith(origin))
                 == expected + Counter([added]))
    print("PASS the interrupted test browser restored its journaled new tab and original tabs")


def check(executable, scratch):
    with tempfile.TemporaryDirectory(dir=scratch) as temp, ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            root = Path(temp)
            source = root / "initial"
            arc = root / "arc"
            arc.mkdir()
            restored = root / "recovered"
            backup = root / "workspace.zip"
            origin = f"http://127.0.0.1:{server.server_port}"
            (arc / "StorableSidebar.json").write_text(json.dumps(source_fixture(origin)))
            prepare_profile(arc, source, None)
            migration = source / "Browsr import.json"
            document = json.loads(migration.read_bytes())
            document["archive"] = [dict(source="archived", url=origin + "/archived", title="Archived")]
            migration.write_text(json.dumps(document))
            urls = Counter(tab["url"] for tab in document["tabs"])
            for profile in (source, restored):
                if profile == restored:
                    prefs = source / "Default/Preferences"
                    state = json.loads(prefs.read_bytes())
                    catalogs = state["browsr"]
                    assert catalogs["pins"]["catalog"]
                    sidebar = catalogs["sidebar"]
                    assert "ResearchFolder" in json.dumps(sidebar["folder_rows"])
                    # Set non-default values in the closed fixture to catch omissions
                    # that would otherwise be masked by fresh-profile defaults.
                    sidebar["folder_expanded"] = {"parent": False, "nested": True}
                    catalogs["archive"] = {"inactive_hours": 168}
                    prefs.write_text(json.dumps(state))
                    files = export_workspace(source, backup)
                    assert restore_workspace(backup, restored) == files
                    recovered = json.loads((restored / "Default/Preferences").read_bytes())["browsr"]
                    for family in ("pins", "sidebar", "archive"):
                        assert recovered[family] == catalogs[family], family
                    assert (restored / "Default/Bookmarks").read_bytes() == (source / "Default/Bookmarks").read_bytes()
                with launched(executable, profile, importing=profile == source, headless=True) as pages:
                    wait_for(lambda: Counter(url for url in pages() if url.startswith(origin)) == urls)
                    if profile == source:
                        wait_for(lambda: "Opened the expected number" in (source / "Browsr import result.txt").read_text())
                if profile == source:
                    assert (source / "Default/Bookmarks").exists(), (
                        "Clean shutdown did not persist the imported Archive. "
                        + (source / "Browsr import result.txt").read_text())
            assert (restored / "Default/Bookmarks").read_bytes().count(b'"browsr.arc.source": "archived"') == 1
            interrupted_session(executable, restored, origin, urls)
            print("PASS ordered pin catalog, folder rows and expansion, archive interval, bookmarks, and native pin/Today sessions survived portable recovery")
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    check(args.executable, args.scratch)
