"""Measure native command-bar dispatch against a disposable 63-tab workspace on Windows."""
import argparse
import ctypes
from ctypes import wintypes
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
from statistics import median
import subprocess
import tempfile
import time
from urllib.request import urlopen

from tests.arc_empty_space_visual import command, require_fixture_desktop, scrollable_server
from tests.arc_restore_loading import prepare_restore_fixture
from tests.arc_visual_smoke import print_window, windows
from tests.timed_archive_smoke import launched, wait_for


def seed_history(executable, destination, target_mib, aged):
    """Populate a fresh browser-created schema with local synthetic URLs and visits."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        history = root / "Default" / "History"
        with launched(executable, root) as pages:
            wait_for(lambda: pages() and history.is_file())
        now = int((time.time() + 11644473600) * 1e6)
        if aged:
            now -= 30 * 24 * 60 * 60 * 1000000
        with closing(sqlite3.connect(history)) as db:
            first = db.execute("SELECT coalesce(max(id), 0) + 1 FROM urls").fetchone()[0]
            total = 0
            while history.stat().st_size < target_mib * 1024 * 1024:
                batch = range(first + total, first + total + 4096)
                def url_rows():
                    for number in batch:
                        title = ("Q Zephyrledger history marker" if number == first else
                                 f"Notebook chapter {number} reference for controlled timing")
                        yield (number, f"https://fixture{number % 307}.invalid/notebook/"
                               f"collections/engineering/notes/{number}/reference-and-resource",
                               title, now - number * 1000000)
                db.executemany("INSERT INTO urls(id,url,title,last_visit_time,visit_count,typed_count) "
                               "VALUES(?,?,?,?,1,0)", url_rows())
                db.executemany("INSERT INTO visits(url,visit_time,transition) VALUES(?,?,?)",
                               ((n, now - n * 1000000, 0x30000000) for n in batch))
                db.commit()
                total += len(batch)
        destination.parent.mkdir(exist_ok=True)
        shutil.copyfile(history, destination)
        return {"bytes":history.stat().st_size, "syntheticPages": total}


def measure_private(executable, output):
    """Open a real incognito window with a normal-profile History sentinel."""
    require_fixture_desktop()
    output.mkdir(parents=True, exist_ok=True)
    user = ctypes.windll.user32
    user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    with scrollable_server() as server, tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp) / "profile"
        profile.mkdir()
        seed_history(executable, profile / "Default" / "History", 1, False)
        site = f"http://127.0.0.1:{server.server_port}/private"
        with launched(executable, profile) as pages:
            wait_for(pages)
            first = {h for h, _ in windows(pages.browser_pid)}
            subprocess.run([str(executable), "--user-data-dir=" + str(profile), "--incognito", site],
                           check=True, timeout=20)
            hwnd = wait_for(lambda: next((h for h, title in windows(pages.browser_pid)
                            if h not in first and "Scroll fixture" in title), None))
            handle = wintypes.HWND(hwnd)
            user.ShowWindow(handle, 9)
            user.SetWindowPos(handle, None, 8, 8, 1920, 1080, 0x14)
            def controls():
                return json.loads(subprocess.check_output(["powershell", "-NoProfile",
                    "-ExecutionPolicy", "Bypass", "-File", str(Path(__file__).with_name(
                        "read_blank_space_controls.ps1")), str(hwnd)], text=True, timeout=20))
            rows = controls()
            new_tab = next(r for r in rows if "New Tab" in r["name"] and r["left"] < 300)
            point = wintypes.POINT(round(new_tab["left"] + new_tab["width"]/2),
                                  round(new_tab["top"] + new_tab["height"]/2))
            assert user.ScreenToClient(handle, ctypes.byref(point))
            pos = (point.y << 16) | (point.x & 0xffff)
            user.SendMessageW(handle, 0x0201, 1, pos)
            user.SendMessageW(handle, 0x0202, 0, pos)
            for char in "zephyr":
                user.SendMessageW(handle, 0x0102, ord(char), 1)
            time.sleep(1)
            names = [r["name"] for r in controls()]
            assert "Command bar" in names, names
            assert any("zephyr" in n.lower() for n in names), names
            assert not any("Zephyrledger" in n for n in names), names
            print_window(hwnd).save(output / "incognito-command-bar.png")
            (output / "private.json").write_text(json.dumps({"regularHistoryMarkerExcluded":True}))




def measure_backend(executable, output, history_mib):
    """Measure complete local fallback queries independent of palette rendering."""
    require_fixture_desktop()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp) / "profile"
        profile.mkdir()
        evidence = seed_history(executable, profile / "Default" / "History", history_mib, True)
        with launched(executable, profile) as pages:
            wait_for(pages)
            port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as response:
                tab = next(row for row in json.load(response) if row["type"] == "page")
            handle = wait_for(lambda: next((h for h, _ in windows(pages.browser_pid)), None))
            ctypes.windll.user32.ShowWindow(wintypes.HWND(handle), 9)
            command(tab, "Page.navigate", {"url": "chrome://history/"})
            def history_ready():
                return command(tab, "Runtime.evaluate", {"expression":
                    """(() => {
                       const manager = document.querySelector('history-app')?.shadowRoot?.querySelector('history-query-manager');
                       return !!manager && manager.queryState?.querying === false;
                    })()""",
                    "returnByValue": True})["result"].get("value")
            try:
                wait_for(history_ready)
            except AssertionError:
                print(command(tab, "Runtime.evaluate", {"expression":
                    """JSON.stringify({url:location.href,
                        html:document.querySelector('history-app')?.shadowRoot?.innerHTML.slice(0,1200),
                        state:document.querySelector('history-app')?.shadowRoot?.querySelector('history-query-manager')?.queryState})""",
                    "returnByValue":True}), flush=True)
                raise
            def query(term):
                expression = """(async () => {
                  const {BrowserProxyImpl} = await import('./history.js');
                  const now = performance.now();
                  const data = await BrowserProxyImpl.getInstance().handler.queryHistory(
                      %s, 24, null, null, true, true, []);
                  return {ms: performance.now()-now,
                      titles: data.results.value.map(row => row.title)};
                })()""" % json.dumps(term)
                command(tab, "Runtime.evaluate", {"expression":
                    "window.perfProbe=null;(" + expression + ").then(v=>window.perfProbe=v,"
                    " e=>window.perfProbe={error:String(e)})"})
                def completed():
                    result = command(tab, "Runtime.evaluate", {"expression": "window.perfProbe",
                        "returnByValue": True})["result"].get("value")
                    if result and "error" in result:
                        raise AssertionError(result)
                    return result
                return wait_for(completed, seconds=70)
            query("")  # An inexpensive queue barrier after the History page initializes.
            checks = [("q", True), ("zephyr", True), ("zephyrnomatch", False),
                      ("history zephyr", True), ('"marker zephyrledger"', False)]
            evidence["queries"] = {}
            for term, should_match in checks:
                reply = query(term)
                assert any("Zephyrledger history marker" in x for x in reply["titles"]) == should_match, reply
                if not should_match:
                    assert not reply["titles"], reply
                evidence["queries"][term] = {"milliseconds": reply["ms"], "rows": len(reply["titles"])}
            (output / "backend.json").write_text(json.dumps(evidence, indent=2))
            print(json.dumps(evidence, indent=2))




def measure(executable, output, history_mib, single_edit, aged):
    require_fixture_desktop()
    output.mkdir(parents=True, exist_ok=True)
    user = ctypes.windll.user32
    user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    with scrollable_server() as server, tempfile.TemporaryDirectory() as tmp:
        profile = prepare_restore_fixture(Path(tmp), f"http://127.0.0.1:{server.server_port}")
        history = seed_history(executable, profile/"Default"/"History", history_mib, aged) if history_mib else {}
        trace = Path(tmp) / "backend.json"
        flags = ["--force-renderer-accessibility"]
        if history:
            flags.extend(["--trace-startup=toplevel", "--trace-startup-format=json",
                          "--trace-startup-duration=45", "--trace-startup-file=" + str(trace)])
        with launched(executable, profile, importing=True, extra_args=flags) as pages:
            wait_for(pages, seconds=60)
            def active_window():
                return next((h for h, title in windows(pages.browser_pid)
                    if "Scroll fixture" in title), None)
            try:
                hwnd = wait_for(active_window, seconds=60)
            except AssertionError:
                print({"fixtureWindows":windows(pages.browser_pid), "fixturePages":pages()[:3]}, flush=True)
                raise
            handle = wintypes.HWND(hwnd)
            user.ShowWindow(handle, 9)
            user.SetWindowPos(handle, None, 8, 8, 1920, 1080, 0x14)
            def controls():
                return json.loads(subprocess.check_output(["powershell", "-NoProfile",
                    "-ExecutionPolicy", "Bypass", "-File", str(Path(__file__).with_name(
                        "read_blank_space_controls.ps1")), str(hwnd)], text=True, timeout=20))
            rows = controls()
            new_tab = next(r for r in rows if "New Tab" in r["name"] and r["left"] < 300)
            point = wintypes.POINT(round(new_tab["left"] + new_tab["width"]/2),
                                  round(new_tab["top"] + new_tab["height"]/2))
            assert user.ScreenToClient(handle, ctypes.byref(point))
            pos = (point.y << 16) | (point.x & 0xffff)
            if history:
                # Read only the fixture's native result rows. Load UI Automation
                # before timing so PowerShell startup is outside the samples.
                observer = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy",
                    "Bypass", "-File", str(Path(__file__).with_name("observe_command_rows.ps1")),
                    str(hwnd)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
                try:
                    assert observer.stdout.readline().strip() == "READY"
                    def names():
                        observer.stdin.write("read\n")
                        observer.stdin.flush()
                        return json.loads(observer.stdout.readline())
                    user.SendMessageW(handle, 0x0201, 1, pos)
                    user.SendMessageW(handle, 0x0202, 0, pos)
                    start = time.perf_counter()
                    prefix = "q" if single_edit else "zephyr"
                    for letter in prefix:
                        user.SendMessageW(handle, 0x0102, ord(letter), 1)
                    last_character = time.perf_counter()
                    while not any("Zephyrledger history marker" in title for title in names()):
                        if time.perf_counter()-start > 45:
                            raise AssertionError("Cold history suggestion did not appear")
                        time.sleep(.01)
                    history["coldPrefixVisibleMs"] = (time.perf_counter()-start)*1000
                    history["coldPrefixAfterLastCharMs"] = (time.perf_counter()-last_character)*1000
                    print_window(hwnd).save(output/"cold-history-prefix.png")
                    start = time.perf_counter()
                    for letter in "nomatch":
                        user.SendMessageW(handle, 0x0102, ord(letter), 1)
                    history["noMatchBurstDispatchMs"] = (time.perf_counter()-start)*1000
                    for _ in range(5):
                        results = names()
                        assert any(prefix + "nomatch" in name for name in results), results
                        assert not any("Zephyrledger history marker" in name for name in results), results
                        time.sleep(.15)
                    user.SendMessageW(handle, 0x0100, 0x1b, 1)
                    user.SendMessageW(handle, 0x0101, 0x1b, 1)
                    time.sleep(.15)
                finally:
                    observer.stdin.close()
                    observer.wait(timeout=10)
            opening, typing = [], []
            for sample in range(6):
                start = time.perf_counter_ns()
                user.SendMessageW(handle, 0x0201, 1, pos)
                user.SendMessageW(handle, 0x0202, 0, pos)
                opening.append((time.perf_counter_ns() - start) / 1e6)
                if sample == 0:
                    blank = controls()
                    assert any(row["name"] == "Command bar" for row in blank), blank
                    assert any("Browsr Home" in row["name"] for row in blank)
                    print_window(hwnd).save(output/"command-bar-blank.png")
                for ch in "page/62":
                    start = time.perf_counter_ns()
                    user.SendMessageW(handle, 0x0102, ord(ch), 1)
                    typing.append((time.perf_counter_ns() - start) / 1e6)
                if sample == 0:
                    typed = controls()
                    print_window(hwnd).save(output/"command-bar-results.png")
                    names = [r["name"] for r in typed if r["left"] > 300]
                    (output/"suggestions.json").write_text(json.dumps(names, indent=2))
                    assert any("page/62" in name.lower() for name in names), names
                    assert any("Page 62" in name for name in names), names
                    assert not any("Browsr Home" in name for name in names), names
                if sample == 5:
                    # Select the cross-Space tab after typing has repeatedly
                    # updated the same visual result rows.
                    user.SendMessageW(handle, 0x0100, 0x28, 1)
                    user.SendMessageW(handle, 0x0101, 0x28, 1)
                    user.SendMessageW(handle, 0x0100, 0x0d, 1)
                    user.SendMessageW(handle, 0x0101, 0x0d, 1)
                    port = (profile / "DevToolsActivePort").read_text().splitlines()[0]
                    def selected_tab():
                        with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as res:
                            match = next((row for row in json.load(res)
                                          if row["url"].endswith("/page/62")), None)
                        if not match:
                            return False
                        value = command(match, "Runtime.evaluate", {"expression":
                            "document.visibilityState + ' ' + location.pathname", "returnByValue":True})
                        return value["result"]["value"] == "visible /page/62"
                    wait_for(selected_tab)
                    break
                user.SendMessageW(handle, 0x0100, 0x1b, 1)
                user.SendMessageW(handle, 0x0101, 0x1b, 1)
                time.sleep(.15)
            results = {"history":history, "openMs":opening, "characterDispatchMs":typing,
                       "warmOpenMedianMs":median(opening[1:]), "characterMedianMs":median(typing),
                       "characterP95Ms":sorted(typing)[int(.95*(len(typing)-1))]}
        if history:
            events = json.loads(trace.read_bytes())["traceEvents"]
            history["dbTaskMs"] = [round(event["dur"]/1000, 3) for event in events
                if event.get("ph") == "X" and event.get("args", {}).get("src_file", "").endswith("history_service.cc")
                and event["args"].get("src_func") == "QueryHistory"]
            history["singleFieldEdit"] = single_edit
            history["historyAgeDays"] = 30 if aged else 0
        (output/"timing.json").write_text(json.dumps(results, indent=2))
        print(json.dumps({k:v for k,v in results.items() if isinstance(v,float)}))


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("executable", type=Path)
    args.add_argument("evidence", type=Path)
    args.add_argument("--history-mib", type=int, default=0)
    args.add_argument("--single-edit", action="store_true", help="Issue exactly one native keystroke matching a unique title word")
    args.add_argument("--aged-history", action="store_true", help="Put entries outside the recent-visit index window")
    args.add_argument("--backend-only", action="store_true", help="Measure the local History backend via its own WebUI")
    args.add_argument("--private-only", action="store_true", help="Verify a private command bar excludes normal history")
    inputs = args.parse_args()
    if inputs.private_only:
        measure_private(inputs.executable, inputs.evidence)
        raise SystemExit
    if inputs.backend_only:
        measure_backend(inputs.executable, inputs.evidence, inputs.history_mib or 98)
        raise SystemExit
    measure(inputs.executable, inputs.evidence, inputs.history_mib, inputs.single_edit, inputs.aged_history)
