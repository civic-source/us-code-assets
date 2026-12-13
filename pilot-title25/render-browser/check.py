"""Serve the seven preverified private Astro HTML files; no production."""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import gzip
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"pilot-title2"))
from chrome_ready import chrome_page

P="/us-code-tracker/"
INDEX=P+"private-title25-witnesses/"
CASES=[
    ["1451",P+"statute/title-25/chapter-17/section-1451/",P+"browse/title-25/chapter-17/"],
    ["13d–1",P+"statute/title-25/chapter-1/section-13d-1/",P+"browse/title-25/chapter-1/"],
    ["5502",P+"statute/title-25/chapter-47/section-5502/",P+"browse/title-25/chapter-47/"],
]


def main():
    folder=Path(__file__).resolve().parent
    compressed=(folder/"fixtures.json.gz").read_bytes()
    expected="8d8f97bfbff13c0b35139377816ecd284a767c67455c652db42a777964cf7191"
    assert sha256(compressed).hexdigest()==expected and len(compressed)<32*1024
    files=json.loads(gzip.decompress(compressed))
    assert set(files)=={INDEX,*(u for row in CASES for u in row[1:])}
    for row in files.values():
        raw=row["html"].encode("utf-8")
        assert row["sha256"]==sha256(raw).hexdigest()
        assert b'<meta name="robots" content="noindex">' in raw and b"<script" not in raw
        row["raw"]=raw

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_GET(self):
            row=files.get(urlsplit(self.path).path)
            if not row:
                self.send_error(404)
                return
            body=row["raw"]
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        worker=Thread(target=server.serve_forever,daemon=True)
        worker.start()
        origin=f"http://127.0.0.1:{server.server_port}"
        try:
            with chrome_page() as endpoint:
                manifest={key:row["sha256"] for key,row in files.items()}
                try:
                    result=subprocess.run(["node",str(folder/"verify.mjs")],
                        input=json.dumps([endpoint,origin,INDEX,CASES,manifest]),
                        text=True,capture_output=True,timeout=120)
                except subprocess.TimeoutExpired:
                    raise SystemExit("Title 25 browser test exceeded time bound") from None
                print(result.stdout.replace(endpoint,"[loopback debugger]").strip())
                print(result.stderr.replace(endpoint,"[loopback debugger]").strip())
                if result.returncode:
                    raise SystemExit(f"Title 25 browser test failed (exit {result.returncode})")
        finally:
            server.shutdown()
            worker.join(timeout=2)


if __name__=="__main__":
    main()
