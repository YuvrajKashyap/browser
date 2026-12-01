"""Check real per-tab mute flags during loopback media playback and after restart."""
import argparse
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
from urllib.parse import urlsplit
import wave

from tests.timed_archive_smoke import launched, wait_for


def check(executable, scratch):
    playback = set()
    reports = []
    sound = io.BytesIO()
    with wave.open(sound, "wb") as stream:
        stream.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        stream.writeframes(bytes(16000))  # One second of silence.

    class Media(BaseHTTPRequestHandler):
        def do_GET(self):
            is_wave = self.path == "/silent.wav"
            body = sound.getvalue() if is_wave else (
                b'<audio autoplay loop src="/silent.wav"></audio><script>'
                b'document.querySelector("audio").ontimeupdate=e=>{if(e.target.currentTime>0)'
                b'fetch("/playing?"+location.pathname,{method:"POST"})}</script>')
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav" if is_wave else "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def do_POST(self):
            if self.path.startswith("/playing?"):
                playback.add(urlsplit(self.path).query)
            elif self.path == "/report":
                reports.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *_):
            pass

    with tempfile.TemporaryDirectory(dir=scratch, prefix="browsr-audio-") as temp, \
            ThreadingHTTPServer(("127.0.0.1", 0), Media) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            root = Path(temp)
            profile = root / "user"
            (profile / "Default").mkdir(parents=True)
            ext = root / "probe"
            ext.mkdir()
            origin = f"http://127.0.0.1:{server.server_port}"
            (ext / "manifest.json").write_text(json.dumps({
                "name": "Synthetic audio state reader", "version": "1", "manifest_version": 3,
                "permissions": ["tabs"], "host_permissions": ["http://127.0.0.1/*"],
                "background": {"service_worker": "reader.js"}}))
            (ext / "reader.js").write_text(
                f"const origin={json.dumps(origin)};\n" +
                """async function read() {
  const state = {};
  for (const tab of await chrome.tabs.query({})) {
    if (tab.url?.startsWith(origin + "/"))
      state[new URL(tab.url).pathname] = tab.mutedInfo.muted;
  }
  await fetch(origin + "/report", {method:"POST", body:JSON.stringify(state)});
}
chrome.runtime.onStartup.addListener(read);
chrome.tabs.onUpdated.addListener(read);
setInterval(read, 1200);
read();
""")
            space = "01234567012345670123456701234567"
            tabs = [dict(source=k, url=f"{origin}/{k}", kind="today", title=k, space=space,
                         muted=(k == "quiet")) for k in ("quiet", "allowed")]
            (profile / "Browsr import.json").write_text(json.dumps({
                "version": 1, "active": space, "selected": "quiet", "tabs": tabs,
                "spaces": [{"id": space, "name": "Audio", "color": -1, "icon": ""}]}))
            flags = ["--load-extension=" + str(ext), "--disable-extensions-except=" + str(ext),
                     "--autoplay-policy=no-user-gesture-required"]
            for first in (True, False):
                reports.clear()
                playback.clear()
                with launched(executable, profile, importing=first, headless=True, extra_args=flags):
                    wait_for(lambda: {"/quiet": True, "/allowed": False} in reports, 60)
                    wait_for(lambda: "/quiet" in playback, 40)
            print("PASS per-tab mute and allow during silent media playback on import and restart")
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    check(args.executable, args.scratch)
