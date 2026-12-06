import base64
import hashlib
from pathlib import Path
import tempfile
import unittest

from tools.arc_icons import add_sidebar_icons


class IconTransferTest(unittest.TestCase):
    def test_zip_preview_restores_original_favorite_art_without_live_cache(self):
        import json
        from tools.arc_migrate import preview

        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aVe8AAAAASUVORK5CYII=")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / "Arc" / "SidebarItemsFaviconCache"
            cache.mkdir(parents=True)
            icon = cache / hashlib.md5(b"favorite").hexdigest()
            icon.write_bytes(png)
            container = {"spaces": ["s", {"title": "Space"}],
                         "topAppsContainerIDs": [None, "grid"],
                         "items": ["grid", {"childrenIds": ["favorite"]}, "favorite",
                                   {"data": {"tab": {"savedURL": "https://example.org"}}}]}
            (cache.parent / "StorableSidebar.json").write_text(
                json.dumps({"sidebar": {"containers": [container]}}))
            live, offline = root / "live", root / "offline"
            live.mkdir()
            offline.mkdir()
            original = preview(cache.parent, live)
            icon.unlink()
            recovered = preview(original.zip_path, offline)
            self.assertEqual(recovered.transfers[0]["tabs"], original.transfers[0]["tabs"])
            artwork = recovered.transfers[0]["tabs"][0]["favicon"]
            self.assertEqual(base64.b64decode(artwork["png"]), png)

    def test_only_matching_source_identity_gets_its_png(self):
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aVe8AAAAASUVORK5CYII=")
        tabs = [{"source": "FIRST"}, {"source": "SECOND"}, {"source": "MISSING"}]
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / hashlib.md5(b"FIRST").hexdigest()).write_bytes(png)
            (cache / hashlib.md5(b"SECOND").hexdigest()).write_bytes(b"wrong file")
            add_sidebar_icons(tabs, cache)
        self.assertEqual(base64.b64decode(tabs[0]["favicon"]["png"]), png)
        self.assertEqual(tabs[0]["favicon"]["width"], 1)
        self.assertNotIn("favicon", tabs[1])
        self.assertNotIn("favicon", tabs[2])
