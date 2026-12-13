"""Verify three exact offline Astro pages, with no corpus build or upload."""
from collections import Counter
import gzip
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import subprocess
from threading import Thread

from chrome_ready import chrome_page

PREFIX = "/us-code-tracker/statute/title-2/"
PINS = [
    ("chapter-25/section-1511/", "1511", "2d24c32c54a4f5f64571b57988536cb34e9c9861b855799c1e9967dc00fa105a", "Cost of regulations"),
    ("chapter-25/section-1532/", "1532", "390b6fd42581b77fc5962b95a4050b910ef3106c35d25d3bfccb5be4e05709bd", "Statements to accompany significant regulatory actions"),
    ("chapter-17a/section-658/", "658", "7e220aedc46b47ae93071c7e66ae31c1e89273d5625bca85957e125805b5fe58", "Definitions"),
]
ANCHORS = ["subsec-a","subsec-b","subsec-b-1","subsec-b-2","subsec-c"]
NEGATIVE = b"""<!doctype html><style>aside{position:fixed;inset:0;background:white;z-index:100}</style><main><a id="covered" href="/wrong">Covered</a></main><aside></aside>"""


def main():
    directory=Path(__file__).with_name("citation-fixture")
    contents={"/covered":NEGATIVE}
    articles=[]
    for rel, section, digest, label in PINS:
        path=PREFIX+rel
        data=gzip.decompress((directory/f"{section}.html.gz").read_bytes())
        if sha256(data).hexdigest()!=digest:
            raise SystemExit(f"Wrong fixture digest for section {section}")
        contents[path]=data
        articles.append(dict(path=path,digest=digest,heading=f"§ {section}. {label}",
            back=path.rsplit("/",2)[0].replace("/statute/","/browse/")+"/"))
    visits=Counter()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_GET(self):
            visits[self.path]+=1
            if self.path not in contents:
                self.send_error(404)
                return
            data=contents[self.path]
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    cases=[]
    for target, owner in [(articles[1],"subsec-b-1"),(articles[2],"subsec-c")]:
        cases.extend([dict(articles[0],anchors=ANCHORS),dict(target,click=True,linkOwner=owner)])
    script=Path(__file__).with_name("citation-pointer-canary.mjs")
    with HTTPServer(("127.0.0.1",0),Handler) as server:
        worker=Thread(target=server.serve_forever,daemon=True)
        worker.start()
        origin=f"http://127.0.0.1:{server.server_port}"
        try:
            with chrome_page() as endpoint:
                try:
                    result=subprocess.run(
                        ["node",str(script)], input=json.dumps([endpoint,origin,cases]),
                        text=True,capture_output=True,timeout=80,
                    )
                except subprocess.TimeoutExpired:
                    raise SystemExit("Citation pointer experiment timed out") from None
                print(result.stdout.replace(endpoint,"[loopback debugger]").strip())
                print(result.stderr.replace(endpoint,"[loopback debugger]").strip())
                if result.returncode:
                    raise SystemExit(f"Citation pointer experiment failed (exit {result.returncode})")
        finally:
            server.shutdown()
            worker.join(timeout=2)
    for target in articles[1:]:
        if visits[target["path"]]!=1:
            raise SystemExit("Expected exactly one native GET per citation destination")
    if visits["/wrong"]!=0:
        raise SystemExit("Occluded-link negative made an unexpected request")
    print("Both exact fixture citations verified with a native click; covered link stayed inert.")


if __name__=="__main__":
    main()
