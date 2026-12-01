import unittest

from tools.arc_import import inspect_workspace
from tools.arc_transfer import build_transfer


class ArcWindowTransferTest(unittest.TestCase):
    def workspace(self):
        def window(identity, space, refs, selected, mode):
            return {"id": identity, "focusedSpaceID": space, "sidebarMode": mode,
                    "contents": {"windowContentSidebarItemMap": {"keysToValues": refs},
                                 "splitViewState": {"focusedContentID": selected,
                                                    "windowContentIDs": refs[::2]}}}
        windows = [window("left", "a", ["x", "one", "also", "both"], "x", "anchored"),
                   window("right", "b", ["y", "two", "f", "fav", "also", "both"], "f", "unanchored"),
                   window("foreign", "c", [], "", "anchored")]
        items = {"fa": {"childrenIds": ["fav"]}, "pa": {"childrenIds": ["pin"]},
                 "oa": {"childrenIds": ["one", "both", "unmapped-a"]},
                 "ob": {"childrenIds": ["two", "unmapped-b"]}, "oc": {"childrenIds": ["secret"]}}
        for key in ("fav", "pin", "one", "two", "both", "unmapped-a", "unmapped-b", "secret"):
            items[key] = {"data": {"tab": {"savedURL": "https://example.org/same"}}}
        source = {"spaces": ["a", {"profile": "home", "containerIDs": ["pinned", "pa", "unpinned", "oa"]},
                             "b", {"profile": "home", "containerIDs": ["unpinned", "ob"]},
                             "c", {"profile": "work", "containerIDs": ["unpinned", "oc"]}],
                  "topAppsContainerIDs": ["home", "fa"],
                  "items": [v for pair in items.items() for v in pair]}
        return inspect_workspace({"sidebar": {"containers": [source]}}, None, {"windows": windows})

    def test_focused_spaces_favorites_and_distinct_ordinary_tabs(self):
        result = build_transfer(self.workspace(), "a")
        left, right = result["windows"]
        self.assertEqual([w["source"] for w in result["windows"]], ["left", "right"])
        self.assertEqual([w["active"] for w in result["windows"]], [s["id"] for s in result["spaces"]])
        self.assertEqual([w["selected"] for w in result["windows"]], ["one", "fav"])
        self.assertEqual(left["today"], ["one", "both", "unmapped-a"])
        self.assertEqual(right["today"], ["both", "two", "unmapped-b"])
        self.assertFalse(left["sidebar"]["collapsed"])
        self.assertTrue(right["sidebar"]["collapsed"])
        self.assertEqual(result["selected"], "one")
        self.assertEqual(len(result["tabs"]), 7)
        self.assertEqual(result["window_allocation"]["inferred"], 2)
        self.assertEqual(result["window_allocation"]["shared_views"], 1)

    def test_missing_windows_keeps_ordinary_tabs_and_legacy_layout(self):
        workspace = self.workspace()
        workspace["windows"] = []
        result = build_transfer(workspace, "b")
        self.assertEqual(result["windows"], [])
        self.assertIsNone(result["selected"])
        self.assertEqual(len(result["tabs"]), 7)

    def test_active_space_has_priority_over_cross_space_focus(self):
        workspace = self.workspace()
        workspace["windows"][1]["focusedPane"] = "also"
        result = build_transfer(workspace, "b")
        self.assertIsNone(result["windows"][1]["selected"])
