# SPDX-License-Identifier: GPL-3.0-only
"""Exercise a Space's Edit Theme Color menu in a disposable Windows profile."""
import argparse
import ctypes
import json
from pathlib import Path
import subprocess
import tempfile

from tests.arc_folders_smoke import source_fixture
from tests.arc_legacy_theme_smoke import fixture_space
from tests.arc_visual_smoke import windows
from tests.timed_archive_smoke import launched, wait_for
from tools.arc_transfer import prepare_profile


def check(executable, scratch):
    with tempfile.TemporaryDirectory(prefix="browsr-theme-", dir=scratch) as temp:
        root = Path(temp)
        source, profile = root / "arc", root / "profile"
        source.mkdir()
        data = source_fixture("https://example.invalid")
        authored = fixture_space("Workspace", [35, 58, 159], 0.10)
        data["sidebar"]["containers"][0]["spaces"][1].update(authored)
        (source / "StorableSidebar.json").write_text(json.dumps(data))
        transfer = prepare_profile(source, profile, None)
        space = transfer["spaces"][0]["id"]
        for action in ("ThemeApply", "ThemeCancel"):
            with launched(executable, profile, importing=action == "ThemeApply",
                          extra_args=["--force-renderer-accessibility"]) as pages:
                wait_for(pages)
                window = wait_for(lambda: next((h for h, title in windows(pages.browser_pid)
                                                if "Browsr" in title), None))
                ctypes.windll.user32.ShowWindow(ctypes.c_void_p(window), 4)
                subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                "-File", str(Path(__file__).with_name("arc_space_export_input.ps1")),
                                str(window), str(pages.browser_pid), action], timeout=55, check=True)
            prefs = json.loads((profile / "Default/Preferences").read_bytes())
            choice = prefs["browsr"]["spaces"]["themes"][space]
            assert (choice["opacity"], choice["intensity"]) == (40, 10)
        print("PASS Space theme Apply, restored opacity and Cancel")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    check(args.executable.resolve(), args.scratch.resolve())
