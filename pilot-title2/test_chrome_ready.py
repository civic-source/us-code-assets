import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from chrome_canary import run_cdp
from http.server import BaseHTTPRequestHandler, HTTPServer

from chrome_ready import BrowserReadinessError, announcement, discover_page, wait_for_page

KEY = "317b5e4c-7bca-4bde-be48-8cd9a1581cb9"


class ReadyTests(unittest.TestCase):
    def test_announcement(self):
        self.assertEqual(announcement(f"DevTools listening on ws://127.0.0.1:4321/devtools/browser/{KEY}"), (4321, KEY))
        self.assertIsNone(announcement("unrelated D-Bus warning"))
        for authority in ("example.org:4321", "127.0.0.1:65536", "user@127.0.0.1:4321", "127.0.0.1:00080"):
            with self.subTest(authority=authority), self.assertRaises(BrowserReadinessError):
                announcement(f"DevTools listening on ws://{authority}/devtools/browser/{KEY}")
        with self.assertRaises(BrowserReadinessError):
            announcement(f"DevTools listening on ws://127.0.0.1:4321/devtools/browser/{KEY}?ignored")

    def test_node_error_redacts_debugger_url(self):
        endpoint = "ws://127.0.0.1:4321/devtools/page/PAGE1"
        with patch("chrome_canary.subprocess.run", return_value=subprocess.CompletedProcess([], 7, "", endpoint)) as run:
            with self.assertRaisesRegex(SystemExit, r"^Canary CDP check failed \(exit 7\)$"):
                run_cdp(Path("canary.mjs"), endpoint, "http://127.0.0.1:8080/canary")
            self.assertNotIn(endpoint, run.call_args.args[0])
            self.assertIn(endpoint, run.call_args.kwargs["input"])
        with patch("chrome_canary.subprocess.run", side_effect=subprocess.TimeoutExpired([endpoint], 15)):
            with self.assertRaisesRegex(SystemExit, "^Canary CDP check timed out$"):
                run_cdp(Path("canary.mjs"), endpoint, "http://127.0.0.1:8080/canary")

    def test_discovery(self):
        scenario = ["valid"]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                base = f"ws://127.0.0.1:{self.server.server_port}"
                if scenario[0] == "redirect":
                    self.send_response(302)
                    self.send_header("Location", "http://example.org:1234/")
                    self.end_headers()
                    return
                if scenario[0] == "not-ready":
                    self.send_error(503)
                    return
                if self.path == "/json/version":
                    endpoint = f"{base}/devtools/browser/{KEY}"
                    value = {"webSocketDebuggerUrl": endpoint if scenario[0] != "wrong-browser" else endpoint + "0"}
                else:
                    endpoint = f"{base}/devtools/page/PAGE1"
                    if scenario[0] == "foreign-page":
                        endpoint = endpoint.replace("127.0.0.1", "example.org")
                    value = [{"type": "page", "url": "about:blank", "webSocketDebuggerUrl": endpoint}]
                    if scenario[0] == "ambiguous":
                        value *= 2
                    if scenario[0] == "wrong-url":
                        value[0]["url"] = "data:text/html,other"
                body = json.dumps(value).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                port = server.server_port
                self.assertEqual(discover_page(port, KEY), f"ws://127.0.0.1:{port}/devtools/page/PAGE1")
                command = [sys.executable, "-c", "import sys,time; print(sys.argv[1], file=sys.stderr, flush=True); time.sleep(8)"]
                line = f"DevTools listening on ws://127.0.0.1:{port}/devtools/browser/{KEY}"
                with tempfile.TemporaryDirectory() as tmp:
                    log = Path(tmp) / "chrome.stderr"
                    with log.open("wb") as output, subprocess.Popen(command + [line], stderr=output) as fake:
                        try:
                            self.assertEqual(wait_for_page(fake, log, 2), f"ws://127.0.0.1:{port}/devtools/page/PAGE1")
                            self.assertFalse((Path(tmp) / "DevToolsActivePort").exists())
                        finally:
                            fake.terminate()
                    with log.open("wb") as output, subprocess.Popen([sys.executable, "-c", "pass"], stderr=output) as fake:
                        fake.wait(timeout=2)
                        with self.assertRaisesRegex(BrowserReadinessError, "exited"):
                            wait_for_page(fake, log, 1)
                    with log.open("wb") as output, subprocess.Popen(command + [line + "\n" + line.replace(KEY, KEY.replace("317b", "217b"))], stderr=output) as fake:
                        try:
                            with self.assertRaisesRegex(BrowserReadinessError, "conflicting"):
                                wait_for_page(fake, log, 2)
                        finally:
                            fake.terminate()
                    with log.open("wb") as output, subprocess.Popen(command + ["unrelated"], stderr=output) as fake:
                        try:
                            with self.assertRaisesRegex(BrowserReadinessError, "timed out"):
                                wait_for_page(fake, log, 0.12)
                        finally:
                            fake.terminate()
                for tag in ("redirect", "wrong-browser", "foreign-page", "ambiguous", "wrong-url"):
                    scenario[0] = tag
                    with self.subTest(tag=tag), self.assertRaises(BrowserReadinessError):
                        discover_page(port, KEY)
                scenario[0] = "not-ready"
                self.assertIsNone(discover_page(port, KEY))
            finally:
                server.shutdown()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
