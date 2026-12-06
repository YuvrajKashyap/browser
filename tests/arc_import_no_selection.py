# SPDX-License-Identifier: GPL-3.0-only
"""Import a populated Arc Space with no selection, then reopen it headlessly."""
import argparse
from contextlib import ExitStack
import ctypes
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading
from urllib.request import urlopen

from tests.arc_folders_smoke import Handler, source_fixture
from tests.arc_visual_smoke import windows
from tests.timed_archive_smoke import launched, wait_for
from tools.arc_transfer import prepare_profile


def visible_surface(profile, surface):
    port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
    with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as response:
        targets = [p for p in json.load(response) if p["url"] == surface]
    # Attaching the debugger does not activate a background page.
    probe = """
        const ws = new WebSocket(process.argv[1]);
        ws.onopen = () => ws.send(JSON.stringify({id: 1, method: 'Runtime.evaluate',
          params: {expression: "document.visibilityState", returnByValue: true}}));
        ws.onmessage = ({data}) => {
          const reply = JSON.parse(data);
          if (reply.id === 1) {
            console.log(reply.result?.result?.value);
            ws.close();
          }
        };
    """
    for target in targets:
        result = subprocess.run(["node", "-e", probe, target["webSocketDebuggerUrl"]],
                                capture_output=True, text=True, timeout=8, check=True)
        if result.stdout.strip() == "visible":
            return target["id"]
    return None


def target_action(profile, url, action):
    port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
    with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as response:
        target = next(p for p in json.load(response) if p["url"] == url)
    with urlopen(f"http://127.0.0.1:{port}/json/{action}/{target['id']}", timeout=3) as response:
        assert response.status == 200


def switch_to(pages, action, window=None):
    window = window or wait_for(lambda: next((h for h, title in windows(pages.browser_pid)
                                              if "Browsr" in title), None))
    ctypes.windll.user32.ShowWindow(ctypes.c_void_p(window), 4)
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", str(Path(__file__).with_name("arc_space_export_input.ps1")),
                    str(window), str(pages.browser_pid), action], check=True, timeout=30)


def check(executable, scratch, switch_spaces, remember_inactive):
    surface = "chrome://new-tab-page/browsr-empty.html"
    with (tempfile.TemporaryDirectory(prefix="browsr-unselected-", dir=scratch) as temp,
          ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, ExitStack() as cleanup):
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        cleanup.callback(worker.join)
        cleanup.callback(server.shutdown)
        root = Path(temp)
        source, profile = root / "arc", root / "profile"
        source.mkdir()
        origin = f"http://127.0.0.1:{server.server_port}"
        fixture = source_fixture(origin)
        container = fixture["sidebar"]["containers"][0]
        container["spaces"].extend(["dest", {"title": "Destination",
            "containerIDs": ["unpinned", "dest-items"]}])
        container["items"].extend(["dest-items", {"childrenIds": ["other"]}, "other", {
            "title": "Other page", "data": {"tab": {"savedURL": origin + "/other"}}
        }])
        container["topAppsContainerIDs"] = [None, "tiles"]
        container["items"].extend(["tiles", {"childrenIds": ["mail"]}, "mail", {
            "title": "Mail", "data": {"tab": {"savedURL": "https://example.invalid/mail"}}
        }])
        (source / "StorableSidebar.json").write_text(json.dumps(fixture), encoding="utf-8")
        prepare_profile(source, profile, None)
        report = profile / "Browsr import result.txt"
        with launched(executable, profile, importing=True, headless=True) as pages:
            result = wait_for(lambda: report.read_text(encoding="utf-8").strip())
            assert result.startswith("Opened the expected number"), result
            assert surface in pages(), "Importer opened a sidebar item instead of the blank Space"
            wait_for(lambda: visible_surface(profile, surface))
        with launched(executable, profile, headless=not switch_spaces,
                      extra_args=["--force-renderer-accessibility"]) as pages:
            first = wait_for(lambda: surface in pages() and visible_surface(profile, surface))
            if switch_spaces:
                for action in ("SwitchDestination", "SwitchWorkspace"):
                    switch_to(pages, action)
                    def settled():
                        current = visible_surface(profile, surface)
                        return (pages().count(surface) == 2 and current and
                                (current == first) == (action == "SwitchWorkspace"))
                    wait_for(settled)
                print("PASS switching between populated Spaces reused their no-selection surfaces")
                today = origin + "/TodayEntry"
                target_action(profile, today, "activate")
                wait_for(lambda: visible_surface(profile, today))
                target_action(profile, today, "close")
                wait_for(lambda: visible_surface(profile, surface) == first)
                remaining = pages()
                assert origin + "/FirstPin" in remaining and origin + "/NestedPin" in remaining
                assert "https://example.invalid/mail" in remaining
                assert origin + "/other" in remaining and today not in remaining
                print("PASS closing the last Today kept both pins, Favorite and the other Space")
                if remember_inactive:
                    target_action(profile, origin + "/FirstPin", "activate")
                    wait_for(lambda: visible_surface(profile, origin + "/FirstPin"))
                    switch_to(pages, "SwitchDestination")
                    wait_for(lambda: visible_surface(profile, surface))
        if remember_inactive:
            with launched(executable, profile, extra_args=["--force-renderer-accessibility"]) as pages:
                wait_for(lambda: visible_surface(profile, surface))
                switch_to(pages, "SwitchWorkspace")
                wait_for(lambda: visible_surface(profile, origin + "/FirstPin"))
            print("PASS the inactive Space remembered the exact selected pin across process restart")
    print("PASS populated Space retained its blank surface through import and restart")


