import tempfile
from pathlib import Path
import unittest

from tools.arc_import import inspect_workspace
from tools.arc_transfer import archive_transfer, build_transfer, write_transfer


class TransferTest(unittest.TestCase):
    def test_only_explicit_arc_audio_modes_change_imported_tabs(self):
        modes = ["mute", "allowAudio", "future", None]
        items = ["root", {"childrenIds": list("abcd")}]
        for key, mode in zip("abcd", modes):
            items.extend([key, {"isUnread": True, "data": {"tab": {
                "savedURL": "https://example.org/", "savedMuteStatus": mode,
                "timeLastActiveAt": 1.0}}}])
        state = inspect_workspace({"sidebar": {"containers": [{"spaces": ["s", {
            "containerIDs": [{"pinned": {}}, "root"]}], "items": items}]}}, None)
        transfer = build_transfer(state, "s")
        self.assertEqual([tab.get("muted") for tab in transfer["tabs"]],
                         [True, False, None, None])
        self.assertTrue(state["items"]["a"]["isUnread"])
        self.assertTrue(transfer["hierarchy"]["items"]["a"]["sourceUnread"])
        self.assertEqual(transfer["tabs"][0]["sourceLastActiveAt"], 1.0)
        self.assertTrue(all("last_seen_ms" not in tab for tab in transfer["tabs"]))

    def test_archive_maps_known_internal_pages_and_holds_other_local_schemes(self):
        addresses = ["about:blank", "arc://history/", "arc://extensions/?id=" + "a" * 32,
                     "arc://quit/", "arc://history.example/", "file:///private.txt", "javascript:void(0)"]
        rows = [{"id": str(i), "item": {"home": address}} for i, address in enumerate(addresses)]
        records, status = archive_transfer(rows, {}, None)
        self.assertEqual([entry["url"] for entry in records], [
            "about:blank", "chrome://history/", "chrome://extensions/?id=" + "a" * 32])
        self.assertEqual(records[1]["source_url"], "arc://history/")
        self.assertEqual(list(status.values()).count("held"), 4)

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
                                                   "sidebarWidth": 221.98, "sidebarMode": "anchored",
                                                   "platformData": {"windowMetrics": {"isMaximized": True,
                                                       "lastLogicalSize": {"width": 1450.1, "height": 900}}}}]})
        self.assertEqual(build_transfer(w, "s")["sidebar"], {"width": 222, "collapsed": False})
        saved = build_transfer(w, "s")["windows"][0]
        self.assertIs(saved["maximized"], True)
        self.assertEqual(saved["size"], {"width": 1450, "height": 900})

    def test_populated_space_keeps_absent_selection_and_theme_opacity(self):
        info = {"windowTheme": {"primaryColorPalette": {"shaded": {
            "red": 0, "green": 0.5, "blue": 1, "alpha": 0.35}}}}
        source = {"spaces": ["s", {"customInfo": info, "containerIDs": ["pinned", "pins"]}],
                  "items": ["pins", {"childrenIds": ["page"]}, "page", {
                      "data": {"tab": {"savedURL": "https://example.org/"}}}]}
        windows = {"windows": [{"id": "first", "focusedSpaceID": "s"}]}
        workspace = inspect_workspace({"sidebar": {"containers": [source]}}, None, windows)
        result = build_transfer(workspace, "s")
        self.assertEqual([tab["kind"] for tab in result["tabs"]], ["pin"])
        self.assertEqual(result["spaces"][0]["theme_opacity"], 35)
        self.assertIsNone(result["selected"])
        self.assertIsNone(result["windows"][0]["selected"])

    def test_import_preserves_space_emoji_and_focused_favorite(self):
        row = {"data": {"tab": {"savedURL": "https://example.org/"}}}
        source = {"spaces": ["a", {"customInfo": {"iconType": {"emoji_v2": "👩‍💻", "emoji": 128105}}},
                             "b", {"customInfo": {"iconType": {"emoji": 127891}}}],
                  "topAppsContainerIDs": [None, "tiles"],
                  "items": ["tiles", {"childrenIds": ["first", "second"]}, "first", row, "second", row]}
        window = {"id": "w", "focusedSpaceID": "b", "contents": {
            "splitViewState": {"focusedContentID": "pane", "windowContentIDs": ["pane"]},
            "windowContentSidebarItemMap": {"keysToValues": ["pane", "second"]}}}
        workspace = inspect_workspace({"sidebar": {"containers": [source]}}, None, {"windows": [window]})
        result = build_transfer(workspace)
        self.assertEqual([s["icon"] for s in result["spaces"]], ["👩‍💻", "🎓"])
        self.assertEqual(result["selected"], "second")

    def test_without_space_selects_only_an_unambiguous_profile(self):
        rows = ["first", {"profile": {"default": {}}}, "other", {"profile": {"default": {}}}]
        w = inspect_workspace({"sidebar": {"containers": [{"spaces": rows}]}}, None)
        self.assertEqual(len(build_transfer(w)["spaces"]), 2)
        w["spaces"][1]["profile"] = {"custom": {}}
        with self.assertRaisesRegex(ValueError, "Choose a source profile"):
            build_transfer(w)
