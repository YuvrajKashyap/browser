"""Check download metadata and the disk-image copy path on a native Mac runner."""
import plistlib
import platform
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import sys

from tools.package_macos_download import BUNDLE_ID, identity, mounted_image, package


class MacDownload(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.root = Path(self.workspace.name)
        self.app = self.root / "Browsr.app"
        self.contents = self.app / "Contents"
        (self.contents / "MacOS").mkdir(parents=True)
        self.info = {"CFBundleIdentifier": BUNDLE_ID, "CFBundlePackageType": "APPL",
                     "CFBundleName": "Browsr", "CFBundleShortVersionString": "1.0.0.1",
                     "CFBundleVersion": "1", "CFBundleExecutable": "Browsr"}
        self.write_info()

    def write_info(self):
        (self.contents / "Info.plist").write_bytes(plistlib.dumps(self.info))

    def test_unknown_bundle_and_architecture_are_rejected(self):
        self.info["CFBundleIdentifier"] = "org.chromium.Chromium"
        self.write_info()
        with self.assertRaises(ValueError):
            identity(self.app)
        self.info["CFBundleIdentifier"] = BUNDLE_ID
        self.write_info()
        with patch("tools.package_macos_download.command", return_value="i386"):
            with self.assertRaises(ValueError):
                identity(self.app)

    @unittest.skipUnless(sys.platform == "darwin", "Native Apple disk image tools required")
    def test_signed_fixture_roundtrip(self):
        binary = self.contents / "MacOS/Browsr"
        subprocess.run(["xcrun", "clang", "-x", "c", "-", "-o", binary],
                       input="int main(void){return 0;}\n", text=True, check=True)
        from tools.install_macos_importer import install
        install(self.app, platform.machine())
        subprocess.run(["codesign", "--force", "--sign", "-", self.app], check=True)
        image = package(self.app, self.root / "downloads")
        with mounted_image(image, self.root / "inspection") as app:
            subprocess.run([app / "Contents/MacOS/Browsr"], check=True, timeout=30)
            self.assertTrue(zipfile.is_zipfile(app.parent / "Browsr-source.zip"))
            helper = app / "Contents/Helpers/Browsr Arc Importer.app/Contents/MacOS/Browsr Arc Importer"
            original = self.root / "Exported Easels.zip"
            with zipfile.ZipFile(original, "x") as archive:
                archive.writestr("index.html", "<title>Offline Easel</title>")
            dest = self.root / "Recovered Easels"
            subprocess.run([helper, "easels", "--source", original, "--destination", dest], check=True, timeout=60)
            self.assertEqual(original.read_bytes(), (dest / "Arc Easels.zip").read_bytes())
        self.assertTrue(image.with_suffix(".dmg.sha256").is_file())


if __name__ == "__main__":
    unittest.main()
