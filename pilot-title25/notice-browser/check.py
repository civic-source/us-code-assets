from hashlib import sha256
import gzip
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from subprocess import run
from threading import Thread
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"pilot-title2"))
from chrome_ready import chrome_page

folder=Path(__file__).resolve().parent
prefix='/us-code-tracker/'
chapter=prefix+'browse/title-25/chapter-4/'
section=prefix+'statute/title-25/chapter-4/section-100/'
f=(folder/'fixtures.json.gz').read_bytes()
assert len(f)<4096 and sha256(f).hexdigest()=='fbaf3a202ff133361f94ccf5ff5b1c1ca9a46db6f3883e7f394357b22dd7483c'
plain=gzip.decompress(f)
assert len(plain)<8192
rows=json.loads(plain)
assert set(rows)=={chapter,section}
files={}
for route,row in rows.items():
    raw=row['html'].encode('utf-8')
    assert sha256(raw).hexdigest()==row['sha256']
    assert b'<meta name="robots" content="noindex">' in raw
    assert raw.count(b'<script')==(route==section)
    if route==section:
        assert b'<script type="application/ld+json">' in raw
    files[route]=raw

class Serve(BaseHTTPRequestHandler):
    def log_message(self,*_):
        pass
    def do_GET(self):
        raw=files.get(urlsplit(self.path).path)
        if raw is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Content-Length',str(len(raw)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(raw)

with ThreadingHTTPServer(('127.0.0.1',0),Serve) as server:
    t=Thread(target=server.serve_forever,daemon=True)
    t.start()
    try:
        with chrome_page() as endpoint:
            args=[endpoint,f'http://127.0.0.1:{server.server_port}',chapter,[section],{p:sha256(b).hexdigest() for p,b in files.items()}]
            run(['node',str(folder/'verify.mjs')],input=json.dumps(args),text=True,check=True,timeout=30)
    finally:
        server.shutdown()
        t.join(timeout=2)
