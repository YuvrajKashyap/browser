import tempfile
import unittest
from pathlib import Path

from tools import package_windows_download as package


class WindowsCredits(unittest.TestCase):
    def test_rejects_placeholder_and_missing_notices(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                package.check_credits(root)
            page = root / "licenses/chromium-credits.html"
            page.parent.mkdir()
            page.write_text("<html>This is sample credits page.</html>")
            with self.assertRaises(ValueError):
                package.check_credits(root)
            page.write_text('<div class="product"><span class="title">Example</span>'
                            '<div class="license"><pre>License text</pre></div></div>')
            package.check_credits(root)
