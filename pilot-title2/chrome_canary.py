"""Exercise real, no-JavaScript CDP navigation before expensive corpus work."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
import threading

from chrome_ready import chrome_page

PAGE = b'<!doctype html><title>Canary</title><h1>Chrome readiness canary</h1><script>document.querySelector("h1").textContent="Scripts enabled";</script>'


class CanaryPage(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/canary":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def run_cdp(script, endpoint, origin):
    payload = json.dumps([endpoint, origin, sha256(PAGE).hexdigest()])
    try:
        result = subprocess.run(
            ["node", str(script)], input=payload, text=True,
            capture_output=True, timeout=15,
        )
    except subprocess.TimeoutExpired:
        raise SystemExit("Canary CDP check timed out") from None
    if result.returncode:
        raise SystemExit(f"Canary CDP check failed (exit {result.returncode})")
    marker = "Canary verified loopback navigation, HTTP 200, exact body and no-JS heading."
    if result.stdout.strip() != marker:
        raise SystemExit("Canary CDP check returned no verified result")
    print(marker)


def main():
    with HTTPServer(("127.0.0.1", 0), CanaryPage) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        origin = f"http://127.0.0.1:{server.server_port}/canary"
        script = Path(__file__).with_name("chrome_canary.mjs")
        try:
            with chrome_page() as endpoint:
                run_cdp(script, endpoint, origin)
        finally:
            server.shutdown()
            worker.join(timeout=2)


if __name__ == "__main__":
    main()
