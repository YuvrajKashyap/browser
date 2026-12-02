# SPDX-License-Identifier: GPL-3.0-only
"""Remove an imported Space through its chip and verify both windows' workspace."""
import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import threading

from tests.arc_folders_smoke import Handler, source_fixture
from tests.timed_archive_smoke import launched, wait_for
from tools.arc_transfer import prepare_profile


def tab_spaces(profile):
    """Read Chromium's per-tab string metadata from this closed synthetic profile."""
    journals = sorted((profile / "Default/Sessions").glob("Session_*"))
    data = journals[-1].read_bytes()
    assert data[:8] == b"SNSS\x03\x00\x00\x00"
    fields = {}
    pos = 8
    while pos < len(data):
        length, code = struct.unpack_from("<HB", data, pos)
        end = pos + 2 + length
        assert length and end <= len(data)
        if code == 33:  # sessions::CreateAddTabExtraDataCommand
            payload = data[pos + 3:end]
            _, tab, key_bytes = struct.unpack_from("<Iii", payload)
            key = payload[12:12 + key_bytes]
            at = 12 + (key_bytes + 3) // 4 * 4
            value_bytes, = struct.unpack_from("<i", payload, at)
            fields.setdefault(tab, {})[key] = payload[at + 4:at + 4 + value_bytes]
        pos = end
    return {values[b"browsr.arc.item"].decode(): values[b"stedding.space"].decode()
            for values in fields.values() if b"browsr.arc.item" in values and b"stedding.space" in values}


def run(executable, scratch, drag_spaces):
    with tempfile.TemporaryDirectory(dir=scratch) as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            root = Path(tmp)
            source = root / "arc"
            source.mkdir()
            profile = root / "user"
            origin = f"http://127.0.0.1:{server.server_port}"
            fixture = source_fixture(origin)
            container = fixture["sidebar"]["containers"][0]
            for key in ("Destination", "Other"):
                container["spaces"].extend([key, {"title": key, "containerIDs": ["unpinned", key+"-root"]}])
                container["items"].extend([key+"-root", {"childrenIds":[key+"-folder"]},
                                           key+"-folder", {"title":key+" existing folder", "data":{"list":{}},
                                                           "childrenIds":[key+"-page"]},
                                           key+"-page", {"title":key, "data":{"tab":{"savedURL":origin+"/"+key}}}])
            (source / "StorableSidebar.json").write_text(json.dumps(fixture))
            def window(key, entries):
                mapping = [v for item in entries for v in (item+"-pane", item)]
                return {"id":key, "focusedSpaceID":key, "contents":{
                    "splitViewState":{"focusedContentID":entries[0]+"-pane"},
                    "windowContentSidebarItemMap":{"keysToValues":mapping}}}
            (source / "StorableWindows.json").write_text(json.dumps({"windows":[
                window("Destination", ["Destination-page"]), window("Other", ["Other-page", "ordinary"])]}))
            prepare_profile(source, profile, None)
            manifest = json.loads((profile / "Browsr import.json").read_bytes())
            ids = {s["name"]:s["id"] for s in manifest["spaces"]}
            prefs = profile / "Default/Preferences"
            with launched(executable, profile, importing=True,
                          extra_args=["--force-renderer-accessibility"]) as pages:
                def imported_rows():
                    rows = json.loads(prefs.read_bytes()).get("browsr", {}).get("sidebar", {}).get("folder_rows", {})
                    return rows if ids["Workspace"] in rows else None
                rows = wait_for(imported_rows)
                destination_rows = rows[ids["Destination"]] + rows[ids["Workspace"]]
                other_rows = rows[ids["Other"]]
                subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                "tests/arc_remove_space_input.ps1", str(pages.browser_pid),
                                *(["-DragSpaces"] if drag_spaces else [])], check=True, timeout=60)
            def verify():
                state = json.loads(prefs.read_bytes())["browsr"]
                spaces = state["spaces"]["catalog"]["spaces"]
                order = [s["id"] for s in spaces]
                assert ids["Workspace"] not in order
                if drag_spaces:
                    assert order == [ids["Other"], ids["Destination"]], "Space drag order did not persist"
                    assert spaces[0]["name"] == "Renamed Space", "Space rename did not persist"
                rows = state["sidebar"]["folder_rows"]
                assert ids["Workspace"] not in rows, "Folder rows stranded in deleted Space"
                assert rows[ids["Destination"]] == destination_rows, "Moved folder order or contents changed"
                assert rows[ids["Other"]] == other_rows, "Other window's folder rows changed"
                assert state["spaces"]["catalog"]["replacements"][ids["Workspace"]] == ids["Destination"]
                locations = tab_spaces(profile)
                assert locations["ordinary"] == ids["Destination"], "Other window kept Today tab in wrong Space"
                assert locations["Other-page"] == ids["Other"], "Other window's own tab changed Space"
            verify()
            with launched(executable, profile, headless=True) as pages:
                wait_for(lambda: origin+"/TodayEntry" in pages())
            verify()
            print("PASS deletion retained nested folders, empty folders and tab rows across restart")
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--drag-spaces", action="store_true", help="Also reorder footer chips in both directions")
    args = parser.parse_args()
    run(args.executable.resolve(), args.scratch.resolve(), args.drag_spaces)
