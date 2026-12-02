import json
import os
import plistlib
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from tools.macos_arc_importer import enclosing_browser, preview_portable, reopen, stage_portable


class MacPortableImportTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()

    def test_does_not_interpret_a_live_folder_or_unverified_zip(self):
        with self.assertRaisesRegex(ValueError, "Markdown export"):
            preview_portable(self.root, self.scratch)
        archive = self.root / "Workspace.zip"
        with ZipFile(archive, "w") as bundle:
            bundle.writestr("StorableSidebar.json", "{}")
        with self.assertRaises((ValueError, KeyError)):
            preview_portable(archive, self.scratch)

    def test_finds_browser_in_an_installed_app_with_spaces(self):
        contents = self.root / "Installed Browsr.app/Contents"
        browser = contents / "MacOS/Browsr"
        browser.parent.mkdir(parents=True)
        browser.touch()
        info = contents / "Info.plist"
        info.write_bytes(plistlib.dumps({"CFBundleIdentifier": "io.github.yuvrajkashyap.Browsr",
                                         "CFBundleExecutable": "Browsr"}))
        nested = contents / "Helpers/Browsr Arc Importer.app/Contents/MacOS/Browsr Arc Importer"
        with patch.object(sys, "executable", str(nested)):
            self.assertEqual(enclosing_browser(), browser)
            info.write_bytes(plistlib.dumps({"CFBundleIdentifier": "org.chromium.Chromium"}))
            with self.assertRaisesRegex(ValueError, "installed"):
                enclosing_browser()

    @unittest.skipUnless(sys.platform == "darwin" or os.name == "nt", "exclusive directory publishing")
    def test_publishes_once_and_reopens_profile(self):
        source = self.root / "Arc Data Export.md"
        original = b"# School\n## Pinned Tabs\n- https://example.test/\n- https://example.test/\n# Empty\n## Today Tabs\n"
        source.write_bytes(original)
        frozen = preview_portable(source, self.scratch)
        destination = self.root / "Recovered Arc"
        profile, = stage_portable(frozen, destination, [1])
        with self.assertRaises(OSError):
            stage_portable(frozen, destination, [1])
        pending = profile / "Browsr import.json"
        self.assertEqual((destination / source.name).read_bytes(), original)
        tabs = json.loads(pending.read_bytes())["tabs"]
        self.assertEqual([row["source"] for row in tabs], ["markdown-line-3", "markdown-line-4"])
        self.assertEqual(frozen.cards[0]["spaces"], ["School", "Empty"])
        browser = self.root / "Browsr"
        browser.touch()
        with patch("subprocess.Popen") as launch:
            reopen(browser, profile)
            self.assertIn("--browsr-import-workspace", launch.call_args.args[0])
            pending.unlink()
            (profile / "Default").mkdir(exist_ok=True)
            (profile / "Default/Preferences").write_text("{}")
            (profile / "Browsr import result.txt").write_text("Imported")
            reopen(browser, profile)
            self.assertEqual(launch.call_args.args[0], [str(browser), "--user-data-dir=" + str(profile)])
