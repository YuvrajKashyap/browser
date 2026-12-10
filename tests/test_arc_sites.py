"""Tests use private synthetic data only."""
import base64
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class SiteImport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.arc = self.root / "Arc"
        self.profile = self.arc / "User Data/Default"
        self.network = self.profile / "Network"
        self.network.mkdir(parents=True)
        self.dest = self.root / "new"
        self.dest.mkdir()
        self.state = self.profile.parent / "Local State"
        self.state.write_text(json.dumps({"os_crypt": {"encrypted_key": base64.b64encode(
            b"DPAPI" + b"fixture"*10).decode()}, "private": "excluded"}))
        db = sqlite3.connect(self.network / "Cookies")
        db.executescript("CREATE TABLE meta(key TEXT,value TEXT); INSERT INTO meta VALUES('version','24');"
                         "CREATE TABLE cookies(value TEXT,encrypted_value BLOB,is_persistent INTEGER,expires_utc INTEGER);")
        db.executemany("INSERT INTO cookies VALUES(?,?,?,?)", [
            ("", b"v10"+b"a"*70, 1, 20000000000000000),
            ("", b"v20"+b"b"*70, 1, 20000000000000000),
            ("", b"v10"+b"c"*70, 1, 1),
            ("", b"v10"+b"d"*70, 0, 0),
            ("clear", b"", 1, 20000000000000000)])
        db.commit()
        db.close()

    def test_only_compatible_persistent_rows(self):
        from tools.arc_sites import stage_sites
        report = stage_sites(self.profile, self.dest)
        self.assertEqual(report, {"copied": 1, "skipped": 4})
        self.assertEqual(list(json.loads((self.dest/"Local State").read_bytes())), ["os_crypt"])
        db = sqlite3.connect(self.dest/"Default/Network/Cookies")
        self.assertEqual(db.execute("SELECT count(*) FROM cookies").fetchone(), (1,))
        db.close()
        self.assertNotIn(b"clear", (self.dest/"Default/Network/Cookies").read_bytes())
        with self.assertRaises((FileExistsError, ValueError)):
            stage_sites(self.profile, self.dest)

    def test_reject_external_and_changed_sources(self):
        from tools.arc_sites import stage_sites, eligible
        self.assertFalse(eligible(self.arc))
        (self.network/"Cookies-wal").write_bytes(b"pending")
        with self.assertRaises(ValueError):
            stage_sites(self.profile, self.dest)
        self.assertFalse((self.dest/"Local State").exists())
