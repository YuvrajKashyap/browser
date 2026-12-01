import json
from pathlib import Path
import tempfile
import unittest

from tools.arc_profiles import extension_inventory


class ExtensionInventoryTest(unittest.TestCase):
    def test_reads_selected_manifest_and_localized_name_without_copying_code(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            identity = "abcdefghijklmnopabcdefghijklmnop"
            for version in ("1.2.0", "1.10.0"):
                path = profile / "Extensions" / identity / (version + "_0")
                (path / "_locales/en").mkdir(parents=True)
                (path / "manifest.json").write_text(json.dumps({
                    "name": "__MSG_NAME__", "version": version, "default_locale": "en",
                    "update_url": "https://clients2.google.com/service/update2/crx"}))
                (path / "_locales/en/messages.json").write_text('{"name":{"message":"Reader"}}')
            rows = extension_inventory(profile)
            self.assertEqual(rows, [{"id": identity, "name": "Reader", "version": "1.10.0",
                                     "versions_on_disk": ["1.10.0", "1.2.0"], "store": "Chrome Web Store"}])
