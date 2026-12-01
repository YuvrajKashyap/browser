"""Test timed archive after restart, with real Windows Chromium sessions in a new temporary profile."""
import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import threading
import time
from urllib.request import urlopen



def wait_for(test, seconds=35):
    end = time.monotonic() + seconds
    last = None
    while time.monotonic() < end:
        try:
            value = test()
            if value:
                return value
        except (OSError, ValueError) as error:
            last = error
        time.sleep(.25)
    raise AssertionError(f"Timed out waiting for {test.__name__}") from last


@contextmanager
def launched(exe, root, importing=False, headless=False, extra_args=()):
    args = [str(exe), "--user-data-dir=" + str(root), "--remote-debugging-port=0",
            "--no-first-run", "--no-default-browser-check", "--disable-background-mode", "--disable-background-networking",
            "--disable-component-update", "--no-proxy-server",
            "--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1"]
    args.extend(extra_args)
    if headless:
        args.append("--headless")
    if importing:
        args.extend(["--browsr-import-workspace", "--browsr-import-launcher", "about:blank"])
    else:
        args.append("--restore-last-session")
    si = subprocess.STARTUPINFO()
    si.dwFlags = subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 7
    process = subprocess.Popen(args, startupinfo=si)
    try:
        def pages():
            port = int((root / "DevToolsActivePort").read_text().splitlines()[0])
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
                return [p["url"] for p in json.load(response) if p["type"] == "page"]
        pages.browser_pid = process.pid
        yield pages
    finally:
        try:
            port, endpoint = (root / "DevToolsActivePort").read_text().splitlines()[:2]
            subprocess.run(["node", "-e",
                "let sent=false; const ws=new WebSocket(process.argv[1]); "
                "ws.onopen=()=>{sent=true;ws.send(JSON.stringify({id:1,method:'Browser.close'}));}; "
                "ws.onerror=()=>{if(!sent)process.exitCode=1;};",
                "ws://127.0.0.1:" + port + endpoint], timeout=12, check=True)
            if process.wait(timeout=65) != 0:
                raise RuntimeError("The synthetic browser session did not exit cleanly")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def aged_session(data, addresses, ages):
    """Age last-active and end-of-visit fields exclusively in a fresh synthetic session."""
    if data[:8] != b"SNSS" + struct.pack("<I", 3):
        raise ValueError("Expected Chromium plain version-3 session from disposable fixture")
    ids = {}
    commands = []
    offset = 8
    while offset < len(data):
        length, kind = struct.unpack_from("<HB", data, offset)
        stop = offset + 2 + length
        if not length or stop > len(data):
            raise ValueError("Invalid fixture session length")
        payload = data[offset + 3:stop]
        commands.append((kind, payload))
        if kind == 6 and len(payload) >= 8:  # CreateUpdateTabNavigationCommand
            for route, address in addresses.items():
                if address.encode() in payload:
                    ids[route] = struct.unpack_from("<i", payload, 4)[0]
        offset = stop
    if set(ids) != set(ages) or len(set(ids.values())) != len(ids):
        return None
    def command(kind, payload):
        return struct.pack("<HB", 1 + len(payload), kind) + payload
    def string(value):
        return struct.pack("<i", len(value)) + value + bytes(-len(value) % 4)
    # Age the original snapshot records themselves. Replaying an appended
    # update is insufficient for a session recovered at its initial marker.
    timings = {tab_id: int((time.time() - ages[route] * 3600) * 1000)
               for route, tab_id in ids.items()}
    def last_active(tab_id):
        return struct.pack("<i4xq", tab_id, (timings[tab_id] + 11644473600000) * 1000)
    def seen(tab_id):
        fields = struct.pack("<i", tab_id) + string(b"browsr.archive.last_seen_ms") + string(str(timings[tab_id]).encode())
        return struct.pack("<I", len(fields)) + fields
    result = bytearray(data[:8])
    for kind, payload in commands:
        if kind == 21 and len(payload) == 16:
            tab_id = struct.unpack_from("<i", payload)[0]
            if tab_id in timings:
                payload = last_active(tab_id)
        if kind == 33 and b"browsr.archive.last_seen_ms" in payload:
            tab_id = struct.unpack_from("<i", payload, 4)[0]
            if tab_id in timings:
                payload = seen(tab_id)
        if kind == 255:
            for tab_id in timings:
                result.extend(command(21, last_active(tab_id)))
                result.extend(command(33, seen(tab_id)))
        result.extend(command(kind, payload))
    return bytes(result)


