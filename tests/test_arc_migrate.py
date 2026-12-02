import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class ArcMigrationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "Arc"
        self.source.mkdir()
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()
        self.sidebar = self.source / "StorableSidebar.json"
        self.sidebar.write_text(json.dumps({"sidebar": {"containers": [{"spaces": [
            "s1", {"title": "First", "profile": {"default": {}}},
            "s2", {"title": "Second", "profile": {"custom": {"_0": {"directoryBasename": "Profile 1"}}}},
        ]}]}}), encoding="utf-8")

    def test_stages_only_selected_profile_from_same_verified_preview(self):
        from tools.arc_migrate import preview, stage
        frozen = preview(self.source, self.scratch)
        self.assertEqual([c["spaces"] for c in frozen.cards], [["First"], ["Second"]])
        self.sidebar.write_text("changed after preview", encoding="utf-8")
        dest = self.root / "dest"
        with patch("subprocess.Popen", side_effect=AssertionError("must never launch")):
            profiles = stage(frozen, dest, [2])
        self.assertEqual(list(profiles), [dest / "Profile 2"])
        transfer = json.loads((profiles[0] / "Browsr import.json").read_bytes())
        self.assertEqual([s["source"] for s in transfer["spaces"]], ["s2"])
        self.assertTrue((dest / "Arc workspace.zip").is_file())
        with self.assertRaises(FileExistsError):
            stage(frozen, dest, [1])

    def test_failure_or_unsafe_destination_publishes_nothing(self):
        from tools.arc_migrate import preview, stage
        frozen = preview(self.source, self.scratch)
        with self.assertRaises(ValueError):
            stage(frozen, self.source / "nested", [1])
        with self.assertRaises(ValueError):
            stage(frozen, self.root / "out", [9])
        frozen.zip_path.write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            stage(frozen, self.root / "out", [1])
        self.assertFalse((self.root / "out").exists())

    def test_optional_chromium_data_only_uses_the_selected_profile(self):
        from tools.arc_migrate import chromium_profile, preview, stage
        for name, count in (("Default", 1), ("Profile 1", 2)):
            path = self.source / "User Data" / name
            path.mkdir(parents=True)
            (path / "Bookmarks").write_text(json.dumps({"roots": {"other": {
                "type": "folder", "children": [{"type": "url"} for _ in range(count)]}}}), encoding="utf-8")
        self.assertIsNone(chromium_profile(self.source, {"custom": {"_0": {"directoryBasename": "../escape"}}}))
        frozen = preview(self.source, self.scratch)
        [ordinary] = stage(frozen, self.root / "workspace", [2])
        self.assertFalse((ordinary / "Default").exists())
        [with_history] = stage(frozen, self.root / "full", [2], include_chromium=True)
        counts = json.loads((with_history.parent / "Import summary.json").read_bytes())["profiles"][0]["chromium"]
        self.assertEqual(counts, {"bookmarks": 2})
        self.assertTrue((with_history / "Default" / "Bookmarks").exists())

    def test_zip_preview_does_not_guess_an_external_chromium_profile(self):
        from tools.arc_migrate import preview, stage
        folder_preview = preview(self.source, self.scratch)
        next_scratch = self.root / "from-zip"
        next_scratch.mkdir()
        archived_preview = preview(folder_preview.zip_path, next_scratch)
        self.assertEqual(archived_preview.cards, folder_preview.cards)
        with self.assertRaisesRegex(ValueError, "no verified Chromium"):
            stage(archived_preview, self.root / "out", [1], include_chromium=True)
        self.assertFalse((self.root / "out").exists())

    def test_unverified_session_mapping_keeps_duplicate_homes_and_private_history_out(self):
        from tools.arc_migrate import preview, stage
        home = "https://example.test/start"
        tab = {"data": {"tab": {"savedURL": home}}}
        block = {"spaces": ["s", {"profile": {"default": {}}, "containerIDs": ["pinned", "pins"]}],
                 "items": ["pins", {"childrenIds": ["a", "b"]}, "a", tab, "b", tab]}
        self.sidebar.write_text(json.dumps({"sidebar": {"containers": [block]}}), encoding="utf-8")
        mapping = []
        for item, kind in (("a", "normal"), ("b", "normal"), ("a", "private")):
            browser = {"windowID": "window-" + kind, "contextID": {"profile": {"default": {}}, "contextType": {kind: {}}}}
            mapping.extend([{"itemId": item, "browser": browser}, 7])
        (self.source / "StorableSessionRestorationData.json").write_text(json.dumps(
            {"version": 1, "mapping": {"keysToValues": mapping}}), encoding="utf-8")
        profile = self.source / "User Data" / "Default"
        journals = profile / "Sessions"
        journals.mkdir(parents=True)
        sensitive = "https://private.example.test/redirect?state=synthetic"
        # A recently closed entry and chronological visits cannot identify a live pin.
        (journals / "Tabs_123").write_bytes(b"SNSS" + sensitive.encode())
        (profile / "History").write_bytes(sensitive.encode())
        frozen = preview(self.source, self.scratch)
        self.assertEqual([(t["source"], t["home"], t["url"]) for t in frozen.transfers[0]["tabs"]],
                         [("a", home, home), ("b", home, home)])
        staged, = stage(frozen, self.root / "out", [1])
        self.assertNotIn(sensitive, (staged / "Browsr import.json").read_text(encoding="utf-8"))
        self.assertIn("recently closed tabs", (staged / "Workspace inventory.txt").read_text(encoding="utf-8"))
        self.assertFalse((staged / "Default").exists())
