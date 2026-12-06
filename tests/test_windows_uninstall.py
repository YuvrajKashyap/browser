"""Exercise Installed apps removal inside an isolated current-user registry key."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import uuid


@unittest.skipUnless(os.name == "nt", "Uses the per-user Windows registry")
class WindowsUninstall(unittest.TestCase):
    def test_remove_only_owned_files_and_handlers(self):
        import winreg
        from tools.install_windows import make_shortcut, shell
        from tools.windows_uninstall_registration import UNINSTALL, uninstall_registration
        from tools.windows_browser_registration import browser_registration, URL_CLASS, OWNER

        base = r"Software\BrowsrUninstallFixture-" + uuid.uuid4().hex
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base) as hive, tempfile.TemporaryDirectory() as tmp:
            try:
                root = Path(tmp)
                app = root / "Application"
                runtime = app / "stage"
                runtime.mkdir(parents=True)
                profile = root / "User data"
                profile.mkdir()
                sentinel = profile / "personal.json"
                sentinel.write_text("original", encoding="utf8")
                (app / ".browsr-install.lock").touch()
                shutil.copyfile(Path(os.environ["WINDIR"]) / "System32/ping.exe", runtime / "chrome.exe")
                shutil.copyfile(Path(__file__).resolve().parents[1] / "tools/distribution/uninstall_windows.ps1",
                                runtime / "Uninstall Browsr.ps1")
                (runtime / "chrome.dll").write_bytes(b"fixture")
                (runtime / "edited.txt").write_bytes(b"old")
                manifest = {p.name: {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "bytes": p.stat().st_size}
                            for p in runtime.iterdir()}
                raw = json.dumps(manifest).encode()
                (runtime / "browsr-runtime.json").write_bytes(raw)
                folded = app / ("1.0.0.0-" + hashlib.sha256(raw).hexdigest()[:16])
                runtime.rename(folded)
                exe = folded / "chrome.exe"
                link = root / "Browsr.lnk"
                make_shortcut(link, exe, profile, app, False)
                icon_location = shell(
                    "$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:BROWSR_LNK); "
                    "$link.IconLocation", BROWSR_LNK=link)
                self.assertEqual(icon_location, f"{exe},0")
                (folded / "edited.txt").write_bytes(b"owner edited")
                (folded / "unknown.txt").write_text("original")
                with browser_registration(exe, profile, root=hive), uninstall_registration(exe, link, "1.0.0.0", len(raw), root=hive):
                    pass
                with winreg.OpenKey(hive, URL_CLASS, 0, winreg.KEY_WRITE) as key:
                    winreg.SetValueEx(key, OWNER, 0, winreg.REG_SZ, "a different installation")
                script = folded / "Uninstall Browsr.ps1"
                args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
                        "-File", script, "-Quiet", "-RegistryPrefix", base]
                process = subprocess.Popen([exe, "-t", "127.0.0.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    blocked = subprocess.run(args, capture_output=True, text=True, timeout=30)
                    self.assertIn("Close Browsr", blocked.stdout)
                    self.assertNotEqual(blocked.returncode, 0)
                    self.assertTrue(link.is_file())
                finally:
                    process.terminate()
                    process.wait(timeout=8)
                removed = subprocess.run(args, capture_output=True, text=True, timeout=30)
                self.assertEqual(removed.returncode, 0, removed.stdout + removed.stderr)
                self.assertFalse(link.exists())
                self.assertFalse(exe.exists())
                self.assertFalse(script.exists())
                with self.assertRaises(FileNotFoundError):
                    winreg.OpenKey(hive, UNINSTALL)
                with winreg.OpenKey(hive, URL_CLASS) as key:
                    self.assertEqual(winreg.QueryValueEx(key, OWNER)[0], "a different installation")
                self.assertEqual(sentinel.read_text(), "original")
                self.assertEqual((folded / "edited.txt").read_bytes(), b"owner edited")
                self.assertEqual((folded / "unknown.txt").read_text(), "original")
            finally:
                # Cleanup only the unique per-test hive.
                def clean(key, path):
                    with winreg.OpenKey(key, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as node:
                        while winreg.QueryInfoKey(node)[0]:
                            clean(node, winreg.EnumKey(node, 0))
                    winreg.DeleteKey(key, path)
                clean(winreg.HKEY_CURRENT_USER, base)


if __name__ == "__main__":
    unittest.main()
