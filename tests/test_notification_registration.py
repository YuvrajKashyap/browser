import json
import os
from pathlib import Path
import tempfile
import unittest
import uuid

from tools.install_windows import digest, notification_registration

@unittest.skipUnless(os.name == 'nt', 'Windows registry integration')
class NotificationRegistrationTest(unittest.TestCase):
    def test_first_install_failure_removes_created_key(self):
        import winreg
        key = 'Software\\BrowsrTests\\' + uuid.uuid4().hex
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            helper = root / 'notification_helper.exe'
            helper.write_bytes(b'test')
            with self.assertRaises(RuntimeError):
                with notification_registration(helper, root, registry_path=key):
                    raise RuntimeError('shortcut failed')
            with self.assertRaises(FileNotFoundError):
                winreg.OpenKey(winreg.HKEY_CURRENT_USER, key)

    def test_unknown_existing_registration_is_preserved(self):
        import winreg
        key = 'Software\\BrowsrTests\\' + uuid.uuid4().hex
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                helper = root / 'notification_helper.exe'
                helper.write_bytes(b'test')
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as registry:
                    winreg.SetValueEx(registry, '', 0, winreg.REG_SZ, 'unknown')
                with self.assertRaises(ValueError):
                    with notification_registration(helper, root, registry_path=key): pass
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as registry:
                    self.assertEqual(winreg.QueryValueEx(registry, '')[0], 'unknown')
        finally:
            try: winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except FileNotFoundError: pass

    def test_upgrade_and_shortcut_failure_restore_existing_registration(self):
        import winreg
        key = 'Software\\BrowsrTests\\' + uuid.uuid4().hex
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                old, new = root / 'old', root / 'new'
                old.mkdir(); new.mkdir()
                first, second = old / 'notification_helper.exe', new / 'notification_helper.exe'
                first.write_bytes(b'first'); second.write_bytes(b'second')
                (old / 'browsr-runtime.json').write_text(json.dumps({'notification_helper.exe': {'sha256': digest(first)}}))
                with notification_registration(first, root, registry_path=key): pass
                with self.assertRaises(RuntimeError):
                    with notification_registration(second, root, registry_path=key): raise RuntimeError('shortcut failed')
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as registry:
                    self.assertEqual(winreg.QueryValueEx(registry, 'ServerExecutable')[0], str(first))
                    self.assertEqual(winreg.QueryValueEx(registry, '')[0], f'"{first}"')
                with notification_registration(second, root, registry_path=key): pass
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as registry:
                    self.assertEqual(winreg.QueryValueEx(registry, 'ServerExecutable')[0], str(second))
        finally:
            try: winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except FileNotFoundError: pass

if __name__ == '__main__': unittest.main()
