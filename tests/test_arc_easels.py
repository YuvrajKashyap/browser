import json
from pathlib import Path
import stat
import tempfile
import unittest
from zipfile import ZipFile, ZipInfo

from tools.arc_easels import preview_easels, save_easels


class EaselCollectionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "input.zip"
        self.scratch = self.root / "preview"
        self.scratch.mkdir()

    def test_preserves_pages_and_assets_without_extracting_or_rendering(self):
        with ZipFile(self.source, "w") as data:
            data.writestr("Collection/Home.htm", "<script>throw Error('must stay inert')</script>")
            data.writestr("Collection/日本語.html", "<img src='assets/image.png'>")
            data.writestr("Collection/assets/image.png", bytes(range(16)))
        original = self.source.read_bytes()
        parsed = preview_easels(self.source, self.scratch)
        self.source.write_bytes(b"original changed later")
        folder = self.root / "collection"
        archive = save_easels(parsed, folder)
        self.assertEqual(archive.read_bytes(), original)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["Arc Easels.zip", "Inventory.json"])
        inventory = json.loads((folder / "Inventory.json").read_bytes())
        self.assertEqual(inventory["pages"], ["Collection/Home.htm", "Collection/日本語.html"])
        self.assertEqual(inventory["files"][-1]["bytes"], 16)
        with self.assertRaises(FileExistsError):
            save_easels(parsed, folder)
        parsed.archive.write_bytes(b"damaged preview")
        with self.assertRaisesRegex(ValueError, "differs"):
            save_easels(parsed, self.root / "failed")
        self.assertFalse((self.root / "failed").exists())

    def test_rejects_unsafe_ambiguous_or_unrelated_archives(self):
        link = ZipInfo("Easel.html")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for index, names in enumerate((["../bad.html"], ["A.html", "a.HTML"], ["A.html", "A.html/child"],
                                       ["file.html:stream"], ["sub/CON.html"], ["no-web-pages.txt"], [link])):
            with self.subTest(case=index):
                with ZipFile(self.source, "w") as data:
                    for name in names:
                        data.writestr(name, b"fixture")
                scratch = self.scratch / str(index)
                scratch.mkdir()
                with self.assertRaises(ValueError):
                    preview_easels(self.source, scratch)
