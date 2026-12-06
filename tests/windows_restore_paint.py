"""Measure launch-to-paint and trusted input on a visible, isolated 63-tab window.

On Windows run this fixture on a private desktop to avoid taking the user's focus.
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time

from tests.arc_restore_loading import prepare_restore_fixture
from tools.windows_browser_registration import workspace_launch_arguments

PAGE = b"""<!doctype html><title>Restore performance fixture</title>
<style>body{background:#fff;color:#000}button{width:180px;height:64px}</style>
<button id="action">Click</button>
<script>
document.querySelector("#action").onclick = event => {
  if (!event.isTrusted) return;
  event.target.textContent = "Clicked";
  window.clickTime = performance.now();
  requestAnimationFrame(() => requestAnimationFrame(() => {
    window.clickFrame = performance.now();
  }));
};
</script>"""
RICH = b"""<link rel="stylesheet" href="/workspace.css">
<h1>Work queue</h1><main></main><script src="/workspace.js"></script>"""
RICH_CSS = b"""body{font:16px system-ui;background:#eef2fa;color:#243}
main{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}
article{background:white;box-shadow:0 2px 8px #bdc;border-radius:7px;padding:10px}
progress{width:100%}"""
RICH_JS = b"""const main = document.querySelector("main");
const rows = Array.from({length:150}, (_, i) => ({name:"Work item " + i, value:i * 37 % 100}));
rows.sort((a, b) => b.value - a.value);
for (const row of rows) {
  const card = document.createElement("article");
  const heading = document.createElement("h3");
  heading.textContent = row.name;
  const meter = document.createElement("progress");
  meter.value = row.value;
  meter.max = 100;
  card.append(heading, meter);
  main.append(card);
}"""


def measure(executable, runs, headless=False, saved_only=False, rich=False, native_file=False,
            trace_dir=None):
    if trace_dir:
        trace_dir.mkdir(parents=True, exist_ok=True)
    loaded = set()

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/workspace.css":
                data, mime = RICH_CSS, "text/css"
            elif self.path == "/workspace.js":
                data, mime = RICH_JS, "text/javascript"
            else:
                if self.path.startswith("/page/"):
                    loaded.add(self.path)
                data = PAGE + RICH if rich else PAGE
                mime = "text/html"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"

            def page_url(index):
                host = f"space{index % 7}.localhost" if rich else "127.0.0.1"
                return f"http://{host}:{server.server_port}/page/{index}"

            profile = prepare_restore_fixture(Path(tmp), origin, today_count=0 if saved_only else 6,
                                              page_url=page_url, selected=57 if native_file else 0)
            selected_url = page_url(57 if native_file else 0)
            if native_file:
                selected_file = Path(tmp) / "visible-fixture.html"
                selected_file.write_bytes(PAGE)
            for index in range(runs + 1):
                workspace_args = workspace_launch_arguments(profile, pending=index == 0)
                if native_file and index == 0:
                    # Seed the local page reliably on an isolated desktop, where
                    # Windows can reject USER32 initialization in the network utility.
                    # Measured restarts exercise the ordinary out-of-process service.
                    workspace_args += " --enable-features=NetworkServiceInProcess2"
                # This uses the same Windows command-line quoting as the shortcut and handler.
                args = f'"{executable}" {workspace_args} --remote-debugging-port=0 --window-size=1440,900'
                if trace_dir:
                    trace = trace_dir / ("import.json" if index == 0 else f"restart-{index}.json")
                    if trace.exists():
                        raise FileExistsError(trace)
                    categories = "startup,browser,loading,toplevel,content,media,extensions,gpu,benchmark,cc,views,devtools.timeline,blink.user_timing"
                    args += (f" --trace-startup={categories} --trace-startup-duration=10"
                             f' --trace-startup-format=json --trace-startup-file="{trace.resolve()}"')
                if headless:
                    args += " --headless"
                (profile / "DevToolsActivePort").unlink(missing_ok=True)
                loaded.clear()
                start = time.time_ns() // 1_000_000
                browser = subprocess.Popen(args)
                try:
                    probe = Path(__file__).with_name("restore_paint_probe.mjs")
                    command = ["node", str(probe), str(profile), selected_url, str(start)]
                    if native_file and index == 0:
                        selected_url = selected_file.as_uri()
                        command.append(selected_url)
                    output = subprocess.check_output(command, timeout=60)
                    phase = ("fixture-seed" if native_file else "import") if index == 0 else "restart"
                    print(json.dumps({"phase": phase,
                                      "requestedPages": len(loaded), **json.loads(output)}), flush=True)
                    assert browser.wait(timeout=65) == 0
                finally:
                    if browser.poll() is None:
                        browser.kill()
                        browser.wait()
        finally:
            server.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--headless", action="store_true", help="Use a virtual visible viewport without focusing the desktop")
    parser.add_argument("--saved-only", action="store_true", help="Put the six Today pages among the sleeping saved pins for comparison")
    parser.add_argument("--rich", action="store_true", help="Render a dashboard on seven distinct loopback sites with external CSS and JavaScript")
    parser.add_argument("--native-file", action="store_true", help="Navigate the selected fixture to local HTML before restarting on a private desktop")
    parser.add_argument("--startup-traces", type=Path, help="Retain import and per-restart Chromium traces in this folder")
    args = parser.parse_args()
    measure(args.executable, args.runs, args.headless, args.saved_only, args.rich, args.native_file, args.startup_traces)
