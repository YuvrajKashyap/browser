import json
import os
from pathlib import Path
import sqlite3
import struct
import tempfile
import unittest
import zipfile

from tools.browsr_workspace import export_workspace, restore_workspace


@unittest.skipUnless(os.name == "nt", "Browsr uses Chromium's Windows profile lock")
class BrowsrWorkspaceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.user = self.root / "user"
        self.profile = self.user / "Default"
        self.sessions = self.profile / "Sessions"
        self.sessions.mkdir(parents=True)
        self.state = {
            "home": {"artwork_palette": 11},
            "favorites": {"home_icons": {"favorite": {"home": "https://one.test/"}}},
            "archive": {"inactive_hours": 168},
            "sidebar": {"folder_rows": {"w": [{"id": "folder"}]},
                        "folder_expanded": {"folder": True}},
            "spaces": {"catalog": {"spaces": [{"id": "w", "icon": "work"}]},
                       "themes": {"w": {"source": -16711936, "opacity": 45}}},
            "pins": {"catalog": {"order": ["p2", "p1"], "records": {
                "p1": {"home": "https://one.test/home", "space": "w"},
                "p2": {"home": "https://two.test/home", "favorite": True}}}},
        }
        (self.profile / "Preferences").write_text(json.dumps({
            "browsr": self.state, "profile": {"secret": "exclude"},
            "extensions": {"settings": {"test": "exclude"}},
            "vertical_tabs": {"collapsed_state": True, "uncollapsed_width": 246}}))
        (self.profile / "Login Data").write_bytes(b"do not transfer")
        (self.profile / "Bookmarks").write_text(json.dumps({"roots": {
            "other": {"type": "folder", "children": [
                {"type": "url", "url": "https://one.test/archived",
                 "meta_info": {"browsr.archive.space": "w"}}]}}}))
        data = bytearray(b"SNSS" + struct.pack("<i", 3))
        for command, first, second in [(0, 7, 103), (0, 7, 54), (2, 103, 1), (2, 54, 0)]:
            data.extend(struct.pack("<HBii", 9, command, first, second))
        data.extend(struct.pack("<HB", 1, 255))
        self.native = bytes(data)
        (self.sessions / "Session_13400000000000001").write_bytes(self.native)
        self.archive = self.root / "snapshot.zip"
        self.restored = self.root / "restored"

    def test_native_session_identity_pin_homes_and_archive_round_trip(self):
        export_workspace(self.user, self.archive)
        restore_workspace(self.archive, self.restored)
        profile = self.restored / "Default"
        self.assertEqual((profile / "Sessions/Session_13400000000000001").read_bytes(), self.native)
        prefs = json.loads((profile / "Preferences").read_bytes())
        self.assertEqual(prefs["browsr"], self.state)
        self.assertEqual(prefs["vertical_tabs"]["uncollapsed_width"], 246)
        self.assertEqual(prefs["session"]["restore_on_startup"], 1)
        self.assertNotIn("extensions", prefs)
        self.assertNotIn("profile", prefs)
        self.assertFalse((profile / "Login Data").exists())
        self.assertEqual((profile / "Bookmarks").read_bytes(), (self.profile / "Bookmarks").read_bytes())
        with self.assertRaises(FileExistsError):
            restore_workspace(self.archive, self.restored)

    def test_dual_written_journal_exports_only_the_complete_clear_twin(self):
        encrypted = self.profile / "Sessions_Encrypted"
        encrypted.mkdir()
        twin = encrypted / "Session_13400000000000002"
        encoded = bytearray(b"SNSS" + struct.pack("<I", 5))
        at = 8
        while at < len(self.native):
            size, = struct.unpack_from("<H", self.native, at)
            encoded.extend(struct.pack("<I", size + 31) + b"v10" + bytes(size + 28))
            at += 2 + size
        twin.write_bytes(encoded)
        export_workspace(self.user, self.archive)
        with zipfile.ZipFile(self.archive) as archive:
            self.assertFalse(any("Encrypted" in name for name in archive.namelist()))
        twin.write_bytes(encoded + struct.pack("<I", 32) + b"v10" + bytes(29))
        with self.assertRaisesRegex(ValueError, "no matching portable journal"):
            export_workspace(self.user, self.root / "different.zip")

    def test_meadow_mode_survives_workspace_restore(self):
        prefs = self.profile / "Preferences"
        state = json.loads(prefs.read_bytes())
        for mode in (9, 10, 11):
            with self.subTest(mode=mode):
                state["browsr"]["home"]["artwork_palette"] = mode
                prefs.write_text(json.dumps(state))
                archive = self.root / f"meadow-{mode}.zip"
                target = self.root / f"restored-{mode}"
                export_workspace(self.user, archive)
                restore_workspace(archive, target)
                restored = json.loads((target / "Default/Preferences").read_bytes())
                self.assertEqual(restored["browsr"]["home"]["artwork_palette"], mode)

    def test_chosen_photo_follows_workspace_and_old_unused_photo_stays_out(self):
        photo = self.profile / "background.jpg"
        photo.write_bytes(b"fixture wallpaper contents")
        export_workspace(self.user, self.archive)
        with zipfile.ZipFile(self.archive) as archive:
            self.assertNotIn("background.jpg", archive.namelist())
        prefs = self.profile / "Preferences"
        state = json.loads(prefs.read_bytes())
        state["ntp"] = {"custom_background_local_to_device": True}
        state["browsr"]["home"]["override_photo"] = True
        prefs.write_text(json.dumps(state))
        with_photo = self.root / "with-photo.zip"
        export_workspace(self.user, with_photo)
        restore_workspace(with_photo, self.restored)
        restored = self.restored / "Default"
        self.assertEqual((restored / photo.name).read_bytes(), photo.read_bytes())
        self.assertTrue(json.loads((restored / "Preferences").read_bytes())["browsr"]["home"]["override_photo"])
        self.assertEqual(json.loads((restored / "Preferences").read_bytes())["ntp"], state["ntp"])

    def test_history_is_opt_in(self):
        db = sqlite3.connect(self.profile / "History")
        db.executescript("CREATE TABLE urls(id INTEGER, url TEXT); INSERT INTO urls VALUES(1,'https://test/');")
        db.close()
        export_workspace(self.user, self.archive)
        with zipfile.ZipFile(self.archive) as z:
            self.assertNotIn("History", z.namelist())
        export_workspace(self.user, self.root / "with.zip", history=True)
        restore_workspace(self.root / "with.zip", self.restored)
        db = sqlite3.connect(self.restored / "Default/History")
        try:
            self.assertEqual(db.execute("SELECT url FROM urls").fetchone(), ("https://test/",))
        finally:
            db.close()

    def test_refuses_occupied_root_and_partial_sessions(self):
        (self.user / "lockfile").touch()
        with self.assertRaises(OSError):
            export_workspace(self.user, self.archive)
        self.assertFalse(self.archive.exists())
        (self.user / "lockfile").unlink()
        (self.sessions / "Session_13400000000000001").write_bytes(self.native[:-1])
        with self.assertRaises(ValueError):
            export_workspace(self.user, self.archive)
        self.assertFalse(self.archive.exists())

    def test_a_self_consistent_zip_cannot_install_extra_preferences(self):
        export_workspace(self.user, self.archive)
        altered = self.root / "altered.zip"
        import hashlib
        with zipfile.ZipFile(self.archive) as original, zipfile.ZipFile(altered, "w") as bad:
            document = json.loads(original.read("Preferences"))
            document["proxy"] = {"mode": "fixed_servers"}
            replacement = json.dumps(document).encode()
            manifest = json.loads(original.read("manifest.json"))
            manifest["sha256"]["Preferences"] = hashlib.sha256(replacement).hexdigest()
            for name in original.namelist():
                if name == "Preferences":
                    bad.writestr(name, replacement)
                elif name == "manifest.json":
                    bad.writestr(name, json.dumps(manifest))
                else:
                    bad.writestr(name, original.read(name))
        with self.assertRaises(ValueError):
            restore_workspace(altered, self.restored)
        self.assertFalse(self.restored.exists())

    def test_rejects_modified_payload_and_unsafe_member(self):
        export_workspace(self.user, self.archive)
        for variation in ("changed", "traversal"):
            path = self.root / f"{variation}.zip"
            with zipfile.ZipFile(self.archive) as original, zipfile.ZipFile(path, "w") as bad:
                for name in original.namelist():
                    data = original.read(name)
                    if variation == "changed" and name == "Bookmarks":
                        data += b" "
                    bad.writestr(name, data)
                if variation == "traversal":
                    bad.writestr("../outside", b"x")
            with self.assertRaises(ValueError):
                restore_workspace(path, self.restored)
            self.assertFalse(self.restored.exists())
            self.assertFalse((self.root / "outside").exists())
