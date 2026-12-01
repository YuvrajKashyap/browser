import tempfile
from pathlib import Path
import unittest

from tools.arc_import import inspect_workspace
from tools.arc_transfer import build_transfer, write_transfer


class TransferTest(unittest.TestCase):
    def test_keeps_order_distinct_pins_and_inert_archive(self):
        row = {"data": {"tab": {"savedURL": "https://example.org/"}}}
        source = {"spaces": ["s", {"profile": {"default": {}}, "title": "Work",
                                    "containerIDs": [{"pinned": {}}, "root"]}],
                  "items": ["root", {"childrenIds": ["b", "a", "bad"]}, "a", row, "b", row,
                            "bad", {"data": {"tab": {"savedURL": "javascript:void(0)"}}}]}
        workspace = inspect_workspace({"sidebar": {"containers": [source]}}, None)
        result = build_transfer(workspace, "s")
        self.assertEqual([t["source"] for t in result["tabs"]], ["b", "a"])
        self.assertTrue(all(t["kind"] == "pin" for t in result["tabs"]))
        self.assertIn("bad", result["held"])
        self.assertEqual(result["active"], result["spaces"][0]["id"])
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "transfer.json"
            write_transfer(path, result)
            with self.assertRaises(FileExistsError):
                write_transfer(path, result)

    def test_source_profiles_stay_separate(self):
        source = {"spaces": ["a", {"profile": {"default": {}}},
                             "b", {"profile": {"custom": {"id": "2"}}}], "items": []}
        workspace = inspect_workspace({"sidebar": {"containers": [source]}}, None)
        self.assertEqual([s["source"] for s in build_transfer(workspace, "b")["spaces"]], ["b"])

    def test_translates_arc_space_tint_and_keeps_source_icon(self):
        info = {"iconType": {"icon": "★"}, "windowTheme": {"primaryColorPalette": {
            "midTone": {"red": 0, "green": 0.5, "blue": 1}}}}
        w = inspect_workspace({"sidebar": {"containers": [{"spaces": ["s", {
            "customInfo": info}], "items": []}]}}, None)
        space = build_transfer(w, "s")["spaces"][0]
        self.assertEqual(space["color"], -16744193)
        self.assertEqual(space["icon"], "★")

    def test_import_keeps_focused_windows_sidebar_width(self):
        w = inspect_workspace({"sidebar": {"containers": [{"spaces": ["s", {}]}]}},
                              None, {"windows": [{"id": "w", "focusedSpaceID": "s",
                                                   "sidebarWidth": 221.98, "sidebarMode": "anchored"}]})
        self.assertEqual(build_transfer(w, "s")["sidebar"], {"width": 222, "collapsed": False})

    def test_without_space_selects_only_an_unambiguous_profile(self):
        rows = ["first", {"profile": {"default": {}}}, "other", {"profile": {"default": {}}}]
        w = inspect_workspace({"sidebar": {"containers": [{"spaces": rows}]}}, None)
        self.assertEqual(len(build_transfer(w)["spaces"]), 2)
        w["spaces"][1]["profile"] = {"custom": {}}
        with self.assertRaisesRegex(ValueError, "Choose a source profile"):
            build_transfer(w)
