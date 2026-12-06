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
                     "CFBundleVersion": "1", "CFBundleExecutable": "Browsr",
                     "CFBundleIconFile": "app.icns", "CFBundleIconName": "AppIcon"}
        resources = self.contents / "Resources"
        resources.mkdir()
        (resources / "app.icns").write_bytes(b"Browsr app icon")
        (resources / "Assets.car").write_bytes(b"Browsr asset catalog")
        helper = self.contents / "Helpers/Browsr Arc Importer.app/Contents"
        (helper / "MacOS").mkdir(parents=True)
        (helper / "Resources").mkdir()
        (helper / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleIdentifier": BUNDLE_ID + ".ArcImporter",
            "CFBundleExecutable": "Browsr Arc Importer",
            "CFBundleIconFile": "app.icns"}))
        (helper / "MacOS/Browsr Arc Importer").write_bytes(b"fixture helper")
        (helper / "Resources/app.icns").write_bytes(b"Browsr app icon")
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

    def test_missing_browsr_app_icon_or_asset_catalog_is_rejected(self):
        resources = self.contents / "Resources"
        with patch("tools.package_macos_download.command", return_value="arm64"):
            self.assertEqual(identity(self.app), ("1.0.0.1", "arm64"))
            (resources / "app.icns").unlink()
            with self.assertRaisesRegex(ValueError, "application icon"):
                identity(self.app)
            (resources / "app.icns").write_bytes(b"Browsr app icon")
            (resources / "Assets.car").unlink()
            with self.assertRaisesRegex(ValueError, "asset catalog"):
                identity(self.app)

    def test_arc_importer_without_matching_app_icon_is_rejected(self):
        helper = self.contents / "Helpers/Browsr Arc Importer.app/Contents"
        (helper / "Resources/app.icns").unlink()
        info_path = helper / "Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        info.pop("CFBundleIconFile")
        info_path.write_bytes(plistlib.dumps(info))
        with patch("tools.package_macos_download.command", return_value="arm64"):
            with self.assertRaisesRegex(ValueError, "Arc importer application icon"):
                identity(self.app)

    def test_arc_importer_with_different_icon_is_rejected(self):
        helper_icon = (self.contents / "Helpers/Browsr Arc Importer.app/Contents/Resources/app.icns")
        helper_icon.write_bytes(b"stale Chromium icon")
        with patch("tools.package_macos_download.command", return_value="arm64"):
            with self.assertRaisesRegex(ValueError, "does not match Browsr"):
                identity(self.app)

    def test_arc_importer_inherits_main_app_icns(self):
        from tools.install_macos_importer import set_bundle_icon

        helper = self.contents / "Helpers/Browsr Arc Importer.app"
        main_icon = self.contents / "Resources/app.icns"
        (helper / "Contents/Resources/app.icns").write_bytes(b"old helper icon")
        set_bundle_icon(helper, main_icon)
        nested_info = plistlib.loads((helper / "Contents/Info.plist").read_bytes())
        self.assertEqual(nested_info["CFBundleIconFile"], "app.icns")
        self.assertEqual((helper / "Contents/Resources/app.icns").read_bytes(), main_icon.read_bytes())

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
