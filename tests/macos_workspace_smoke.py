"""Verify a packaged Browsr Mac app and restore a disposable two-Space workspace."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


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
    app = app.resolve()
    exe = check_bundle(app)
    helper_app = app / "Contents/Helpers/Browsr Arc Importer.app"
    info = plistlib.loads((helper_app / "Contents/Info.plist").read_bytes())
    if info.get("CFBundleIdentifier") != "io.github.yuvrajkashyap.Browsr.ArcImporter":
        raise ValueError("The packaged Arc import helper has the wrong bundle identity")
    helper = helper_app / "Contents/MacOS/Browsr Arc Importer"
    scratch.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="browsr-mac-workspace-", dir=scratch) as work:
        source = Path(work) / "Easels.zip"
        with ZipFile(source, "w") as bundle:
            bundle.writestr("index.html", "<title>Disposable Easel collection</title>")
        collection = Path(work) / "Recovered Easels"
        subprocess.run([str(helper), "easels", "--source", str(source), "--destination", str(collection)], check=True)
        if (collection / "Arc Easels.zip").read_bytes() != source.read_bytes():
            raise ValueError("The packaged importer changed the Easels export")
        native = Path(work) / "Library/Application Support/Arc"
        native.mkdir(parents=True)
        spaces = ["space-A", {"title": "Native workspace", "profile": {"default": {}}}]
        (native / "StorableSidebar.json").write_text(json.dumps({"sidebar": {"containers": [{"spaces": spaces}]}}))
        destination = Path(work) / "Native workspace"
        subprocess.run([helper, "stage", "--source", native, "--destination", destination], check=True)
        restored = json.loads((destination / "Profile 1/Browsr import.json").read_bytes())
        if [s["source"] for s in restored["spaces"]] != ["space-A"]:
            raise ValueError("The packaged importer lost the native Arc Space")
        subprocess.run(["node", "tests/arc_browser_smoke.mjs", str(exe), work, str(helper)],
                       cwd=Path(__file__).resolve().parents[1], check=True,
                       env={**os.environ, "BROWSR_TEST_PYTHON": sys.executable})
        (prefs_file,) = Path(work).glob("browsr-arc-smoke-*/workspace/Profile 1/Default/Preferences")
        prefs = json.loads(prefs_file.read_text(encoding="utf-8"))["browsr"]
        spaces = [row["name"] for row in prefs["spaces"]["catalog"]["spaces"]]
        if spaces != ["First", "Second"]:
            raise ValueError(f"Unexpected restored Spaces: {spaces!r}")
        catalog = prefs["pins"]["catalog"]
        pin = "arc:markdown-line-3"
        if catalog["order"] != [pin] or not catalog["records"][pin]["home"].endswith("/pin"):
            raise ValueError("The imported space pin lost its identity, order or home")
    print("Verified Mac bundle identity, imported tabs, clean restart, ordered Spaces and pin home.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    run(args.app, args.scratch)
