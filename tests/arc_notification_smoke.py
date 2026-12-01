"""Verify a Browsr web notification reaches Windows under its registered app ID."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import tempfile
import threading
import time

from tests.timed_archive_smoke import launched, wait_for
from tools.install_windows import shell


def check(exe, scratch):
    marker = "Browsr notification check " + secrets.token_hex(4)
    events = set()

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(f"""<title>Browsr notification fixture</title><script>
              fetch('/permission-'+Notification.permission,{{method:'POST'}});
              const notice = new Notification({json.dumps(marker)}, {{body:'Local browser test'}});
              for(const name of ['show','error','click']) notice.addEventListener(name,
                ()=>fetch('/'+name,{{method:'POST'}}));
              </script>""".encode())

        def do_POST(self):
            events.add(self.path)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *_):
            pass

    with tempfile.TemporaryDirectory(dir=scratch) as temp, ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            root = Path(temp)
            origin = f"http://127.0.0.1:{server.server_port}"
            default = root / "Default"
            default.mkdir()
            prefs = {"profile":{"content_settings":{"exceptions":{"notifications":{
                origin+",*":{"setting":1}}}}}}
            (default / "Preferences").write_text(json.dumps(prefs))
            with launched(exe, root, extra_args=[origin]):
                wait_for(lambda: "/permission-granted" in events, 20)
                query = """
                    $id=(Get-StartApps -Name Browsr | Where-Object Name -eq Browsr).AppID
                    if (!$id) { throw 'No Browsr Start identity' }
                    $manager=[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime]
                    $found=@($manager::History.GetHistory($id) | Where-Object { $_.Content.GetXml().Contains($env:BROWSR_MARKER) })
                    foreach ($notice in $found) {
                        $xml = [xml]$notice.Content.GetXml()
                        $website = $xml.SelectSingleNode("//text[@placement='attribution']")
                        if ($website -and $website.InnerText -in @($env:BROWSR_SITE,"http://$env:BROWSR_SITE")) {
                            'present'
                            return
                        }
                    }
                    'absent'
                """
                end = time.monotonic() + 25
                while time.monotonic() < end:
                    if shell(query, BROWSR_MARKER=marker, BROWSR_SITE=origin.removeprefix("http://")) == "present":
                        print("PASS Windows attributed the notification to Browsr and displayed its originating site")
                        return
                    time.sleep(1)
                raise AssertionError(f"Windows did not report the fixture under Browsr. Web events: {sorted(events)}")
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    check(args.executable, args.scratch)
