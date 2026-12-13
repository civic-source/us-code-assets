"""Cross-check a single OLRC member and census structural cases; never render."""
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree as ET
from zipfile import ZipFile

NS="{http://xml.house.gov/schemas/uslm/1.0}"
SHAPES={"table","ref","list","continuation","quotedContent","footnote","quotedText"}
HIERARCHY={"uscDoc","main","title","subtitle","chapter","subchapter","part","subpart","division","subdivision","article","level"}
LEGAL_ANCESTORS={NS+name for name in HIERARCHY}
TITLE25={"title":25,"member":"usc25.xml","edition":"Online@119-154",
         "sha256":"6dc814f74aa1ceb18c779660b47432f3a9881c4bb92b670b8c65f4e3853b5a8e"}
TITLE25_COUNTS={"rows":2495,"eligible":2364,"exclusiveChapters":58,
                "held":{"quoted":95,"ranged":19,"grouped":16,"nested":1}}


def load_projection(path, expected):
    raw=path.read_bytes()
    if sha256(raw).hexdigest()!=expected or len(raw)>256*1024:
        raise ValueError("owner projection digest or length mismatch")
    return json.loads(gzip.decompress(raw))


def open_member(path, p):
    if path.stat().st_size>8*1024**2:
        raise ValueError("unbounded title ZIP")
    with ZipFile(path) as archive:
        listing=archive.infolist()
        if len(listing)!=1 or listing[0].filename!=p["member"] or listing[0].file_size>64*1024**2:
            raise ValueError("unexpected title ZIP content")
        blob=archive.read(listing[0])
    if sha256(blob).hexdigest()!=p["sha256"] or b"<!DOCTYPE" in blob or b"<!ENTITY" in blob:
        raise ValueError("invalid pinned official member")
    return ET.fromstring(blob)


def order(path):
    return tuple(map(int,path.split("/")))


def label(node):
    value=node.find(NS+"num")
    return None if value is None else value.get("value")


def normalize(s):
    if not s:
        raise ValueError("missing source label")
    result=s.lower().replace("–","-").replace("—","-")
    if not re.fullmatch(r"[a-z0-9-]+",result):
        raise ValueError("unsupported source label")
    return result


def inspect(root, projection):
    title=projection["title"]
    title_id=f"/us/usc/t{title}"
    editions=[e.text for e in root.iter(NS+"docPublicationName")]
    if root.tag!=NS+"uscDoc" or root.get("identifier")!=title_id or editions!=[projection["edition"]]:
        raise ValueError("wrong source title/edition")
    rows=projection["rows"]
    scopes={r["locator"]:r for r in rows}
    if len(scopes)!=len(rows):
        raise ValueError("duplicate owner locator")
    observed=set()
    routes=set()
    chapters=defaultdict(list)
    dispositions=Counter()
    shapes=defaultdict(list)
    generic_levels=[]
    ancestry_witnesses={}

    def visit(node,parents,locator):
        if node.tag==NS+"section":
            if locator not in scopes:
                raise ValueError(f"unrecorded source section {locator}")
            row=scopes[locator]
            if node.get("identifier")!=row["identifier"] or node.get("id")!=row["xmlId"]:
                raise ValueError(f"source-owner mismatch {locator}")
            if row["state"]=="eligible-private":
                if row["kind"]!="regular":
                    raise ValueError("nonregular owner accidentally admitted")
                ancestry=[(p.tag,"/".join(locator.split("/")[:i+1])) for i,p in enumerate(parents)]
                invalid=[(tag,path) for tag,path in ancestry if tag not in LEGAL_ANCESTORS]
                if node.get("identifier") in {title_id+"/s"+part for part in ("1451","1452","1453")}:
                    ancestry_witnesses[node.get("identifier")]=ancestry
                if invalid:
                    raise ValueError(f"not a direct regular source owner {locator}: {invalid}")
                if any(p.tag==NS+"level" for p in parents):
                    generic_levels.append(locator)
                parent_chapter=next((n for n in reversed(parents) if n.tag==NS+"chapter"),None)
                if parent_chapter is None:
                    raise ValueError(f"section with no publisher chapter {locator}")
                chapter_number=normalize(label(parent_chapter))
                section_number=normalize(label(node))
                route=f"statute/title-{title}/chapter-{chapter_number}/section-{section_number}/index.html"
                if route!=row["route"] or route in routes:
                    raise ValueError(f"source route/ownership mismatch {locator}: {route}")
                routes.add(route)
                chapters[chapter_number].append(route)
                def visit_content(x,in_notes=False,in_quote=False):
                    if x is not node and x.tag==NS+"section":
                        return
                    name=x.tag.rsplit("}",1)[-1]
                    inside=in_notes or name in ("notes","note","sourceCredit")
                    lane="editorial" if inside else "operative"
                    if in_quote:
                        lane+="-quotation"
                    if name in SHAPES:
                        bucket=f"{lane}:{name}"
                        if not shapes[bucket] or shapes[bucket][-1]!=route:
                            shapes[bucket].append(route)
                    for child in x:
                        visit_content(child,inside,in_quote or name in ("quotedContent","quotedText"))
                visit_content(node)
            else:
                if row["state"]!="withheld" or row.get("route") is not None:
                    raise ValueError("unapproved disposition or withheld route")
                dispositions[row["reason"]]+=1
            observed.add(locator)
        for pos,child in enumerate(node,1):
            visit(child,parents+(node,),locator+"/"+str(pos))

    visit(root,(),"1")
    if observed!=scopes.keys():
        raise ValueError("frozen source inventory has missing rows")
    return dict(edition=projection["edition"],title=title,memberSha256=projection["sha256"],
            rows=len(observed),eligible=len(routes),exclusiveChapters=len(chapters),
            held=dict(sorted(dispositions.items())),genericLevelOwners=len(generic_levels),
            firstGenericLevelLocator=generic_levels[0] if generic_levels else None,
            ancestryWitnesses=ancestry_witnesses,shapeCounts={k:len(v) for k,v in sorted(shapes.items())},
            firstShapeWitness={k:v[0] for k,v in sorted(shapes.items())})


if __name__=="__main__":
    projection=load_projection(Path(sys.argv[2]),sys.argv[3])
    if any(projection[key]!=value for key,value in TITLE25.items()):
        raise ValueError("unexpected Title 25 source binding")
    source=open_member(Path(sys.argv[1]),projection)
    result=inspect(source,projection)
    if any(result[key]!=value for key,value in TITLE25_COUNTS.items()):
        raise ValueError("unexpected Title 25 closed inventory")
    nested,=[r for r in projection["rows"] if r["reason"]=="nested"]
    trial=dict(projection,rows=[
        dict(r,state="eligible-private",kind="regular",route="statute/title-25/chapter-1/section-987654/index.html")
        if r is nested else r for r in projection["rows"]
    ])
    try:
        inspect(source,trial)
    except ValueError as error:
        if not str(error).startswith(f"not a direct regular source owner {nested['locator']}: "):
            raise
    else:
        raise ValueError("nested owner mutation passed")
    print("Nested source owner promotion mutation refused.")
    print(json.dumps(result,sort_keys=True))
