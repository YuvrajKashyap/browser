# SPDX-License-Identifier: GPL-3.0-only
"""Copy a Space's pins through the native menu and recover the exported folder."""
import argparse
import ctypes
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading

from tests.arc_folders_smoke import Handler, source_fixture
from tests.arc_visual_smoke import windows
from tests.timed_archive_smoke import launched, wait_for
from tools.arc_transfer import prepare_profile
from tools.browsr_workspace import export_workspace, restore_workspace


def check(executable, scratch):
    with tempfile.TemporaryDirectory(dir=scratch) as directory, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            root = Path(directory)
            source, profile = root / "arc", root / "user"
            source.mkdir()
            fixture = source_fixture(f"http://127.0.0.1:{server.server_port}")
            container = fixture["sidebar"]["containers"][0]
            items = dict(zip(container["items"][::2], container["items"][1::2]))
            items["pins"]["childrenIds"].append("second-first")
            container["items"].extend(["second-first", {"title": "Independent duplicate", "data": items["first"]["data"]},
                                       "dest-root", {"childrenIds": ["dest-folder"]},
                                       "dest-folder", {"title": "Existing", "data": {"list": {}}, "childrenIds": []}])
            container["spaces"].extend(["dest", {"title": "Destination", "containerIDs": ["pinned", "dest-root"]}])
            (source / "StorableSidebar.json").write_text(json.dumps(fixture))
            prepare_profile(source, profile, None)
            spaces = json.loads((profile / "Browsr import.json").read_bytes())["spaces"]
            ids = {item["name"]: item["id"] for item in spaces}

            def prefs(path):
                return json.loads((path / "Default/Preferences").read_bytes())["browsr"]

            def validate(state, prior):
                rows = state["sidebar"]["folder_rows"]
                assert rows[ids["Workspace"]] == prior
                result = rows[ids["Destination"]]
                assert [(row.get("folder"), row["depth"]) for row in result] == [
                    ("Existing", 0), ("Workspace", 0), (None, 1), ("ResearchFolder", 1),
                    ("NestedFolder", 2), (None, 3), ("EmptyFolder", 1), (None, 1)]
                assert result[0]["id"] == "dest-folder"
                assert all(row["pin"] for row in result)
                assert {row["id"] for row in result}.isdisjoint(row["id"] for row in prior)
                records = state["pins"]["catalog"]["records"]
                copied = [v for v in records.values() if v["space"] == ids["Destination"]]
                assert len(copied) == 3 and len({r["home"] for r in copied}) == 2
                assert set(r["folder_item"] for r in copied) == {row["id"] for row in result if "folder" not in row}
                assert sorted(r["home"] for r in copied) == sorted(
                    r["home"] for r in records.values() if r["space"] == ids["Workspace"] and not r["favorite"])

            with launched(executable, profile, importing=True, extra_args=["--force-renderer-accessibility"]) as pages:
                prior = wait_for(lambda: prefs(profile).get("sidebar", {}).get("folder_rows", {}).get(ids["Workspace"]))
                hwnd = wait_for(lambda: next((h for h, title in windows(pages.browser_pid) if "Browsr" in title), None))
                ctypes.windll.user32.ShowWindow(ctypes.c_void_p(hwnd), 4)  # SW_SHOWNOACTIVATE
                interaction = subprocess.run(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                     str(Path(__file__).with_name("arc_space_export_input.ps1")),
                     str(hwnd), str(pages.browser_pid)], capture_output=True, text=True, timeout=55)
                assert interaction.returncode == 0, interaction.stderr or interaction.stdout
            validate(prefs(profile), prior)
            backup, restored = root / "workspace.zip", root / "recovered"
            export_workspace(profile, backup)
            restore_workspace(backup, restored)
            with launched(executable, restored, headless=True) as pages:
                wait_for(pages)
            validate(prefs(restored), prior)
            print("PASS native Space export and workspace recovery preserved hierarchy, order, independent IDs and pin homes")
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    check(args.executable, args.scratch)
