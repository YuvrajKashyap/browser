"""Launch a real Windows shortcut into a fresh, pending, disposable workspace."""
import argparse
import json
import os
from pathlib import Path
import tempfile

from tests.timed_archive_smoke import wait_for
from tools.install_windows import make_shortcut, shell


def check(executable, scratch):
    with tempfile.TemporaryDirectory(prefix="browsr-shortcut-", dir=scratch) as temp:
        root = Path(temp)
        profile = root / "fresh profile"
        profile.mkdir()
        link = root / "Browsr import.lnk"
        token = "01234567012345670123456701234567"
        transfer = dict(version=1, spaces=[dict(id=token, name="Shortcut", color=-1)],
                        active=token, selected="p", tabs=[dict(source="p", kind="pin",
                        space=token, title="Offline", home="http://127.0.0.1:1/p",
                        url="http://127.0.0.1:1/p")])
        (profile / "Browsr import.json").write_text(json.dumps(transfer))
        make_shortcut(link, executable, profile, executable.parent.parent, True)
        try:
            os.startfile(link, show_cmd=7)
            report = profile / "Browsr import result.txt"
            wait_for(lambda: report.is_file(), 65)
            assert "Opened the expected number" in report.read_text()
            print("PASS opening the fresh migration shortcut completed native import without onboarding input")
        finally:
            shell("""
                $needle = '--user-data-dir="' + $env:BROWSR_PROFILE + '"'
                $processes = @(Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
                  Where-Object { $_.ExecutablePath -eq $env:BROWSR_EXE -and
                    $_.CommandLine.Contains($needle) -and !$_.CommandLine.Contains('--type=') })
                foreach ($entry in $processes) {
                  $p = Get-Process -Id $entry.ProcessId -ErrorAction SilentlyContinue
                  if ($p) {
                    # Import can finish before Windows publishes the main HWND.
                    $deadline = (Get-Date).AddSeconds(30)
                    while (!$p.HasExited -and $p.MainWindowHandle -eq [IntPtr]::Zero -and (Get-Date) -lt $deadline) {
                      Start-Sleep -Milliseconds 150
                      $p.Refresh()
                    }
                    if ($p.HasExited) { continue }
                    if (!$p.CloseMainWindow()) { throw 'Could not close the disposable import window' }
                    if (!$p.WaitForExit(18000)) { throw 'The disposable fixture is still open' }
                  }
                }
            """, BROWSR_EXE=executable, BROWSR_PROFILE=profile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    check(args.executable.resolve(), args.scratch)
