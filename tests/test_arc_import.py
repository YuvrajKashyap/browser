import unittest

from tools.arc_import import inspect_workspace
from tools.arc_transfer import build_transfer


class ArcImportTest(unittest.TestCase):
    def test_parent_only_legacy_pins_append_after_listed_children(self):
        def tab(identity, parent, **metadata):
            return {"id": identity, "parentID": parent, "data": {"tab": {
                "savedURL": "https://example.test/" + identity, **metadata}}}

        records = [
            {"id": "pins", "childrenIds": ["folder"]}, {"id": "loose", "childrenIds": ["explicit"]},
            {"id": "folder", "data": {"list": {}}, "childrenIds": ["one"]},
            tab("two", "folder", savedMuteStatus="mute"), tab("three", "folder", savedMuteStatus="allowAudio"),
            tab("one", "folder"), tab("explicit", "folder"), tab("archived", "loose")]
        for modern in (True, False):
            with self.subTest(modern=modern):
                space = {"id": "home", ("newContainerIDs" if modern else "containerIDs"):
                         ([{"pinned": {}}, "pins", {"unpinned": {}}, "loose"] if modern else
                          ["pinned", "pins", "unpinned", "loose"])}
                block = {"spaces": [space] if modern else ["home", space], "items": records if modern else
                         [v for r in records for v in (r["id"], r)]}
                transfer = build_transfer(inspect_workspace({"sidebar": {"containers": [block]}}, None))
                self.assertEqual(transfer["hierarchy"]["items"]["folder"]["children"], ["one", "two", "three"])
                self.assertEqual(transfer["record_status"]["archived"], "unassigned")
                self.assertEqual([(t["source"], t["kind"], t.get("muted")) for t in transfer["tabs"]],
                                 [("one", "pin", None), ("two", "pin", True), ("three", "pin", False),
                                  ("explicit", "today", None)])
                self.assertEqual(transfer["selected"], None)
                self.assertEqual(transfer["tabs"][0]["url"], transfer["tabs"][0]["home"])

    def test_id_bearing_record_lists_and_mixed_container_eras(self):
        sidebar = {"sidebar": {"containers": [{
            "spaces": [{"id": "work", "newContainerIDs": [{"pinned": {}}, "pins"],
                        "containerIDs": ["pinned", "pins", "unpinned", "today"]}],
            "items": [{"id": "pins", "childrenIds": []}, {"id": "today", "childrenIds": []}],
        }]}}
        result = inspect_workspace(sidebar, None)
        self.assertEqual(result["spaces"][0]["roots"],
                         [{"kind": {"pinned": {}}, "item": "pins"}, {"kind": "unpinned", "item": "today"}])
        self.assertEqual(list(result["items"]), ["pins", "today"])
        self.assertEqual(result["issues"], [])
        sidebar["sidebar"]["containers"][0]["items"].append({"id": "today"})
        with self.assertRaises(ValueError):
            inspect_workspace(sidebar, None)

    def test_keeps_split_and_unknown_item_payloads_for_recovery(self):
        split = {"paneIDs": ["left", "right"], "orientation": "horizontal"}
        widget = {"url": "https://example.org", "options": {"color": "blue"}}
        source = {"items": ["split", {"data": {"splitView": split}},
                            "future", {"data": {"newWidget": widget}, "isUnread": True}]}
        state = inspect_workspace({"sidebar": {"containers": [source]}}, None)
        self.assertEqual(state["items"]["split"]["data"], {"splitView": split})
        self.assertEqual(state["items"]["future"]["data"], {"newWidget": widget})
        self.assertTrue(state["items"]["future"]["isUnread"])
        self.assertEqual(state["spaces"], [])

    def test_malformed_child_list_is_reported_without_losing_other_items(self):
        source = {"items": ["bad", {"childrenIds": "ab"}, "ok", {"childrenIds": []}], "spaces": []}
        state = inspect_workspace({"sidebar": {"containers": [source]}}, None)
        self.assertIn("ok", state["items"])
        self.assertEqual(state["issues"], [{"reason": "invalid child list", "owner": "bad"}])

    def test_windows_keep_independent_space_focus_and_pane_order(self):
        source = {"spaces": ["s", {}], "items": []}
        windows = {"windows": [
            {"id": "w1", "focusedSpaceID": "s", "sidebarWidth": 228,
             "contents": {"windowContents": ["p2", {"id": "p2"}, "p1", {"id": "p1"}],
                          "splitViewState": {"windowContentIDs": ["p1", "p2"], "focusedContentID": "p2"}}},
            {"id": "w2", "focusedSpaceID": "lost"}]}
        state = inspect_workspace({"sidebar": {"containers": [source]}}, None, windows)
        first, second = state["windows"]
        self.assertEqual((first["panes"], first["focusedPane"]), (["p1", "p2"], "p2"))
        self.assertEqual(first["sidebarWidth"], 228)
        self.assertEqual(second["space"], "lost")
        self.assertEqual(state["issues"], [{"reason": "missing Space", "owner": "w2", "target": "lost"}])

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

    def test_favorites_mapping_can_live_in_its_own_section(self):
        sections = [{"items": ["r", {}]}, {"topAppsContainerIDs": [{"default": {}}, "r"]}]
        state = inspect_workspace({"sidebar": {"containers": sections}}, None)
        self.assertEqual(state["favorites"], [{"kind": {"default": {}}, "item": "r"}])
        self.assertEqual(state["issues"], [])

    def test_unknown_window_space_and_archive_fields_survive_preview(self):
        source = {"spaces": ["s", {"futureSpace": 12}], "items": []}
        archive = {"items": ["a", {"futureArchive": 42, "sidebarItem": {}}]}
        windows = {"windows": [{"id": "w", "futureWindow": 17}]}
        state = inspect_workspace({"sidebar": {"containers": [source]}}, archive, windows)
        self.assertEqual(state["spaces"][0]["futureSpace"], 12)
        self.assertEqual(state["archive"][0]["futureArchive"], 42)
        self.assertEqual(state["windows"][0]["futureWindow"], 17)

    def test_duplicate_identity_stops_import(self):
        source = {"items": ["a", {}, "a", {}], "spaces": []}
        with self.assertRaises(ValueError):
            inspect_workspace({"sidebar": {"containers": [source]}}, None)

    def test_a_cycle_is_reported_without_recursion(self):
        items = []
        for i in range(1500):
            items.extend([str(i), {"childrenIds": [str((i + 1) % 1500)],
                                   "data": {"itemContainer": {}}}])
        source = {"spaces": [], "items": items}
        state = inspect_workspace({"sidebar": {"containers": [source]}}, None)
        self.assertEqual(len(state["items"]), 1500)
        self.assertEqual(state["issues"], [{"reason": "cycle", "owner": "1499", "target": "0"}])

    def test_archive_is_kept_separate_from_live_items(self):
        row = {"data": {"tab": {"savedURL": "https://example.org/"}}}
        archive = {"items": ["archived", {"archivedAt": 123, "source": {"space": "s"},
                                          "sidebarItem": row}]}
        state = inspect_workspace({"sidebar": {"containers": [{"spaces": [], "items": []}]}}, archive)
        self.assertEqual(state["items"], {})
        self.assertEqual(state["archive"][0]["item"]["home"], "https://example.org/")
        self.assertEqual(state["archive"][0]["archivedAt"], 123)
