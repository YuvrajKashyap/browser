import json
import tempfile
import unittest
from pathlib import Path

from tools.arc_migrate import preview, stage


class ArcMarkdownTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "Arc Data Export.md"
        self.scratch = self.root / "preview"
        self.scratch.mkdir()

    def test_rejects_an_unrecognized_document(self):
        self.source.write_text("My notes\n[Example](https://example.test/)", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Arc.*Markdown"):
            preview(self.source, self.scratch)

    def test_windows_export_keeps_spaces_duplicate_links_and_original_bytes(self):
        url = "https://example.test/wiki/A_(B)?x=%C3%A9&x=2"
        source = f"# Studio\r\n\r\n## Favorites\r\n- {url}\r\n- {url}\r\n\r\n# 空\r\n\r\n## Favorites\r\n"
        original = source.encode("utf-8-sig")
        self.source.write_bytes(original)
        frozen = preview(self.source, self.scratch)
        card, = frozen.cards
        self.assertEqual(card["spaces"], ["Studio", "空"])
        self.assertEqual((card["favorites"], card["pins"], card["held_sidebar"]), (0, 2, 0))
        self.assertEqual(self.source.read_bytes(), original)
        destination = self.root / "migration"
        profile, = stage(frozen, destination, [1])
        transfer = json.loads((profile / "Browsr import.json").read_bytes())
        self.assertEqual([tab["home"] for tab in transfer["tabs"]], [url, url])
        self.assertEqual(len({tab["source"] for tab in transfer["tabs"]}), 2)
        self.assertEqual((destination / "Arc Data Export.md").read_bytes(), original)
        self.assertEqual(json.loads((destination / "Import summary.json").read_bytes())["notes"], frozen.notes)

    def test_explicit_nesting_and_unknown_or_unsafe_content_are_accounted_for(self):
        self.source.write_text("# Design\n## Pinned Tabs\n- **Folder**\n  - **Nested**\n"
                               r"    - [Named \[α\]](https://example.test/\(one\))" "\n- javascript:alert(1)\n"
                               "## Unknown role\n- https://example.test/ambiguous\n"
                               "## Today Tabs\n- https://example.test/today\n", encoding="utf-8")
        frozen = preview(self.source, self.scratch)
        card, = frozen.cards
        self.assertEqual((card["pins"], card["today"], card["folders"], card["held_sidebar"]), (1, 1, 2, 3))
        transfer, = frozen.transfers
        nodes = transfer["hierarchy"]["items"]
        self.assertEqual(nodes["markdown-line-3"]["children"], ["markdown-line-4"])
        self.assertEqual(nodes["markdown-line-4"]["children"], ["markdown-line-5"])
        self.assertEqual(transfer["tabs"][0]["title"], "Named [α]")
        self.assertEqual(transfer["tabs"][0]["home"], "https://example.test/(one)")
        self.assertEqual(set(transfer["held"]), {"markdown-line-6", "markdown-line-7", "markdown-line-8"})
