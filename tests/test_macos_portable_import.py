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

    def test_rejects_unrecognized_folder_and_unverified_zip(self):
        with self.assertRaisesRegex(ValueError, "Markdown export"):
            preview_portable(self.root, self.scratch)
        archive = self.root / "Workspace.zip"
        with ZipFile(archive, "w") as bundle:
            bundle.writestr("StorableSidebar.json", "{}")
        with self.assertRaises((ValueError, KeyError)):
            preview_portable(archive, self.scratch)

    @unittest.skipUnless(sys.platform == "darwin" or os.name == "nt", "exclusive directory publishing")
    def test_native_folder_freezes_profiles_and_preserves_link_routing(self):
        source = self.root / "Library/Application Support/Arc"
        source.mkdir(parents=True)
        spaces = ["s1", {"title": "Personal", "profile": {"default": {}}},
                  "s2", {"title": "Work", "profile": {"custom": {"_0": {"directoryBasename": "Profile 1"}}}}]
        sidebar = source / "StorableSidebar.json"
        sidebar.write_text(json.dumps({"sidebar": {"containers": [{"spaces": spaces}]}}))
        routing = source / "StorableLinkRouting.json"
        routing.write_bytes(b'{"rules":[]}')
        work_profile = source / "User Data/Profile 1"
        work_profile.mkdir(parents=True)
        bookmarks = {"roots": {"other": {"type": "folder", "children": [{"type": "url", "url": "https://work.test/"}]}}}
        (work_profile / "Bookmarks").write_text(json.dumps(bookmarks))
        (work_profile / "Cookies").write_bytes(b"synthetic private data")
        frozen = preview_portable(source, self.scratch)
        self.assertEqual([c["spaces"] for c in frozen.cards], [["Personal"], ["Work"]])
        with self.assertRaisesRegex(ValueError, "outside"):
            stage_portable(frozen, source / "nested", [2])
        profile, = stage_portable(frozen, self.root / "Browsr", [2])
        self.assertFalse((profile / "Default/Bookmarks").exists())
        profile_with_history, = stage_portable(frozen, self.root / "With history", [2], include_chromium=True)
        self.assertEqual(json.loads((profile_with_history / "Default/Bookmarks").read_bytes()), bookmarks)
        self.assertFalse((profile_with_history / "Default/Cookies").exists())
        self.assertEqual(json.loads((profile / "Browsr import.json").read_bytes())["spaces"][0]["source"], "s2")
        with ZipFile(profile.parent / "Arc workspace.zip") as backup:
            self.assertEqual(backup.read(routing.name), routing.read_bytes())
            self.assertEqual(backup.read(sidebar.name), sidebar.read_bytes())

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
            self.assertEqual(launch.call_args.args[0],
                             [str(browser), "--user-data-dir=" + str(profile), "--no-first-run"])
