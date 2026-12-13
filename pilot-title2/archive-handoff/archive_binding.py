"""Read-only adapter for the archived *private* search control, not production."""
from collections import defaultdict
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from pathlib import Path
import gzip
import json
import mimetypes

from verify_v6_archive import read_checkpoint, SCOPE

ROOT = Path(__file__).resolve().parent
PREFIX = "/us-code-tracker/"
ZIP = "3880fb72869b9748b4008174f989729b494f2ec616870df620f356964d92fde0"
LOADER = "c46ccb7fb72bda2d6c49d4f20db088b6a6810eccda2b56821cc63349fba91b7a"
SOURCE = "iddcde37d0-3a6e-11f1-a0f3-db3efcbbb4ee"
SOURCE_ROUTE = PREFIX + "statute/title-2/chapter-25/section-1511/"
SOURCE_HTML = "2d24c32c54a4f5f64571b57988536cb34e9c9861b855799c1e9967dc00fa105a"


def H(data):
    return sha256(data).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def pinned(path, digest):
    data = path.read_bytes()
    if H(data) != digest:
        raise ValueError("private archived input digest mismatch")
    return data


class Document(HTMLParser):
    def __init__(self, data):
        super().__init__()
        self.headings = []
        self.links = []
        self.heading = None
        self.feed(data.decode("utf-8"))

    def handle_starttag(self,t,attributes):
        attrs=dict(attributes)
        if t=="h1":
            self.heading=[]
        if t=="a" and "href" in attrs:
            self.links.append(attrs["href"])

    def handle_endtag(self,t):
        if t=="h1" and self.heading is not None:
            self.headings.append("".join(self.heading).strip())
            self.heading=None

    def handle_data(self,data):
        if self.heading is not None:
            self.heading.append(data)


def verify_boundary(scope, members):
    expected = [row for row in scope if row["state"]=="eligible-private"]
    if len(expected)!=1544 or len(scope)!=1638:
        raise ValueError("scope coverage changed")
    eligible = {row["route"]:row for row in expected}
    chapters=defaultdict(list)
    for r in sorted(expected,key=lambda x:tuple(map(int,x["locator"].split("/")))):
        route=r["route"]
        chapter=route.rsplit("/",2)[0].replace("statute/","browse/",1)
        chapters[chapter].append(PREFIX+route[:-10])
    if len(chapters)!=47:
        raise ValueError("chapter count changed")
    for chapter, ordered in chapters.items():
        if Document(members["reader/"+chapter+"/index.html"]).links!=ordered:
            raise ValueError("chapter link order changed")
    return eligible


class ArchiveBinding:
    def __init__(self, zip_path, scope_path):
        data, report = read_checkpoint(zip_path, ZIP)
        if H(data["transition.json"]) != report["transition"]:
            raise ValueError("transition binding changed")
        rows=json.loads(gzip.decompress(pinned(scope_path,SCOPE)))
        eligible=verify_boundary(rows,data)
        originals=json.loads(data["routes.json"])
        if not originals["edition"]=="pl-119-154":
            raise ValueError("wrong archive edition")
        owners=originals["owners"]
        if set(owners)!={PREFIX+x[:-10] for x in eligible}:
            raise ValueError("wrong archive owners")
        self.data=data
        self.routes={}
        self.reader={}
        self.loader=pinned(ROOT/"search.js",LOADER)
        for member,row in eligible.items():
            route=PREFIX+member[:-10]
            body_path="reader/"+member
            raw=data[body_path]
            headings=Document(raw).headings
            if len(headings)!=1 or owners[route]!=[row["xmlId"],row["locator"],H(raw)]:
                raise ValueError("foreign route or owner")
            key="2/"+row["identifier"].split("/s")[-1]
            if key in self.routes:
                raise ValueError("ambiguous exact citation")
            self.routes[key]=[route,headings[0],H(raw)]
        for member in data:
            if member.startswith(("reader/statute/","reader/browse/")) and member.endswith("/index.html"):
                self.reader[PREFIX+member.removeprefix("reader/")[:-10]]=member
        if owners[SOURCE_ROUTE] != [SOURCE,"1/2/1/42/8/3",SOURCE_HTML] or self.routes["2/1511"][0]!=SOURCE_ROUTE:
            raise ValueError("wrong section 1511 identity")
        self.bundle={p.removeprefix("pagefind/"):p for p in data if p.startswith("pagefind/")}
        if "pagefind.js" not in self.bundle:
            raise ValueError("missing Pagefind runtime")
        bundle_inventory={r:H(data[p]) for r,p in self.bundle.items()}
        # Match the original search control's namespace construction.
        self.generation=H(json.dumps(bundle_inventory, sort_keys=True).encode())
        values=dict(edition="PL119-154",indexes={"2":self.generation},routes=self.routes)
        self.manifest=canonical(values)
        self.manifest_pin=H(self.manifest)
        self.stale=canonical(dict(values,indexes={"2":"0"*64}))
        self.manifest_name=f"manifest-{self.manifest_pin}.json"

    def response(self, path, stale=False):
        search=PREFIX+"search/"
        bundle=PREFIX+"bundles/"+self.generation+"/"
        if path in self.reader:
            return "text/html; charset=utf-8", self.data[self.reader[path]]
        if path==search:
            href, label, _=self.routes["2/1511"]
            markup=('<!doctype html><html lang=en><meta charset=utf-8><title>Private archive reader</title>'
                '<main><h1>Search Title 2</h1><form><label>Title <select><option value="2">Title 2</option></select></label>'
                '<label>Words <input required></label><button>Search</button></form><p role="status"></p><ol id="results"></ol>'
                '<h2>Exact citations</h2><ul><li><a href="'+escape(href)+'">'+escape(label)+'</a></li></ul></main>'
                '<script type="module" src="search.js" data-manifest="'+self.manifest_pin+'"></script></html>')
            return "text/html; charset=utf-8", markup.encode()
        if path==search+"search.js":
            return "text/javascript; charset=utf-8", self.loader
        if path==search+self.manifest_name:
            return "application/json", self.stale if stale else self.manifest
        if path.startswith(bundle) and path[len(bundle):] in self.bundle:
            member=self.bundle[path[len(bundle):]]
            return mimetypes.guess_type(member)[0] or "application/octet-stream", self.data[member]
        return None
