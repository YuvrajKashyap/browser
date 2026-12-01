import unittest
from tests import test_arc_hierarchy
from tools.arc_transfer import build_transfer


class SplitTransferTest(unittest.TestCase):
    def setUp(self):
        fixture = test_arc_hierarchy.HierarchyTransferTest()
        fixture.setUp()
        self.workspace = fixture.workspace

    def test_folder_pair_has_stable_pane_order_and_visual_data(self):
        self.workspace["items"]["pair"]["data"]["splitView"] = {"orientation": "vertical", "ratio": 0.4}
        result = build_transfer(self.workspace, "home")
        self.assertEqual(result["split_pairs"], [{"source": "pair", "members": ["right", "left"],
                                                 "layout": "stacked", "ratio": 0.4}])

    def test_keyed_source_width_factors_follow_the_first_pane(self):
        self.workspace["items"]["pair"]["data"]["splitView"] = {
            "layoutOrientation": {"vertical": {}}, "itemWidthFactors": ["left", 2, "right", 3]}
        split, = build_transfer(self.workspace, "home")["split_pairs"]
        self.assertEqual((split["layout"], split["ratio"]), ("stacked", 0.6))

    def test_nested_split_falls_back_with_every_tab_present(self):
        self.workspace["items"]["folder"].update(kind="splitView", data={"splitView": {}})
        result = build_transfer(self.workspace, "home")
        self.assertEqual(result["split_pairs"], [])
        self.assertEqual(set(result["split_fallbacks"]), {"folder", "pair"})
        self.assertEqual([t["source"] for t in result["tabs"]], ["right", "left"])

    def test_unknown_orientation_stays_flat(self):
        self.workspace["items"]["pair"]["data"]["splitView"] = {"axis": "radial"}
        result = build_transfer(self.workspace, "home")
        self.assertEqual(result["split_pairs"], [])
        self.assertIn("pair", result["split_fallbacks"])
        self.assertEqual(len(result["tabs"]), 2)

    def test_visible_pane_order_and_focused_tab_are_independent(self):
        self.workspace["windows"] = [{"id":"w", "space":"home", "panes":["one","two"],
             "focusedPane":"two", "sidebarItemMap":{"keysToValues":["two","right","one","left"]}}]
        result = build_transfer(self.workspace, "home")
        self.assertEqual(result["windows"][0]["visible_pair"], ["left","right"])
        self.assertEqual(result["windows"][0]["selected"], "right")
