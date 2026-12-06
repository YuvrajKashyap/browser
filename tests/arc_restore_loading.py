"""Measure Windows restore with seven Spaces and sixty-three local web tabs."""
import argparse
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import time
from urllib.request import urlopen

from tests.timed_archive_smoke import launched, wait_for
from tools.arc_transfer import prepare_profile


def measure(executable, baseline=False, trace_sidebar=False):
    hits = Counter()
    lock = threading.Lock()
    first_request = None
    selected_request = None

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            nonlocal first_request, selected_request
            if self.path.startswith("/page/"):
                with lock:
                    if first_request is None:
                        first_request = time.monotonic()
                    if self.path == "/page/0" and selected_request is None:
                        selected_request = time.monotonic()
                    hits[self.path] += 1
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b"<title>Workspace page</title><p>Restored locally</p>")

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Page) as server, tempfile.TemporaryDirectory() as tmp:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            root = Path(tmp)
            source = root / "arc"
            source.mkdir()
            origin = f"http://127.0.0.1:{server.server_port}"
            spaces, items = [], []
            items.extend(["favorites", {"childrenIds": [f"t{i}" for i in range(12)]}])
            for i in range(63):
                items.extend([f"t{i}", {"title": f"Page {i}", "data": {"tab": {"savedURL": f"{origin}/page/{i}"}}}])
            for index in range(7):
                pins = [f"t{i}" for i in range(12, 57) if i % 7 == index]
                today = [f"t{i}" for i in range(57, 63) if i % 7 == index]
                items.extend([f"pins{index}", {"childrenIds": pins}, f"today{index}", {"childrenIds": today}])
                spaces.extend([f"s{index}", {"title": f"Space {index}", "containerIDs": [
                    "pinned", f"pins{index}", "unpinned", f"today{index}"]}])
            (source / "StorableSidebar.json").write_text(json.dumps({"sidebar": {"containers": [
                {"spaces": spaces, "items": items, "topAppsContainerIDs": [None, "favorites"]}]}}))
            (source / "StorableWindows.json").write_text(json.dumps({"windows": [{"id":"w",
                "focusedSpaceID":"s0","contents":{"splitViewState":{"focusedContentID":"p","windowContentIDs":["p"]},
                "windowContentSidebarItemMap":{"keysToValues":["p","t0"]}}}]}))
            profile = root / "workspace"
            transfer = prepare_profile(source, profile, None)
            assert len(transfer["tabs"]) == 63 and transfer["selected"] == "t0"
            for phase in ("import", "restart"):
                with lock:
                    hits.clear()
                    first_request = None
                    selected_request = None
                trace = root / f"sidebar-{phase}.json"
                flags = (["--trace-startup=toplevel", "--trace-startup-format=json",
                          "--trace-startup-duration=7", "--trace-startup-file=" + str(trace)]
                         if trace_sidebar else [])
                started = time.monotonic()
                with launched(executable, profile, importing=phase=="import", headless=True, extra_args=flags) as pages:
                    wait_for(lambda: len(hits))
                    wait_for(pages)
                    time.sleep(8)
                    with lock:
                        first = round(1000 * (first_request - started))
                        selected_ms = (round(1000 * (selected_request - started))
                                       if selected_request is not None else None)
                        loaded = len(hits)
                        saved_pins = sum(int(url.split("/")[-1]) < 57 for url in hits)
                    print(json.dumps({"phase": phase, "firstRequestMs": first,
                                      "selectedPageRequestMs": selected_ms,
                                      "requestedPages": loaded, "requestedSavedPins": saved_pins,
                                      "workspaceTabs": 63}), flush=True)
                    if not baseline:
                        assert saved_pins <= 1, "Inactive saved pins fetched during restore"
                        port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
                        endpoint = f"http://127.0.0.1:{port}/json"
                        with urlopen(endpoint + "/list", timeout=3) as response:
                            targets = json.load(response)
                        with lock:
                            unopened = next((i for i in range(12) if not hits[f"/page/{i}"]), None)
                        assert unopened is not None, "No sleeping Favorite available"
                        page = f"/page/{unopened}"
                        target = next(t for t in targets if t["url"] == origin + page)
                        with urlopen(endpoint + "/activate/" + target["id"], timeout=3) as response:
                            response.read()
                        wait_for(lambda: hits[page])
                        # Start the next launch on the same selected page as the baseline.
                        original = next(t for t in targets if t["url"] == origin + "/page/0")
                        with urlopen(endpoint + "/activate/" + original["id"], timeout=3) as response:
                            response.read()
                if trace_sidebar:
                    events = json.loads(trace.read_bytes())["traceEvents"]
                    scans = [event["dur"] for event in events if event["ph"] == "X" and
                             event.get("args", {}).get("src_file", "").endswith("space_tab_visibility_controller.cc") and
                             event["args"].get("src_func") == "OnTabStripModelChanged"]
                    assert scans, "Expected a recorded deferred sidebar visibility update"
                    print(json.dumps({"phase": phase, "deferredSidebarScans": len(scans),
                                      "totalScanMs": round(sum(scans) / 1000, 2)}), flush=True)
                    if not baseline:
                        assert len(scans) <= 4, "Tab insertion scheduled redundant full-sidebar scans"
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--trace-sidebar", action="store_true",
                        help="Count deferred sidebar scans during bulk import and session restore")
    args = parser.parse_args()
    measure(args.executable, args.baseline, args.trace_sidebar)
