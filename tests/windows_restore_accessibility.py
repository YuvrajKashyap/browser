"""Verify restored sidebar order and native accessibility set positions on Windows."""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import tempfile

from tests.arc_empty_space_visual import require_fixture_desktop
from tests.arc_visual_smoke import windows
from tests.timed_archive_smoke import launched, wait_for
from tools.arc_transfer import prepare_profile


def check(executable):
    require_fixture_desktop()
    order = [(i * 17) % 63 for i in range(63)]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "arc"
        source.mkdir()
        items = ["pins", {"childrenIds": [f"t{i}" for i in order]}]
        for i in range(63):
            items.extend([f"t{i}", {"title": f"Ordinal {i}", "data": {
                "tab": {"savedURL": f"https://example.test/{i}"}}}])
        (source / "StorableSidebar.json").write_text(json.dumps({"sidebar": {"containers": [{
            "spaces": ["s", {"title": "QA", "containerIDs": ["pinned", "pins"]}], "items": items
        }]}}))
        (source / "StorableWindows.json").write_text(json.dumps({"windows": [{"id":"w",
            "focusedSpaceID":"s","contents":{"splitViewState":{"focusedContentID":"p","windowContentIDs":["p"]},
            "windowContentSidebarItemMap":{"keysToValues":["p","t0"]}}}]}))
        profile = root / "workspace"
        prepare_profile(source, profile, None)
        for phase in ("import", "restart"):
            with launched(executable, profile, importing=phase == "import",
                          extra_args=["--force-renderer-accessibility"]) as pages:
                wait_for(lambda: len(pages()) >= 63)
                hwnd = wait_for(lambda: next((h for h, title in windows(pages.browser_pid)
                                             if title and "New Tab" not in title), None))
                ctypes.windll.user32.ShowWindow(wintypes.HWND(hwnd), 9)
                def sidebar_indices():
                    output = subprocess.check_output([
                        "powershell", "-NoProfile", "-File", str(Path(__file__).with_name("read_restored_tab_indices.ps1")),
                        str(hwnd), str(pages.browser_pid)], text=True, timeout=30)
                    rows = [row for row in json.loads(output) if row["total"] == 63]
                    if len(rows) != 63:
                        return None
                    return sorted(rows, key=lambda row: row["position"])
                rows = wait_for(sidebar_indices)
                assert [row["position"] for row in rows] == list(range(1, 64))
                for row, index in zip(rows, order):
                    # The selected page can replace its title with its URL or an offline state.
                    if index:
                        assert f"Ordinal {index}" in row["title"], (row, index)
                print(f"PASS {phase}: 63 native accessibility positions and ordered names", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    check(parser.parse_args().executable)
