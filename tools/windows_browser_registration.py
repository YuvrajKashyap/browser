"""Offer Browsr in Windows Default Apps using the current user's registry."""
from contextlib import contextmanager
from pathlib import Path
import winreg

CLIENT = r"Software\Clients\StartMenuInternet\Browsr"
CAPABILITIES = CLIENT + r"\Capabilities"
REGISTERED = r"Software\RegisteredApplications"
URL_CLASS = r"Software\Classes\Browsr.URL"
HTML_CLASS = r"Software\Classes\Browsr.HTML"
OWNER = "BrowsrInstallRoot"


def workspace_launch_arguments(profile, pending=False):
    # Suppressing Chromium's own onboarding is necessary on every launch.
    # An import with --no-first-run intentionally does not write its sentinel.
    arguments = f'--user-data-dir="{profile}" --no-default-browser-check --no-first-run'
    if pending:
        arguments += " --browsr-import-workspace --browsr-import-launcher"
    return arguments


def _values(exe, profile, pending):
    # Chromium's GetCommandLineStringForShell places the *raw* substitution
    # after this sentinel. Quotes or spaces in the remainder are operand data.
    for path in (exe, profile):
        if not path.is_absolute() or any(x in str(path) for x in ('"', '%1', '--single-argument')):
            raise ValueError("Unsupported path in Windows handler registration")
    launch = f'"{exe}" {workspace_launch_arguments(profile, pending)}'
    command = launch + " --single-argument %1"
    icon = f'"{exe}",0'
    values = {
        CLIENT: {"": "Browsr", OWNER: str(exe.parent.parent)},
        CLIENT + r"\DefaultIcon": {"": icon},
        CLIENT + r"\shell\open\command": {"": launch},
        CAPABILITIES: {"ApplicationName": "Browsr", "ApplicationDescription": "Browse the web with Browsr.",
                       "ApplicationIcon": icon},
        CAPABILITIES + r"\URLAssociations": {"http": "Browsr.URL", "https": "Browsr.URL"},
        CAPABILITIES + r"\FileAssociations": {".htm": "Browsr.HTML", ".html": "Browsr.HTML"},
        CAPABILITIES + r"\Startmenu": {"StartMenuInternet": "Browsr"},
    }
    for cls, name in [(URL_CLASS, "Browsr Web Link"), (HTML_CLASS, "Browsr HTML Document")]:
        values[cls] = {"": name, OWNER: str(exe.parent.parent)}
        if cls == URL_CLASS:
            values[cls]["URL Protocol"] = ""
        values[cls + r"\DefaultIcon"] = {"": icon}
        values[cls + r"\Application"] = {"ApplicationName": "Browsr", "ApplicationIcon": icon}
        values[cls + r"\shell\open\command"] = {"": command}
    values[REGISTERED] = {"Browsr": CAPABILITIES}
    return values


def _read(key, name):
    try:
        return winreg.QueryValueEx(key, name)
    except FileNotFoundError:
        return None


@contextmanager
def browser_registration(exe, profile, pending=False, *, root=winreg.HKEY_CURRENT_USER):
    exe, profile = Path(exe), Path(profile)
    values = _values(exe, profile, pending)
    for path in (CLIENT, URL_CLASS, HTML_CLASS, REGISTERED):
        try:
            key = winreg.OpenKey(root, path)
        except FileNotFoundError:
            continue
        with key:
            if path == REGISTERED:
                existing = _read(key, "Browsr")
                if existing and existing != (CAPABILITIES, winreg.REG_SZ):
                    raise ValueError("Windows already lists a different application as Browsr")
            elif _read(key, OWNER) != (str(exe.parent.parent), winreg.REG_SZ):
                raise ValueError(f"An existing registration owns {path}")
    created, changed = [], []
    try:
        for path, entries in values.items():
            parts = path.split("\\")
            for count in range(1, len(parts) + 1):
                prefix = "\\".join(parts[:count])
                try:
                    winreg.OpenKey(root, prefix).Close()
                except FileNotFoundError:
                    winreg.CreateKey(root, prefix).Close()
                    created.append(prefix)
            with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
                for name, data in entries.items():
                    old = _read(key, name)
                    if old != (data, winreg.REG_SZ):
                        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, data)
                        changed.append((path, name, old))
        yield
    except BaseException:
        for path, name, old in reversed(changed):
            with winreg.OpenKey(root, path, 0, winreg.KEY_SET_VALUE) as key:
                if old is None:
                    winreg.DeleteValue(key, name)
                else:
                    winreg.SetValueEx(key, name, 0, old[1], old[0])
        for path in reversed(created):
            winreg.DeleteKey(root, path)
        raise
