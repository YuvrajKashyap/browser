import unittest

from tools.arc_import import inspect_workspace


class ArcImportTest(unittest.TestCase):
    def test_keeps_two_placements_of_one_url_and_reports_missing_child(self):
        tab = {"data": {"tab": {"savedURL": "https://example.org/", "savedTitle": "Example"}}}
        root = {"childrenIds": ["b", "a", "gone"], "data": {"itemContainer": {}}}
        source = {"spaces": ["s", {"containerIDs": ["pinned", "r"]}],
                  "items": ["a", tab, "b", tab, "r", root]}
        state = inspect_workspace({"sidebar": {"containers": [{}, source]}}, None)
        self.assertEqual(state["items"]["r"]["children"], ["b", "a", "gone"])
        self.assertEqual(state["spaces"][0]["roots"], [{"kind": "pinned", "item": "r"}])
        self.assertEqual(state["issues"][0]["target"], "gone")
        self.assertEqual(state["items"]["a"]["home"], state["items"]["b"]["home"])

    def test_duplicate_identity_stops_import(self):
        source = {"items": ["a", {}, "a", {}], "spaces": []}
        with self.assertRaises(ValueError):
            inspect_workspace({"sidebar": {"containers": [source]}}, None)
