import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from tools.arc_history_transfer import stage_chromium_files


class ChromiumFilesTest(unittest.TestCase):
    def test_captures_wal_visits_and_bookmarks_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source"
            target = Path(folder) / "stage"
            source.mkdir()
            target.mkdir()
            bookmarks = {"roots": {"bookmark_bar": {"type": "folder", "children": [
                {"type": "url", "url": "https://example.org/", "name": "Example"}]}}}
            (source / "Bookmarks").write_text(json.dumps(bookmarks), encoding="utf-8")
            db = sqlite3.connect(source / "History")
            self.addCleanup(db.close)
            try:
                db.execute("PRAGMA journal_mode=WAL")
                for table in ("urls", "visits", "downloads"):
                    db.execute(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY)")
                    db.execute(f"INSERT INTO {table} VALUES(1)")
                db.commit()
                expected = {"bookmarks": 1, "history_pages": 1, "visits": 1, "downloads": 1}
                self.assertEqual(stage_chromium_files(source, target), expected)
                self.assertEqual((target / "Default/Bookmarks").read_bytes(), (source / "Bookmarks").read_bytes())
                with self.assertRaises(FileExistsError):
                    stage_chromium_files(source, target)
            finally:
                db.close()
