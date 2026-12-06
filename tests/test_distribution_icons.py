"""Check icon payloads consumed by the Windows installer and Mac packager."""
from pathlib import Path
import struct
import unittest

from tools.package_windows_download import INSTALLER_ICON, installer_icon_argument


class DistributionIconsTest(unittest.TestCase):
    def test_windows_installer_uses_multiresolution_browsr_icon(self):
        payload = INSTALLER_ICON.read_bytes()
        reserved, kind, count = struct.unpack_from("<HHH", payload)
        self.assertEqual((reserved, kind), (0, 1))
        entries = [struct.unpack_from("<BBBBHHII", payload, 6 + index * 16)
                   for index in range(count)]
        sizes = {(width or 256, height or 256) for width, height, *_ in entries}
        self.assertEqual(sizes, {(size, size) for size in (16, 20, 24, 32, 40, 48, 64, 128, 256)})
        self.assertEqual(installer_icon_argument(), f"/win32icon:{INSTALLER_ICON}")


if __name__ == "__main__":
    unittest.main()
