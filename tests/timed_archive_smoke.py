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


def run(exe, scratch, fixture_only, headless=False, hours=12, background_video=False, muted_video=True):
    tab_state = {}
    if background_video and not hours:
        raise ValueError("The background video check requires an enabled archive interval.")
    video_path = Path(__file__).with_name("fixtures") / "archive-silent-video.webm"
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b"<title>Timed archive fixture</title>"
            media_type = "text/html"
            if background_video:
                if self.path == "/silent.webm":
                    body, media_type = video_path.read_bytes(), "video/webm"
                elif self.path in ("/video-playing", "/video-paused"):
                    body = (body + b"<video loop playsinline preload=auto src=/silent.webm></video>")
            self.send_response(200)
            self.send_header("Content-Type", media_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                pass  # A discarded background page may cancel its initial request.
        def do_POST(self):
            if not background_video or self.path != "/video-state":
                self.send_error(404)
                return
            state = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            tab_state.update(state)
            self.send_response(204)
            self.end_headers()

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
                if background_video:
                    for key in ("video-playing", "video-paused"):
                        addresses[key] = f"http://127.0.0.1:{server.server_port}/{key}"
                space = "01234567012345670123456701234567"
                tabs = [dict(source=k, space=space, kind="pin" if k == "pinned" else "today",
                             url=v, home=v if k == "pinned" else "", title=k) for k, v in addresses.items()]
                if background_video:
                    for tab in tabs:
                        if tab["source"].startswith("video-"):
                            tab["muted"] = muted_video
                (profile / "Preferences").write_text(json.dumps({
                    "session": {"restore_on_startup": 1},
                    "browsr": {"archive": {"inactive_hours": hours}},
                }))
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
                                           {"expired": (hours or 720) + 1, "recent": max(1, hours - 1),
                                            "pinned": (hours or 720) + 1, "selected": (hours or 720) + 1,
                                            **({k: hours + 1 for k in ("video-playing", "video-paused")}
                                               if background_video else {})})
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
                flags = ["--autoplay-policy=no-user-gesture-required", "--disable-background-media-suspend"] if background_video else []
                if background_video:
                    probe = root / "media-status-probe"
                    probe.mkdir()
                    origin = f"http://127.0.0.1:{server.server_port}"
                    (probe / "manifest.json").write_text(json.dumps({
                        "manifest_version": 3, "name": "Synthetic tab state", "version": "1",
                        "permissions": ["tabs"], "host_permissions": [origin + "/*"],
                        "background": {"service_worker": "reader.js"},
                    }))
                    (probe / "reader.js").write_text(f"const origin = {json.dumps(origin)};\n" + """
async function report() {
  const result = {};
  for (const tab of await chrome.tabs.query({})) {
    if (!tab.url?.startsWith(origin + "/video-")) continue;
    result[new URL(tab.url).pathname] = {active: tab.active, muted: tab.mutedInfo.muted, audible: tab.audible};
  }
  await fetch(origin + "/video-state", {method: "POST", body: JSON.stringify(result)});
}
chrome.tabs.onUpdated.addListener(report);
chrome.runtime.onStartup.addListener(report);
setInterval(report, 1400);
report();
""")
                    flags.extend(["--load-extension=" + str(probe), "--disable-extensions-except=" + str(probe)])
                with launched(exe, root, headless=headless, extra_args=flags) as pages:
                    def sample_video(phase):
                        port = (root / "DevToolsActivePort").read_text().splitlines()[0]
                        result = subprocess.run(["node", str(Path(__file__).with_name("archive_background_video.mjs")),
                            port, phase, addresses["video-playing"], addresses["video-paused"]],
                            check=True, stdout=subprocess.PIPE, text=True, timeout=32)
                        return json.loads(result.stdout)
                    if background_video:
                        wait_for(lambda: addresses["video-playing"] in pages())
                        time.sleep(2)  # Allow restored targets to finish attaching their renderers.
                        before = sample_video("start")
                        audio_state = {"active": False, "muted": muted_video, "audible": False}
                        wait_for(lambda: all(tab_state.get("/" + k) == audio_state
                                             for k in ("video-playing", "video-paused")))
                        print("Before native timer:", before, tab_state["/video-playing"], flush=True)

                    if hours == 0:
                        expected = sorted(addresses.values())
                        wait_for(lambda: sorted(pages()) == expected)
                        # Exercise at least one native minute timer after restore.
                        end = time.monotonic() + 65
                        while time.monotonic() < end:
                            assert sorted(pages()) == expected, "Disabling archive removed a live tab"
                            time.sleep(1)
                        print("PASS disabling archive kept the expired Today tab across a full timer interval")
                        return
                    expected = sorted(address for key, address in addresses.items() if key not in ("expired", "video-paused"))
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
                        expected_archive = [addresses["expired"]]
                        if background_video:
                            expected_archive.append(addresses["video-paused"])
                        return sorted(matches) == sorted((url, "auto") for url in expected_archive)
                    wait_for(persisted)
                    if background_video:
                        tab_state.clear()
                        after = sample_video("check")
                        assert before["id"] == after["id"] and after["frames"] > before["frames"]
                        wait_for(lambda: tab_state.get("/video-playing") == audio_state)
                        print("After native timer:", after, tab_state["/video-playing"], flush=True)
                        print("PASS expired paused-video control archived; equally old background video kept playing in its original tab.")
                if not background_video:
                    print(f"PASS {hours}-hour archive interval after restart: exactly one expired Today tab, protected recent/pinned/selected tabs, one timed event")
            finally:
                server.shutdown()
                worker.join(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--fixture-only", action="store_true")
    parser.add_argument("--headless", action="store_true", help="Avoid taking desktop focus")
    parser.add_argument("--hours", type=int, default=12, choices=(0, 12, 24, 168, 720))
    parser.add_argument("--background-video", action="store_true", help="Check hidden videos with tab audio muted and allowed across a real archive timer")
    args = parser.parse_args()
    # Separate processes avoid one video taking platform audio focus from
    # another. A genuinely paused player is eligible for archive.
    modes = (True, False) if args.background_video else (False,)
    for muted in modes:
        run(args.executable.resolve(), args.scratch, args.fixture_only,
            args.headless, args.hours, args.background_video, muted)
