# SPDX-License-Identifier: GPL-3.0-only
"""Forward a loopback link with the installed Windows registration and a disposable workspace."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
import uuid
import winreg

from tests.timed_archive_smoke import launched, wait_for
from tools.windows_browser_registration import CAPABILITIES, REGISTERED, URL_CLASS, browser_registration


def registry_string(root, path, name):
    with winreg.OpenKey(root, path) as key:
        value, kind = winreg.QueryValueEx(key, name)
        assert kind == winreg.REG_SZ, "Expected a literal Windows registry string"
        return value


def default_associations():
    choices = {}
    for scheme in ("http", "https"):
        path = rf"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\{scheme}\UserChoice"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                count = winreg.QueryInfoKey(key)[1]
                choices[scheme] = sorted(winreg.EnumValue(key, i) for i in range(count))
        except FileNotFoundError:
            choices[scheme] = None
    return choices


def command_for_profile(exe, profile, root=winreg.HKEY_CURRENT_USER):
    assert registry_string(root, REGISTERED, "Browsr") == CAPABILITIES
    for scheme in ("http", "https"):
        assert registry_string(root, CAPABILITIES + r"\URLAssociations", scheme) == "Browsr.URL"
    assert registry_string(root, URL_CLASS, "URL Protocol") == ""
    template = registry_string(root, URL_CLASS + r"\shell\open\command", "")
    # The final substitution is one raw operand. Only installer-authored flags
    # may precede it, with the optional import flags kept together.
    pattern = (r'"([^"]+)" --user-data-dir="([^"]+)" --no-default-browser-check'
               r'(?: --no-first-run --browsr-import-workspace --browsr-import-launcher)?'
               r' --single-argument %1')
    match = re.fullmatch(pattern, template)
    assert match and template.count("%1") == 1, "Unrecognized registered launch arguments"
    assert exe.samefile(match[1]), "Windows currently points to a different Browsr installation"
    assert Path(match[2]).is_absolute()
    start, end = match.span(2)
    return template[:start] + str(profile) + template[end:]



def development_command(exe, profile):
    class RollbackFixture(Exception):
        pass

    path = r"Software\BrowsrDispatchTest-" + uuid.uuid4().hex
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as root:
        try:
            with browser_registration(exe, profile, root=root):
                template = command_for_profile(exe, profile, root)
                raise RollbackFixture()
        except RollbackFixture:
            return template
        finally:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)


def check(exe, scratch, installed):
    route = "/external%20link?q=%22two%20words%22&item=--notes%3Done%26two"
    seen = threading.Event()
    rendered = threading.Event()
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if self.path == route:
                self.wfile.write(b"""<!doctype html><html lang="fr">
                  <title>External URL fixture</title>
                  <input type="date" value="2026-12-02"><input type="time" value="09:30">
                  <input type="number" value="-3.5">
                  <script>
                    {
                      const [date, time, number] = document.querySelectorAll('input');
                      if (date.getBoundingClientRect().width > 0 &&
                          date.valueAsDate?.toISOString().startsWith('2026-12-02') &&
                          time.valueAsNumber === 34200000 && number.valueAsNumber === -3.5) {
                        fetch('/rendered');
                      }
                    }
                  </script></html>""")
                seen.set()
            elif self.path == "/rendered":
                rendered.set()
        def log_message(self, *args):
            pass

    with tempfile.TemporaryDirectory(dir=scratch, prefix="browsr-external-") as tmp, \
            ThreadingHTTPServer(("127.0.0.1", 0), Page) as site:
        thread = threading.Thread(target=site.serve_forever, daemon=True)
        thread.start()
        profile = Path(tmp) / "Selected Workspace"
        profile.mkdir()
        url = f"http://127.0.0.1:{site.server_port}{route}#details"
        choices = default_associations()
        try:
            # Headless Chromium explicitly discards second-process URL launches.
            # Use a separate regular browser with a disposable, minimized window.
            log = Path(scratch).resolve() / (Path(tmp).name + "-chrome.log")
            with launched(exe, profile, extra_args=("--enable-logging", "--log-file=" + str(log))) as pages:
                wait_for(lambda: bool(pages()))
                baseline = pages()
                template = command_for_profile(exe, profile) if installed else development_command(exe, profile)
                command = template.removesuffix("%1") + url
                # Avoid ShellExecute, which would route into the user's default browser.
                startup = subprocess.STARTUPINFO()
                startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
                startup.wShowWindow = 7  # SW_SHOWMINNOACTIVE
                forwarded = subprocess.run(command, executable=str(exe), timeout=30, startupinfo=startup)
                if forwarded.returncode not in (0, 21):  # NORMAL_EXIT_PROCESS_NOTIFIED
                    forwarded.check_returncode()
                assert seen.wait(12), "The expected local HTTP path and query never arrived"
                assert rendered.wait(12), "The forwarded page did not render its form controls"
                targets = wait_for(lambda: snapshot if url in (snapshot := pages()) else None)
                assert targets.count(url) == 1
                assert set(targets) <= set(baseline) | {url}, "An additional operand opened a tab"
                assert "FATAL:" not in log.read_text(errors="replace"), f"Renderer failed during link handling: {log}"
                print(time.strftime("Closing verified fixture at %H:%M:%S") + f".{time.time_ns() // 1_000_000 % 1000:03d}", flush=True)
            # A sandboxed renderer can outlive the final navigation assertion.
            # Crashpad may still be processing its report when the browser exits.
            assert "FATAL:" not in log.read_text(errors="replace"), f"Fatal logged by the end of browser shutdown: {log}"
            assert not any((profile / "Crashpad").rglob("*.dmp")), f"Fixture crashed, see {log}"
        finally:
            site.shutdown()
            thread.join(timeout=4)
            assert default_associations() == choices, "Default protocol associations changed during dispatch"
        mode = "installed" if installed else "development"
        print(f"PASS {mode} Windows handler forwarded one full link and preserved both default protocol choices.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("scratch", type=Path)
    parser.add_argument("--installed", action="store_true", help="Verify the live Browsr registration")
    args = parser.parse_args()
    check(args.executable.resolve(), args.scratch, args.installed)
