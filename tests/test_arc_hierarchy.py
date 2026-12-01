import unittest

from tools.arc_import import inspect_workspace
from tools.arc_transfer import build_transfer


class HierarchyTransferTest(unittest.TestCase):
    def setUp(self):
        def tab(url):
            return {"data": {"tab": {"savedURL": url}}}

        pin = tab("https://example.org/")
        items = {
            "root": {"childrenIds": ["empty", "folder"]},
            "empty": {"title": "Empty", "data": {"list": {}}},
            "folder": {"title": "Research", "data": {"list": {}}, "childrenIds": ["pair"]},
            "pair": {"data": {"splitView": {"axis": "horizontal"}}, "childrenIds": ["right", "left"]},
            "left": pin, "right": pin,
            "favorites": {"childrenIds": ["bad", "gone"]},
            "bad": tab("about:blank"),
            "foreign": {"childrenIds": ["other"]}, "other": pin,
            "strange": {"childrenIds": ["legacy"]}, "legacy": pin,
            "orphan": pin,
        }
        section = {
            "spaces": ["home", {"profile": "home", "containerIDs": ["pinned", "root", "older", "strange"]},
                       "work", {"profile": "work", "containerIDs": ["pinned", "foreign"]}],
            "topAppsContainerIDs": ["home", "favorites"],
            "items": [value for pair in items.items() for value in pair],
        }
        self.workspace = inspect_workspace({"sidebar": {"containers": [section]}}, None)

    def test_nested_split_order_and_empty_folder_survive_staging(self):
        result = build_transfer(self.workspace, "home")
        self.assertIn("hierarchy", result)
        tree = result["hierarchy"]
        self.assertEqual([s["root"] for s in tree["sections"]], ["favorites", "root"])
        self.assertIsNone(tree["sections"][0]["space"])
        self.assertEqual(tree["sections"][1]["space"], result["active"])
        nodes = tree["items"]
        self.assertEqual(nodes["root"]["children"], ["empty", "folder"])
        self.assertEqual(nodes["empty"]["kind"], "folder")
        self.assertEqual(nodes["empty"]["children"], [])
        self.assertEqual(nodes["folder"]["title"], "Research")
        self.assertEqual(nodes["folder"]["children"], ["pair"])
        self.assertEqual(nodes["pair"]["kind"], "split")
        self.assertEqual(nodes["pair"]["layout"], {"axis": "horizontal"})
        self.assertEqual(nodes["pair"]["children"], ["right", "left"])
        self.assertEqual([tab["source"] for tab in result["tabs"]], ["right", "left"])

    def test_every_source_record_has_one_disposition_and_missing_refs_are_separate(self):
        result = build_transfer(self.workspace, "home")
        self.assertIn("record_status", result)
        status = result["record_status"]
        self.assertEqual(set(status), set(self.workspace["items"]))
        for key in ["root", "empty", "folder", "pair", "favorites"]:
            self.assertEqual(status[key], "hierarchy")
        self.assertEqual(status["left"], "tab")
        self.assertEqual(status["bad"], "held")
        self.assertEqual(status["foreign"], "other_profile")
        self.assertEqual(status["other"], "other_profile")
        self.assertEqual(status["legacy"], "unknown_section")
        self.assertEqual(status["orphan"], "unassigned")
        self.assertEqual(result["held"]["gone"], "missing source record")

    def test_duplicate_edges_and_cycles_terminate_and_are_reported(self):
        self.workspace["items"]["pair"]["children"] += ["folder", "left"]
        result = build_transfer(self.workspace, "home")
        self.assertIn("hierarchy", result)
        self.assertEqual(result["hierarchy"]["items"]["pair"]["children"], ["right", "left"])
        self.assertEqual([(edge["parent"], edge["child"]) for edge in result["hierarchy"]["omitted_edges"]],
                         [("favorites", "gone"), ("pair", "folder"), ("pair", "left")])

    def test_archive_stays_inert_ordered_and_scoped_to_its_source_profile(self):
        def archived(key, space):
            return {"id": key, "source": {"space": {"_0": space}} if space else {"unknown": {}},
                    "archivedAt": 100.125, "reason": "manual",
                    "item": {"kind": "tab", "title": key, "home": "https://example.org/closed"}}

        self.workspace["archive"] = [archived("second", "home"), archived("private", "work"),
                                     archived("first", "home"), archived("uncertain", None)]
        result = build_transfer(self.workspace, "home")
        self.assertIn("archive", result)
        self.assertEqual([entry["source"] for entry in result["archive"]], ["second", "first"])
        self.assertEqual(result["archive"][0]["archivedAt"], 100.125)
        self.assertEqual(result["archive"][0]["reason"], "manual")
        self.assertEqual(result["archive"][0]["space"], "home")
        self.assertEqual(result["archive_status"]["private"], "other_profile")
        self.assertEqual(result["archive_status"]["uncertain"], "unassigned")
        self.assertNotIn("second", {entry["source"] for entry in result["tabs"]})
        self.workspace["spaces"].pop()
        result = build_transfer(self.workspace, "home")
        self.assertEqual(result["archive_status"]["uncertain"], "archive")