def check_window_locality(executable, scratch):
    with (tempfile.TemporaryDirectory(prefix="browsr-window-selection-", dir=scratch) as temp,
          ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, ExitStack() as cleanup):
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        cleanup.callback(worker.join)
        cleanup.callback(server.shutdown)
        root = Path(temp)
        source, profile = root / "source", root / "browser"
        source.mkdir()
        fixture = source_fixture(f"http://127.0.0.1:{server.server_port}")
        fixture["sidebar"]["containers"][0]["spaces"].extend(["dest", {"title": "Destination"}])
        (source / "StorableSidebar.json").write_text(json.dumps(fixture))
        def window(name, pin):
            return {"id": name, "focusedSpaceID": "s", "contents": {
                "splitViewState": {"focusedContentID": "pane", "windowContentIDs": ["pane"]},
                "windowContentSidebarItemMap": {"keysToValues": ["pane", pin]}}}
        (source / "StorableWindows.json").write_text(json.dumps({"windows": [
            window("left", "first"), window("right", "inside")]}))
        prepare_profile(source, profile, None)
        def browser_windows(pid):
            return [(h, title) for h, title in windows(pid) if "Browsr" in title]
        def different_pins(pid):
            rows = browser_windows(pid)
            return (len(rows) == 2 and any("FirstPin" in title for _, title in rows)
                    and any("NestedPin" in title for _, title in rows))
        flags = ["--force-renderer-accessibility"]
        with launched(executable, profile, importing=True, extra_args=flags) as pages:
            wait_for(lambda: different_pins(pages.browser_pid))
            for handle, _ in browser_windows(pages.browser_pid):
                switch_to(pages, "SwitchDestination", handle)
            wait_for(lambda: pages().count("chrome://new-tab-page/browsr-empty.html") == 2)
        with launched(executable, profile, extra_args=flags) as pages:
            wait_for(lambda: len(browser_windows(pages.browser_pid)) == 2)
            for handle, _ in browser_windows(pages.browser_pid):
                switch_to(pages, "SwitchWorkspace", handle)
            wait_for(lambda: different_pins(pages.browser_pid))
        print("PASS two restored windows remembered different pins in the same Space")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--switch-spaces", action="store_true",
                        help="Exercise the native Space switcher on a private test desktop")
    parser.add_argument("--remember-inactive", action="store_true",
                        help="Verify an inactive Space remembers its selected pin across restart")
    parser.add_argument("--two-windows", action="store_true",
                        help="Verify distinct choices in two windows across restart")
    args = parser.parse_args()
    if args.two_windows:
        check_window_locality(args.executable.resolve(), args.scratch.resolve())
    else:
        check(args.executable.resolve(), args.scratch.resolve(),
              args.switch_spaces or args.remember_inactive, args.remember_inactive)
