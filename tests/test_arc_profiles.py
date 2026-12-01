from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from tools.arc_profiles import inspect_profiles


class ArcProfileTest(unittest.TestCase):
    def test_maps_two_profiles_and_counts_only_existing_records(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("Default", "Profile 2"):
                profile = root / name
                profile.mkdir()
                (profile / "Preferences").write_text("{}")
            (root / "Local State").write_text(json.dumps({"profile": {"info_cache": {
                "Default": {"name": "Home"}, "Profile 2": {"name": "Work"}}}}))
            home = root / "Default"
            with closing(sqlite3.connect(home / "History")) as db, db:
                db.execute("CREATE TABLE urls (url TEXT)")
                db.execute("INSERT INTO urls VALUES ('https://example.org/')")
                db.execute("CREATE TABLE downloads (id INTEGER)")
            (home / "Bookmarks").write_text(json.dumps({"roots": {"other": {
                "type": "folder", "children": [{"type": "url"}, {"type": "url"}]}}}))
            (home / "Login Data").write_bytes(b"never interpreted")
            report = inspect_profiles(root)
            self.assertEqual(list(report), ["Default", "Profile 2"])
            first = report["Default"]
            self.assertEqual(first["name"], "Home")
            self.assertEqual(first["counts"], {"bookmarks": 2, "history_pages": 1, "downloads": 0})
            self.assertIn("passwords", first["requires_user_action"])
            self.assertEqual(report["Profile 2"]["counts"], {})

    def test_partial_profile_is_discovered_without_local_state(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            profile = root / "Profile 7"
            profile.mkdir()
            (profile / "History").write_bytes(b"corrupt")
            result = inspect_profiles(root)["Profile 7"]
            self.assertEqual(result["counts"], {})
            self.assertIn("History", result["unreadable"])
            self.assertFalse((profile / "History-shm").exists())
