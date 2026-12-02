"""Verify a packaged Browsr Mac app and restore a disposable two-Space workspace."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
from tempfile import TemporaryDirectory


def check_bundle(app):
    contents = app / "Contents"
    with (contents / "Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    expected = {"CFBundleIdentifier": "io.github.yuvrajkashyap.Browsr",
                "CFBundleName": "Browsr", "CFBundleExecutable": "Browsr"}
    for key, value in expected.items():
        if info.get(key) != value:
            raise ValueError(f"{key} should be {value}, got {info.get(key)!r}")
    executable = contents / "MacOS" / info["CFBundleExecutable"]
    if not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError("The Browsr bundle lacks its executable")
    return executable


def run(app, scratch):
    if sys.platform != "darwin":
        raise RuntimeError("Run this workspace check on a Mac")
    exe = check_bundle(app.resolve())
    scratch.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="browsr-mac-workspace-", dir=scratch) as work:
        subprocess.run(["node", "tests/arc_browser_smoke.mjs", str(exe), work],
                       cwd=Path(__file__).resolve().parents[1], check=True,
                       env={**os.environ, "BROWSR_TEST_PYTHON": sys.executable})
        (prefs_file,) = Path(work).glob("browsr-arc-smoke-*/profile/Default/Preferences")
        prefs = json.loads(prefs_file.read_text(encoding="utf-8"))["browsr"]
        spaces = [row["name"] for row in prefs["spaces"]["catalog"]["spaces"]]
        if spaces != ["First", "Second"]:
            raise ValueError(f"Unexpected restored Spaces: {spaces!r}")
        catalog = prefs["pins"]["catalog"]
        if catalog["order"] != ["arc:p"] or not catalog["records"]["arc:p"]["home"].endswith("/pin"):
            raise ValueError("The imported space pin lost its identity, order or home")
    print("Verified Mac bundle identity, imported tabs, clean restart, ordered Spaces and pin home.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    run(args.app, args.scratch)
