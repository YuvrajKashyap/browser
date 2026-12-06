# SPDX-License-Identifier: GPL-3.0-only
"""Run a Windows UI fixture on a separate, never-activated desktop.

Usage: python -m tests.private_desktop python -m tests.fixture ARG ...
The fixture and its children inherit the new desktop. Tests must target their
own windows and must not activate the physical desktop or inject global input.
"""
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid


class StartupInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("reserved", wintypes.LPWSTR),
        ("desktop", wintypes.LPWSTR), ("title", wintypes.LPWSTR),
        *[(name, wintypes.DWORD) for name in (
            "x", "y", "width", "height", "columns", "rows", "fill", "flags")],
        ("show", wintypes.WORD), ("reserved_size", wintypes.WORD),
        ("reserved_data", ctypes.c_void_p), ("stdin", wintypes.HANDLE),
        ("stdout", wintypes.HANDLE), ("stderr", wintypes.HANDLE),
    ]


class ProcessInfo(ctypes.Structure):
    _fields_ = [("process", wintypes.HANDLE), ("thread", wintypes.HANDLE),
                ("pid", wintypes.DWORD), ("tid", wintypes.DWORD)]


def launch(command, log):
    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    user.CreateDesktopW.restype = wintypes.HANDLE
    name = "BrowsrFixture" + uuid.uuid4().hex
    desktop = user.CreateDesktopW(name, None, None, 0, 0x000F01FF, None)
    if not desktop:
        raise ctypes.WinError(ctypes.get_last_error())
    startup = StartupInfo()
    startup.size = ctypes.sizeof(startup)
    startup.desktop = "winsta0\\" + name
    process = ProcessInfo()
    try:
        # Redirect in the child so that no handles from the caller are inherited.
        args = [sys.executable, "-m", "tests.private_desktop", "--child", str(log), *command]
        line = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))
        if not kernel.CreateProcessW(None, line, None, None, False, 0x08000000,
                                     None, None, ctypes.byref(startup), ctypes.byref(process)):
            raise ctypes.WinError(ctypes.get_last_error())
        kernel.CloseHandle(wintypes.HANDLE(process.thread))
        handle = wintypes.HANDLE(process.process)
        try:
            if kernel.WaitForSingleObject(handle, -1) != 0:
                raise ctypes.WinError(ctypes.get_last_error())
            result = wintypes.DWORD()
            if not kernel.GetExitCodeProcess(handle, ctypes.byref(result)):
                raise ctypes.WinError(ctypes.get_last_error())
            return result.value
        finally:
            kernel.CloseHandle(handle)
    finally:
        user.CloseDesktop(wintypes.HANDLE(desktop))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        with open(sys.argv[2], "wb") as stream:
            sys.exit(subprocess.call(sys.argv[3:], stdout=stream, stderr=stream))
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory(prefix="browsr-fixture-log-") as tmp:
        logfile = Path(tmp) / "output"
        status = launch(sys.argv[1:], logfile)
        if logfile.is_file():
            sys.stdout.buffer.write(logfile.read_bytes())
        sys.exit(status)
