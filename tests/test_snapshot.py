import unittest
from tools.arc_snapshot import pairs

class ArcPairsTest(unittest.TestCase):
    def test_order_and_duplicate_ids(self):
        self.assertEqual(list(pairs(["b", {}, "a", {}])), ["b", "a"])
        with self.assertRaises(ValueError):
            pairs(["b", {}, "b", {}])
    def test_truncated_pair(self):
        with self.assertRaises(ValueError):
            pairs(["orphan"])

class RestoreTest(unittest.TestCase):
    def test_round_trip_and_no_overwrite(self):
        import json
        import tempfile
        from pathlib import Path
        from tools.arc_snapshot import snapshot, restore
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "StorableSidebar.json"
            data = {"sidebar": {"containers": [{}, {"spaces": [], "items": []}]}}
            source.write_text(json.dumps(data))
            archive = root / "workspace.zip"
            report = snapshot(root, archive)
            self.assertIn("StorableWindows.json", report["missing"])
            target = root / "recovered"
            restore(archive, target)
            self.assertEqual(source.read_bytes(), (target / source.name).read_bytes())
            with self.assertRaises(FileExistsError):
                restore(archive, target)

    def test_partial_item_section_round_trips_unknown_records(self):
        import json
        import tempfile
        from pathlib import Path
        from tools.arc_snapshot import snapshot, restore

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "StorableSidebar.json"
            section = {"items": ["future", {"unrecognized": True}]}
            source.write_text(json.dumps({"sidebar": {"containers": [section]}}))
            archive = root / "workspace.zip"
            report = snapshot(root, archive)
            self.assertEqual(report["containers"], [{"spaces": 0, "items": 1, "tabs": 0}])
            restore(archive, root / "recovered")
            self.assertEqual(source.read_bytes(), (root / "recovered" / source.name).read_bytes())
