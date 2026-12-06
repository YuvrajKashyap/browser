"""Native Today and pinned-row context menus on a disposable Windows desktop.

Run with:
    python -m tests.private_desktop python -m tests.arc_context_menu_smoke \
        BROWSER_EXE E:/BrowsrQA/EVIDENCE_DIRECTORY

Profiles and evidence stay under E:/BrowsrQA by default. Override the root with
BROWSR_QA_ROOT if the mounted QA volume uses another path. Split-row captures and the
Separate tabs action are exercised by arc_split_smoke.cjs --row-menu --private-menu.
"""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from tests.arc_visual_smoke import FixturePage, make_profile, windows


def require_private_desktop():
    user32 = ctypes.windll.user32
    user32.GetThreadDesktop.restype = wintypes.HANDLE
    desktop = user32.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId())
    name = ctypes.create_unicode_buffer(256)
    needed = wintypes.DWORD()
    if not user32.GetUserObjectInformationW(
        desktop, 2, name, ctypes.sizeof(name), ctypes.byref(needed)
    ):
        raise ctypes.WinError()
    if not name.value.startswith("BrowsrFixture"):
        raise RuntimeError("Run this acceptance fixture through tests.private_desktop")


def wait_for(check, label, seconds=60):
    deadline = time.monotonic() + seconds
    last = None
    while time.monotonic() < deadline:
        try:
            value = check()
            if value:
                return value
        except (OSError, ValueError, URLError) as error:
            last = error
        time.sleep(0.15)
    raise TimeoutError(f"Timed out waiting for {label}") from last


def read_targets(base):
    with urlopen(base + "/json/list", timeout=3) as response:
        return json.load(response)


def cdp_command(target, method, params=None):
    script = """
    const [endpoint, method, params] = process.argv.slice(1);
    const ws = new WebSocket(endpoint);
    ws.onopen = () => ws.send(JSON.stringify({id:1,method,params:JSON.parse(params)}));
    ws.onmessage = ({data}) => {
      const reply = JSON.parse(data);
      if (reply.id !== 1) return;
      if (reply.error) { console.error(reply.error); process.exitCode = 1; }
      else console.log(JSON.stringify(reply.result));
      ws.close();
    };
    """
    return json.loads(subprocess.check_output(
        ["node", "-e", script, target["webSocketDebuggerUrl"], method,
         json.dumps(params or {})], timeout=12, text=True))


def create_tab(base, url):
    request = Request(base + "/json/new?" + quote(url, safe=""), method="PUT")
    with urlopen(request, timeout=8) as response:
        return json.load(response)


def archived_entry(node, url):
    if isinstance(node, dict):
        if node.get("url") == url and node.get("meta_info", {}).get("browsr.arc.archive"):
            return True
        return any(archived_entry(value, url) for value in node.values())
    if isinstance(node, list):
        return any(archived_entry(value, url) for value in node)
    return False


def run_probe(evidence, pid, surface, row_pattern, *, prefix,
              archive_other_enabled=True, archive_action=False, expected_copy_url=None,
              mute_enabled=False, mute_action=False, skip_space_hover=False, physical_input=False):
    script = Path(__file__).with_name("arc_context_menu_probe.ps1")
    command = [
        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
        "-BrowserProcessId", str(pid), "-EvidenceDirectory", str(evidence),
        "-Surface", surface, "-RowPattern", row_pattern,
        "-CurrentSpace", "Space 3", "-ScreenshotPrefix", prefix,
        "-ExpectedCopyURL", expected_copy_url or "",
        "-MuteExpected", str(mute_enabled).lower(),
        "-ArchiveOtherEnabled", str(archive_other_enabled).lower(),
        "-SpacesCsv", ",".join(f"Space {index}" for index in range(1, 8)),
    ]
    if archive_action:
        command.append("-ArchiveAction")
    if mute_action:
        command.append("-MuteAction")
    if skip_space_hover:
        command.append("-SkipSpaceHover")
    if physical_input:
        command.append("-PhysicalInput")
    subprocess.run(command, check=True, timeout=100)


