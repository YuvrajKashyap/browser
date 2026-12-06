# SPDX-License-Identifier: GPL-3.0-only
"""Upgrade two synthetic legacy Space tints without replacing a later edit."""
import argparse
import json
from pathlib import Path
import tempfile

from tests.timed_archive_smoke import launched, wait_for
from tools.arc_transfer import prepare_profile


def fixture_space(name, rgb, intensity):
    fill = {"color": {k: v / 255 for k, v in zip(("red", "green", "blue"), rgb)},
            "modifiers": {"intensityFactor": intensity, "noiseFactor": 0, "overlay": "grain"},
            "translucencyStyle": "light"}
    fill["color"]["alpha"] = 1
    return {"title": name, "customInfo": {"windowTheme": {"background": {"single": {
        "_0": {"style": {"color": {"_0": {"blendedSingleColor": {"_0": fill}}}}}}}}}}


def check(executable, scratch, staged_layout):
    with tempfile.TemporaryDirectory(prefix="browsr-legacy-theme-", dir=scratch) as temp:
        root = Path(temp)
        source = root / "source"
        profile = root / "Profile 1" if staged_layout else root / "browser"
        source.mkdir()
        spaces = ["blue", fixture_space("Blue", [35, 58, 159], 0.10),
                  "green", fixture_space("Green", [39, 110, 50], 0.99),
                  "edited", fixture_space("Edited", [39, 110, 50], 0.99)]
        source.joinpath("StorableSidebar.json").write_text(json.dumps({
            "sidebar": {"containers": [{"spaces": spaces, "items": []}]}}))
        transfer = prepare_profile(source, profile, None)
        if staged_layout:
            from hashlib import sha256
            backup = root / "Arc workspace.zip"
            (profile / backup.name).rename(backup)
            (root / "Import summary.json").write_text(json.dumps({
                "profiles": [{"number": 1, "spaces": ["Blue", "Green", "Edited"]}],
                "backup_sha256": sha256(backup.read_bytes()).hexdigest()}))
        ids = {s["name"]: s["id"] for s in transfer["spaces"]}
        for space in transfer["spaces"]:
            del space["theme_intensity"], space["theme_opacity"]
        profile.joinpath("Browsr import.json").write_text(json.dumps(transfer))
        with launched(executable, profile, importing=True, headless=True):
            result = wait_for(lambda: (profile / "Browsr import result.txt").read_text().strip())
            assert result.startswith("Opened the expected number"), result
        pref_file = profile / "Default/Preferences"
        prefs = json.loads(pref_file.read_bytes())
        original = transfer["spaces"][-1]["color"]
        edited = {"source": original, "opacity": 100}
        prefs["browsr"]["spaces"]["themes"] = {ids["Edited"]: edited}
        pref_file.write_text(json.dumps(prefs))
        with launched(executable, profile, headless=True):
            def upgraded():
                prefs = json.loads(pref_file.read_bytes())
                return prefs["browsr"]["spaces"]["themes"].get("arc_modifier_version") == 1
            wait_for(upgraded)
        saved = json.loads(pref_file.read_bytes())["browsr"]["spaces"]
        definitions = {s["id"]: s for s in saved["catalog"]["spaces"]}
        assert saved["themes"][ids["Edited"]] == edited
        assert definitions[ids["Edited"]]["color"] == original
        for name, intensity, rgb in (("Blue", 10, [73, 79, 110]), ("Green", 99, [52, 105, 60])):
            assert saved["themes"][ids[name]]["intensity"] == intensity
            packed = definitions[ids[name]]["color"]
            actual = [(packed >> shift) & 255 for shift in (16, 8, 0)]
            assert all(abs(a-b) <= 2 for a, b in zip(actual, rgb)), (name, actual, rgb)
        print("PASS legacy Space tint migration, graded frame colors, and later edit preservation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--staged-layout", action="store_true",
                        help="Use the shared recovery ZIP layout produced by the packaged importer")
    args = parser.parse_args()
    check(args.executable.resolve(), args.scratch.resolve(), args.staged_layout)
