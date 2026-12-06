"""Verify a deployed Windows browser against a loopback page in a fresh test profile."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import subprocess
import tempfile
import threading

from tools.install_windows import full_path, shell


def verify(receipt, scratch):
    receipt = json.loads(receipt.read_bytes())
    exe = full_path(receipt["executable"])
    chrome_dll = exe.with_name("chrome.dll")
    shortcut = full_path(receipt["shortcut"])
    marker = secrets.token_hex(16)
    rendered = threading.Event()

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/rendered/" + marker:
                rendered.set()
                self.send_response(204)
                self.end_headers()
                return
            if self.path != "/check":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(f"<title>Browsr installer test</title><body data-check='{marker}'><script>fetch('/rendered/'+document.body.dataset.check)</script>".encode())

        def log_message(self, *args):
            pass

    with tempfile.TemporaryDirectory(prefix="browsr-installed-check-", dir=scratch) as temp:
        with ThreadingHTTPServer(("127.0.0.1",0), Page) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            startup = subprocess.STARTUPINFO()
            startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
            startup.wShowWindow = 7  # SW_SHOWMINNOACTIVE
            browser = subprocess.Popen([str(exe), "--user-data-dir=" + temp,
                "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
                "--no-proxy-server", "--disable-component-update", "--disable-sync", "--disable-extensions",
                "--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1",
                f"http://127.0.0.1:{server.server_port}/check"],
                startupinfo=startup, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW,
                cwd=exe.parent)
            try:
                if not rendered.wait(60):
                    raise RuntimeError("Installed renderer did not execute the loopback page")
                shell("""
                    $process = [Diagnostics.Process]::GetProcessById([int]$env:BROWSR_PID)
                    $modules = @($process.Modules | ForEach-Object { $_.FileName })
                    if ($modules -notcontains $env:BROWSR_DLL -or $modules -notcontains $env:BROWSR_EXE) {
                        throw 'The launched process did not load the installed executable and chrome.dll'
                    }
                    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:BROWSR_SHORTCUT)
                    if ($link.TargetPath -ne $env:BROWSR_EXE -or
                        $link.IconLocation -ne ($env:BROWSR_EXE + ',0') -or
                        $link.Arguments -ne ('--user-data-dir="' + $env:BROWSR_PROFILE + '" --no-default-browser-check --no-first-run' + $env:BROWSR_IMPORT_ARGS)) {
                        throw 'The shortcut does not select the deployed program icon and intended profile'
                    }
                """, BROWSR_PID=browser.pid, BROWSR_DLL=chrome_dll, BROWSR_EXE=exe,
                      BROWSR_SHORTCUT=shortcut, BROWSR_PROFILE=receipt["profile"],
                      BROWSR_IMPORT_ARGS=" --browsr-import-workspace --browsr-import-launcher" if receipt.get("import_pending") else "")
                shell("[void][Diagnostics.Process]::GetProcessById([int]$env:BROWSR_PID).CloseMainWindow()",
                      BROWSR_PID=browser.pid)
                browser.wait(timeout=20)
            finally:
                if browser.poll() is None:
                    browser.kill()
                browser.wait(timeout=15)
                server.shutdown()
                worker.join(timeout=5)
    return {"sandboxed_renderer": "loopback DOM verified", "runtime_module": str(chrome_dll),
            "shortcut_profile": receipt["profile"], "installed_files": receipt["files"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--scratch", type=Path, default=None)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    result = verify(args.receipt, args.scratch)
    if args.evidence:
        with args.evidence.open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2)
    print(json.dumps(result, indent=2))
