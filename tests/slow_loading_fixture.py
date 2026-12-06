"""Serve a deterministic slow-loading page for native toolbar checks.

Run with `python -m tests.slow_loading_fixture`. The printed loopback URL
responds immediately, then holds the document open for six seconds.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import time


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(b"<title>Loading fixture</title><p>Loading")
            self.wfile.flush()
            time.sleep(6)
            self.wfile.write(b" complete</p>")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            # Stopping the load is one of the states this fixture exercises.
            pass


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    print(f"http://127.0.0.1:{server.server_port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
