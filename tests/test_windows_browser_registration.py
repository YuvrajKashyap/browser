# SPDX-License-Identifier: GPL-3.0-only
import os
from pathlib import Path
import unittest
import uuid


@unittest.skipUnless(os.name == "nt", "per-user Windows registration")
class WindowsBrowserRegistrationTest(unittest.TestCase):
    def setUp(self):
        import winreg
        from tools import windows_browser_registration as reg
        self.reg = reg
        self.path = r"Software\BrowsrRegistrationTest-" + uuid.uuid4().hex
        self.root = winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.path)
        self.exe = Path(r"C:\Browsr Test\Application\v1\chrome.exe")
        self.profile = Path(r"C:\Browsr Test\Workspace A")
        self.choices = self.read_choices()

    @staticmethod
    def read_choices():
        import winreg
        choices = []
        for protocol in ("http", "https"):
            path = rf"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\{protocol}\UserChoice"
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                    choices.append(winreg.QueryValueEx(key, "ProgId"))
            except FileNotFoundError:
                choices.append(None)
        return choices

    def tearDown(self):
        import winreg
        def clear(key):
            while winreg.QueryInfoKey(key)[0]:
                subkey = winreg.EnumKey(key, 0)
                with winreg.OpenKey(key, subkey, 0, winreg.KEY_ALL_ACCESS) as child:
                    clear(child)
                winreg.DeleteKey(key, subkey)
        clear(self.root)
        self.root.Close()
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, self.path)
        self.assertEqual(self.choices, self.read_choices())

    def read(self, path, name=""):
        import winreg
        with winreg.OpenKey(self.root, path) as key:
            return winreg.QueryValueEx(key, name)[0]

    def test_register_then_upgrade_preserves_choices_and_uses_current_workspace(self):
        import winreg
        for version in ("v1", "v2"):
            exe = self.exe.parent.parent / version / "chrome.exe"
            with self.reg.browser_registration(exe, self.profile, root=self.root):
                pass
            self.assertEqual(self.read(self.reg.REGISTERED, "Browsr"), self.reg.CAPABILITIES)
            for scheme in ("http", "https"):
                self.assertEqual(self.read(self.reg.CAPABILITIES + r"\URLAssociations", scheme), "Browsr.URL")
                with self.assertRaises(FileNotFoundError):
                    winreg.OpenKey(self.root, "Software\\Classes\\" + scheme)
            self.assertEqual(self.read(self.reg.URL_CLASS + r"\shell\open\command"),
                f'"{exe}" --user-data-dir="{self.profile}" --no-default-browser-check --no-first-run --single-argument %1')
            self.assertEqual(self.read(self.reg.CAPABILITIES + r"\FileAssociations", ".html"), "Browsr.HTML")

    def test_shortcut_upgrades_retain_the_same_workspace(self):
        from tools.install_windows import profile_from_shortcut_arguments
        old = f'--user-data-dir="{self.profile}" --no-default-browser-check'
        for arguments in (old, self.reg.workspace_launch_arguments(self.profile),
                          self.reg.workspace_launch_arguments(self.profile, pending=True)):
            self.assertEqual(profile_from_shortcut_arguments(arguments), self.profile)
        with self.assertRaises(ValueError):
            profile_from_shortcut_arguments(old + " --unrecognized-switch")

    def test_failed_shortcut_publication_rolls_back_new_keys_and_upgrade(self):
        import winreg
        with self.assertRaises(RuntimeError):
            with self.reg.browser_registration(self.exe, self.profile, root=self.root):
                raise RuntimeError("failed shortcut")
        self.assertEqual(0, winreg.QueryInfoKey(self.root)[0])
        with self.reg.browser_registration(self.exe, self.profile, root=self.root):
            pass
        open_command = self.reg.URL_CLASS + r"\shell\open\command"
        previous = self.read(open_command)
        with self.assertRaises(RuntimeError):
            with self.reg.browser_registration(self.exe.parent.parent / "v2" / "chrome.exe", self.profile, root=self.root):
                raise RuntimeError("failed shortcut")
        self.assertEqual(self.read(open_command), previous)

    def test_foreign_registered_application_or_progid_is_preserved(self):
        import winreg
        with winreg.CreateKey(self.root, self.reg.REGISTERED) as key:
            winreg.SetValueEx(key, "Browsr", 0, winreg.REG_SZ, "unrelated")
        with self.assertRaises(ValueError):
            with self.reg.browser_registration(self.exe, self.profile, root=self.root):
                pass
        self.assertEqual(self.read(self.reg.REGISTERED, "Browsr"), "unrelated")
        with winreg.OpenKey(self.root, self.reg.REGISTERED, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, "Browsr")
        with winreg.CreateKey(self.root, self.reg.URL_CLASS) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "other browser")
        with self.assertRaises(ValueError):
            with self.reg.browser_registration(self.exe, self.profile, root=self.root):
                pass
        self.assertEqual(self.read(self.reg.URL_CLASS), "other browser")
