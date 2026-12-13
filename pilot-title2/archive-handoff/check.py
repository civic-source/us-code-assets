"""Verify a scratch archive-backed reader with the original private search loader."""
from collections import Counter
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
from urllib.parse import urlsplit

from archive_binding import ArchiveBinding, H, PREFIX, SOURCE_HTML, SOURCE_ROUTE
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from chrome_ready import chrome_page


def open_server(stack, binding, stale):
    visits=Counter()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass
        def do_GET(self):
            leaf=urlsplit(self.path).path
            visits[leaf]+=1
            payload=binding.response(leaf,stale=stale)
            if payload is None:
                self.send_error(404)
                return
            content_type, data=payload
            self.send_response(200)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            self.wfile.write(data)
    s=stack.enter_context(ThreadingHTTPServer(("127.0.0.1",0),Handler))
    w=Thread(target=s.serve_forever,daemon=True)
    w.start()
    stack.callback(w.join,2)
    stack.callback(s.shutdown)
    return f"http://127.0.0.1:{s.server_port}",visits


def main():
    binding=ArchiveBinding(Path(sys.argv[1]),Path(sys.argv[2]))
    assert H(binding.response(SOURCE_ROUTE)[1])==SOURCE_HTML
    assert H(binding.response(PREFIX+"search/"+binding.manifest_name)[1])==binding.manifest_pin
    assert H(binding.response(PREFIX+"search/"+binding.manifest_name,stale=True)[1])!=binding.manifest_pin
    assert binding.response(PREFIX+"bundles/"+"0"*64+"/pagefind.js") is None
    print("Verified archive-only handoff inventory:",len(binding.routes),len(binding.reader),len(binding.bundle),flush=True)
    with ExitStack() as stack:
        valid,yes=open_server(stack,binding,False)
        stale,no=open_server(stack,binding,True)
        endpoint=stack.enter_context(chrome_page())
        try:
            r=subprocess.run(["node",str(Path(__file__).with_name("verify.mjs"))],
                input=json.dumps([endpoint,valid,stale,SOURCE_ROUTE,SOURCE_HTML,binding.generation,binding.manifest_name]),
                text=True,capture_output=True,timeout=100)
        except subprocess.TimeoutExpired:
            raise SystemExit("Archive browser proof timed out") from None
        print(r.stdout.replace(endpoint,"[loopback debugger]").strip())
        print(r.stderr.replace(endpoint,"[loopback debugger]").strip())
        if r.returncode:
            raise SystemExit(f"Archive browser proof failed (exit {r.returncode})")
        manifest=PREFIX+"search/"+binding.manifest_name
        bundle=PREFIX+"bundles/"+binding.generation+"/pagefind.js"
        assert yes[manifest]>=1 and yes[bundle]>=1 and yes[SOURCE_ROUTE]>=3
        assert no[manifest]>=1 and not any("/bundles/" in url for url in no)
        assert no[SOURCE_ROUTE]==1
        print("Direct citations remained readable; stale manifest resulted in no bundle request.")


if __name__=="__main__":
    main()