def run(exe, scratch, fixture_only, headless=False):
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            try:
                self.wfile.write(b"<title>Timed archive fixture</title>")
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                pass  # A discarded background page may cancel its initial request.
        def log_message(self, *args):
            pass
    with tempfile.TemporaryDirectory(prefix="browsr-timed-test-", dir=scratch) as tmp:
        root = Path(tmp)
        profile = root / "Default"
        profile.mkdir()
        with ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                addresses = {k: f"http://127.0.0.1:{server.server_port}/{k}" for k in
                             ("expired", "recent", "pinned", "selected")}
                space = "01234567012345670123456701234567"
                tabs = [dict(source=k, space=space, kind="pin" if k == "pinned" else "today",
                             url=v, home=v if k == "pinned" else "", title=k) for k, v in addresses.items()]
                (profile / "Preferences").write_text(json.dumps({"session": {"restore_on_startup": 1}}))
                (root / "Browsr import.json").write_text(json.dumps({"version": 1, "active": space,
                    "selected": "selected", "spaces": [{"id": space, "name": "Work", "color": -1, "icon": ""}],
                    "tabs": tabs}))
                with launched(exe, root, importing=True, headless=headless) as pages:
                    wait_for(lambda: set(addresses.values()) <= set(pages()))
                    def catalog_saved():
                        prefs = json.loads((profile / "Preferences").read_bytes())
                        return "arc:pinned" in prefs.get("browsr", {}).get("pins", {}).get("catalog", {}).get("order", [])
                    wait_for(catalog_saved, 45)
                changed = 0
                for session in (profile / "Sessions").glob("Session_*"):
                    altered = aged_session(session.read_bytes(), addresses,
                                           {"expired": 13, "recent": 1, "pinned": 13, "selected": 13})
                    if altered:
                        session.write_bytes(altered)
                        changed += 1
                assert changed > 0, "Did not locate the four distinct synthetic session IDs"
                if fixture_only:
                    print("PASS all synthetic timestamps encoded against actual saved Chromium navigation IDs")
                    return
                # The current Chromium rollout can prefer its encrypted copy
                # over the editable fixture snapshot. Retain the unaged copy
                # separately so restart actually exercises the injected ages.
                encrypted = profile / "Sessions_Encrypted"
                if encrypted.exists():
                    encrypted.rename(root / "original-encrypted-fixture-session")
                with launched(exe, root, headless=headless) as pages:
                    expected = sorted(address for key, address in addresses.items() if key != "expired")
                    observed = []
                    def expired_only():
                        observed[:] = sorted(pages())
                        return observed == expected
                    try:
                        wait_for(expired_only, 105)
                    except AssertionError as error:
                        raise AssertionError(f"Expected {expected}, observed {observed}") from error
                    def persisted():
                        data = json.loads((profile / "Bookmarks").read_bytes())
                        stack = list(data["roots"].values())
                        matches = []
                        while stack:
                            node = stack.pop()
                            stack.extend(node.get("children", []))
                            meta = node.get("meta_info", {})
                            if node.get("url") in addresses.values() and "browsr.arc.archive" in meta:
                                matches.append((node["url"], json.loads(meta["browsr.arc.archive"])["reason"]))
                        return matches == [(addresses["expired"], "auto")]
                    wait_for(persisted)
                print("PASS restart archived exactly one expired Today tab, protected recent/pinned/selected tabs, recorded one timed event")
            finally:
                server.shutdown()
                worker.join(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--fixture-only", action="store_true")
    parser.add_argument("--headless", action="store_true", help="Avoid taking desktop focus")
    args = parser.parse_args()
    run(args.executable.resolve(), args.scratch, args.fixture_only, args.headless)