def run(executable, evidence, diagnostic_mute_enabled=False, diagnostic_skip_space_hover=False,
        physical_input=False):
    if not physical_input:
        require_private_desktop()
    executable = Path(executable).resolve(strict=True)
    evidence = Path(evidence).resolve()
    qa_root = Path(os.environ.get("BROWSR_QA_ROOT", tempfile.gettempdir())).resolve()
    qa_root.mkdir(parents=True, exist_ok=True)
    os.environ["TEMP"] = str(qa_root)
    os.environ["TMP"] = str(qa_root)
    evidence.mkdir(parents=True, exist_ok=True)

    root = Path(tempfile.mkdtemp(prefix="browsr-context-menu-", dir=qa_root))
    stderr_file = (root / "browser-stderr.log").open("wb")
    from http.server import ThreadingHTTPServer

    server = ThreadingHTTPServer(("127.0.0.1", 0), FixturePage)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    process = None
    user32 = ctypes.windll.user32
    old_cursor = wintypes.POINT()
    cursor_saved = bool(user32.GetCursorPos(ctypes.byref(old_cursor)))
    try:
        profile = make_profile(root, server.server_port)
        command = [
            str(executable), "--user-data-dir=" + str(profile),
            "--browsr-import-workspace", "--browsr-import-launcher",
            "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check",
            "--window-size=1360,900", "--force-renderer-accessibility",
            "--enable-features=NetworkServiceInProcess2",
            "--autoplay-policy=no-user-gesture-required", "about:blank",
        ]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=stderr_file)
        port_file = profile / "DevToolsActivePort"
        port = wait_for(
            lambda: int(port_file.read_text(encoding="utf-8").splitlines()[0])
            if port_file.is_file() else None,
            "DevTools endpoint",
        )
        base = f"http://127.0.0.1:{port}"
        report = profile / "Browsr import result.txt"
        wait_for(lambda: report.read_text(encoding="utf-8").startswith("Opened the expected number")
                 if report.is_file() else None, "synthetic seven-Space import")
        wait_for(lambda: any(target.get("url", "").endswith("/site/8") for target in read_targets(base)),
                 "selected synthetic pin")
        wait_for(lambda: any(title.startswith("Browsr visual fixture /site/8")
                             for _, title in windows(process.pid)), "native imported window")
        if physical_input:
            match = next((hwnd for hwnd, title in windows(process.pid)
                          if title.startswith("Browsr visual fixture /site/8")), None)
            focus = Path(__file__).with_name("focus_fixture_window.ps1")
            activation_env = dict(os.environ, BROWSR_FOCUS_HELPER=str(focus),
                                  BROWSR_HWND=str(match), BROWSR_FIXTURE_PID=str(process.pid))
            script = (". $env:BROWSR_FOCUS_HELPER; "
                      "if (![BrowsrFixtureFocus]::Select([IntPtr][long]$env:BROWSR_HWND, "
                      "[uint32]$env:BROWSR_FIXTURE_PID)) { exit 1 }")
            subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                            "-Command", script], timeout=30, check=True, env=activation_env)

        today_one = f"http://127.0.0.1:{server.server_port}/today/one"
        today_two = f"http://127.0.0.1:{server.server_port}/today/two"
        pinned = f"http://127.0.0.1:{server.server_port}/site/13"
        create_tab(base, today_one)
        create_tab(base, today_two)
        wait_for(lambda: all(url in [t.get("url") for t in read_targets(base)]
                             for url in (today_one, today_two, pinned)),
                 "two Today pages and a pinned page")

        run_probe(evidence, process.pid, "Today", r"today/two$",
                  prefix="today", archive_other_enabled=True, archive_action=True,
                  expected_copy_url=today_two, mute_enabled=diagnostic_mute_enabled,
                  skip_space_hover=diagnostic_skip_space_hover, physical_input=physical_input)
        bookmarks = profile / "Default" / "Bookmarks"
        wait_for(lambda: archived_entry(json.loads(bookmarks.read_text(encoding="utf-8")), today_two)
                 if bookmarks.is_file() else None, "archived Today entry")
        targets_after_archive = read_targets(base)
        urls_after_archive = [target.get("url") for target in targets_after_archive]
        if today_two in urls_after_archive:
            raise AssertionError("Archive Tab left the Today page open")
        if today_one not in urls_after_archive or pinned not in urls_after_archive:
            raise AssertionError("Archive Tab removed another synthetic page")

        run_probe(evidence, process.pid, "Today", r"today/one$",
                  prefix="today-alone", archive_other_enabled=False,
                  expected_copy_url=today_one, mute_enabled=diagnostic_mute_enabled,
                  skip_space_hover=diagnostic_skip_space_hover, physical_input=physical_input)
        run_probe(evidence, process.pid, "Pinned", r"Portal$", prefix="pinned",
                  expected_copy_url=pinned, mute_enabled=diagnostic_mute_enabled,
                  skip_space_hover=diagnostic_skip_space_hover, physical_input=physical_input)

        audible_today = f"http://127.0.0.1:{server.server_port}/site/21"
        create_tab(base, audible_today)
        audible = wait_for(lambda: next((target for target in read_targets(base)
            if target.get("url") == audible_today), None), "audible Today page")
        wait_for(lambda: cdp_command(audible, "Runtime.evaluate", {"expression":
            "(() => { const a=document.querySelector('audio'); return !!a && !a.paused && a.currentTime > 0.25; })()",
            "returnByValue": True}).get("result", {}).get("value"), "synthetic audio playback")
        time.sleep(0.8)
        run_probe(evidence, process.pid, "Today", r"site/21", prefix="today-audible",
                  archive_other_enabled=True, expected_copy_url=audible_today,
                  mute_enabled=True, mute_action=True,
                  skip_space_hover=diagnostic_skip_space_hover, physical_input=physical_input)
        sidebar_script = Path(__file__).with_name("arc_sidebar_background_menu.ps1")
        subprocess.run([
            "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
            str(sidebar_script), "-BrowserProcessId", str(process.pid),
            "-EvidenceDirectory", str(evidence),
            *( ["-PhysicalInput"] if physical_input else [] ),
        ], check=True, timeout=90)

        summary = {
            "candidate": str(executable),
            "privateDesktop": not physical_input,
            "syntheticSpaces": [f"Space {index}" for index in range(1, 8)],
            "currentSpace": "Space 3",
            "todayArchived": today_two,
            "todayRetained": today_one,
            "pinnedRetained": pinned,
            "evidence": str(evidence),
        }
        (evidence / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print("PASS Today and pinned context-menu labels, ordering, disabled states, Move to Space hover/check state, screenshots, keyboard dismissal, and Today archive retention")
        print("PASS blank sidebar body opened the active Space menu at the pointer")
        print(f"Evidence: {evidence}")
    finally:
        if process is not None and process.poll() is None:
            user32 = ctypes.windll.user32
            user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            for handle, _ in windows(process.pid):
                user32.PostMessageW(wintypes.HWND(handle), 0x0010, 0, 0)
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        stderr_file.close()
        if process is not None:
            diagnostics = {"pid": process.pid, "returncode": process.poll(), "profile": str(root / "browsr"),
                           "scratch": str(root), "stderr": str(root / "browser-stderr.log")}
            (root / "fixture-process-diagnostics.json").write_text(json.dumps(diagnostics, indent=2), encoding="utf-8")
        server.shutdown()
        worker.join(timeout=5)
        if physical_input and cursor_saved:
            user32.SetCursorPos(old_cursor.x, old_cursor.y)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--diagnostic-mute-enabled", action="store_true",
                        help="Expect current candidate Mute enabled to inspect other menu behavior")
    parser.add_argument("--diagnostic-skip-space-hover", action="store_true",
                        help="Skip the private native hover-submenu assertion and inspect other menu behavior")
    parser.add_argument("--physical-input", action="store_true",
                        help="Use guarded physical pointer and keyboard input on a focused disposable window")
    args = parser.parse_args()
    run(args.executable, args.evidence, args.diagnostic_mute_enabled,
        args.diagnostic_skip_space_hover, args.physical_input)
