import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.windows_signing import signed_runtime, sign


class SigningTests(unittest.TestCase):
    @patch("tools.windows_signing.full_path", side_effect=lambda p: p)
    def test_stage_before_hashing(self, _full_path):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            src.mkdir()
            files = {"chrome.exe": b"build", "vendor.dll": b"vendor"}
            for name, data in files.items():
                (src / name).write_bytes(data)
            manifest = {n: {"bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()}
                        for n, b in files.items()}
            def stamp(path):
                path.write_bytes(path.read_bytes() + b"-signed")
            result = signed_runtime(src, root / "copy", manifest, stamp)
            self.assertEqual((src / "chrome.exe").read_bytes(), b"build")
            self.assertEqual(result["chrome.exe"]["bytes"], 12)
            self.assertEqual(result["chrome.exe"]["sha256"], hashlib.sha256(b"build-signed").hexdigest())
            self.assertEqual(result["vendor.dll"], manifest["vendor.dll"])
            (src / "chrome.exe").write_bytes(b"other")
            with self.assertRaises(ValueError):
                signed_runtime(src, root / "bad", manifest, self.fail)
            with self.assertRaises(ValueError):
                signed_runtime(src, root / "escape", {"../evil.exe": {}}, self.fail)

    @patch("tools.windows_signing.subprocess.run")
    def test_timestamp_and_verify(self, run):
        sign("setup.exe", "tool", "plugin", "metadata")
        args = run.call_args_list[0].args[0]
        self.assertIn("/tr", args)
        self.assertIn("/dmdf", args)
        self.assertIn("/pa", run.call_args_list[1].args[0])
        self.assertIn("/tw", run.call_args_list[1].args[0])
        self.assertTrue(all(call.kwargs["check"] for call in run.call_args_list))

    def test_invalid_metadata_cannot_reach_signer(self):
        from tools.windows_signing import validate_metadata
        for endpoint in ("", "https://evil.example", "https://eus.codesigning.azure.net@evil.test"):
            with self.assertRaises(ValueError):
                validate_metadata({"Endpoint": endpoint, "CodeSigningAccountName": "a",
                                   "CertificateProfileName": "p"})
        with self.assertRaises(ValueError):
            validate_metadata({"Endpoint": "https://eus.codesigning.azure.net"})
        validate_metadata({"Endpoint": "https://eus.codesigning.azure.net/",
                           "CodeSigningAccountName": "a", "CertificateProfileName": "p"})
