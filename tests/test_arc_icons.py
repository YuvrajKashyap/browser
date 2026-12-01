import base64
import hashlib
from pathlib import Path
import tempfile
import unittest

from tools.arc_icons import add_sidebar_icons


class IconTransferTest(unittest.TestCase):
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
