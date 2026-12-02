"""Register a recoverable, per-user uninstall entry in Windows Installed apps."""
from contextlib import contextmanager
import os
from pathlib import Path
import winreg


UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Browsr"


@contextmanager
def uninstall_registration(exe, shortcut, version, size, *, root=winreg.HKEY_CURRENT_USER):
    folder = exe.parent.parent
    script = exe.with_name("Uninstall Browsr.ps1")
    if not script.is_file():
        raise FileNotFoundError(script)
    ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    cmd = f'"{ps}" -NoProfile -STA -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File "{script}"'
    strings = {"DisplayName": "Browsr", "DisplayVersion": version, "Publisher": "Browsr",
               "DisplayIcon": f'"{exe}",0', "InstallLocation": str(folder), "BrowsrShortcut": str(shortcut),
               "UninstallString": cmd, "QuietUninstallString": cmd + " -Quiet"}
    values = {name: (value, winreg.REG_SZ) for name, value in strings.items()}
    values.update({name: (value, winreg.REG_DWORD) for name, value in
                   {"EstimatedSize": (size + 1023) // 1024, "NoModify": 1, "NoRepair": 1}.items()})
    created = False
    try:
        key = winreg.OpenKey(root, UNINSTALL, 0, winreg.KEY_READ | winreg.KEY_WRITE)
    except FileNotFoundError:
        key = winreg.CreateKey(root, UNINSTALL)
        created = True
    with key:
        prior = {}
        for name in values:
            try:
                prior[name] = winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                prior[name] = None
        if not created and prior["InstallLocation"] != (str(folder), winreg.REG_SZ):
            raise ValueError("Another installation owns the Browsr uninstall entry")
        try:
            for name, (value, kind) in values.items():
                winreg.SetValueEx(key, name, 0, kind, value)
            yield
        except BaseException:
            for name, value in prior.items():
                if value is not None:
                    winreg.SetValueEx(key, name, 0, value[1], value[0])
                else:
                    try:
                        winreg.DeleteValue(key, name)
                    except FileNotFoundError:
                        pass
            if created:
                winreg.DeleteKey(root, UNINSTALL)
            raise
