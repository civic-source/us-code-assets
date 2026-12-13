"""Preserve only exact, owner-bound XML slices for three nonpublishing witnesses."""
import base64
from copy import copy
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree as ET
from xml.parsers import expat
from xml.sax.saxutils import quoteattr
from zipfile import ZipFile

from audit import NS, TITLE25, TITLE25_COUNTS, inspect, load_projection

PINS = [
    ("1451","1/2/1/24/4/2","/us/usc/t25/s1451","id625388af-4962-11f1-add1-b56d3fa293fa","chapter-17/section-1451"),
    ("13d–1","1/2/1/6/25","/us/usc/t25/s13d–1","id620e41b4-4962-11f1-add1-b56d3fa293fa","chapter-1/section-13d-1"),
    ("5502","1/2/1/59/5","/us/usc/t25/s5502","id62f593d7-4962-11f1-add1-b56d3fa293fa","chapter-47/section-5502"),
]
SCOPE = "cbe66828cdcdcd06d763049aed1e26b35310c60b5d8b0ad7497f2678855b9cd9"
CAP = 131072


def digest(value):
    return sha256(value).hexdigest()


def element_at(root, path):
    positions=path.split("/")
    if positions[0]!="1":
        raise ValueError("invalid root locator")
    for part in positions[1:]:
        pos=int(part)
        if pos<1:
            raise ValueError("invalid child locator")
        root=list(root)[pos-1]
    return root


def archive_member(path, p):
    if path.stat().st_size>8*1024**2:
        raise ValueError("invalid XML ZIP size")
    with ZipFile(path) as z:
        contents=z.infolist()
        if len(contents)!=1 or contents[0].filename!=p["member"] or contents[0].file_size>64*1024**2:
            raise ValueError("unexpected archive member envelope")
        data=z.read(contents[0])
    if digest(data)!=p["sha256"] or b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ValueError("wrong pinned source or unsupported declarations")
    return data


def captured_slices(data, projection, pins):
    if digest(data)!=projection["sha256"] or b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ValueError("unpinned XML source")
    title=projection["title"]
    root=ET.fromstring(data)
    rows={r["locator"]:r for r in projection["rows"]}
    expected={}
    for section, path, identifier, uid, short_route in pins:
        route=f"statute/title-{title}/{short_route}/index.html"
        row=rows.get(path,{})
        node=element_at(root,path)
        if (row.get("state"),row.get("identifier"),row.get("xmlId"),row.get("route"))!=("eligible-private",identifier,uid,route):
            raise ValueError("route/owner not in the frozen eligible inventory")
        if node.tag!=NS+"section" or node.get("id")!=uid or node.get("identifier")!=identifier or path in expected:
            raise ValueError("source owner is wrong or ambiguous")
        expected[path]=(section,row,node)
    p=expat.ParserCreate(namespace_separator="}")
    p.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    pending={}
    frames=[]
    out={}

    def namespace(prefix, uri):
        pending[prefix or ""]=uri or ""

    def start(tag, attrs):
        frame=frames[-1] if frames else None
        if frame:
            frame["count"]+=1
        path=frame["path"]+"/"+str(frame["count"]) if frame else "1"
        scope=dict(frame["ns"]) if frame else {}
        scope.update(pending)
        pending.clear()
        entry={"count":0,"path":path,"ns":scope}
        if path in expected:
            if tag!=NS.removeprefix("{")+"section":
                raise ValueError("unexpected exact-slice tag")
            entry["byteStart"]=p.CurrentByteIndex
        frames.append(entry)

    def end(tag):
        entry=frames.pop()
        if "byteStart" not in entry:
            return
        offset=p.CurrentByteIndex
        end_offset=data.find(b">",offset,offset+100)
        if end_offset<0 or not re.fullmatch(rb"</(?:[A-Za-z_][A-Za-z0-9_.-]*:)?section\s*>",data[offset:end_offset+1]):
            raise ValueError("missing explicit section close tag")
        raw=data[entry["byteStart"]:end_offset+1]
        if not raw or len(raw)>32768:
            raise ValueError("section exceeds the exact-witness byte bound")
        xml_ns="".join(" xmlns"+(":"+key if key else "")+"="+quoteattr(value) for key,value in sorted(entry["ns"].items()))
        wrapped=ET.fromstring(("<witness"+xml_ns+">").encode()+raw+b"</witness>")
        path=entry["path"]
        section,row,authoritative=expected[path]
        authoritative=copy(authoritative)
        authoritative.tail=None
        if len(wrapped)!=1 or ET.tostring(wrapped[0])!=ET.tostring(authoritative):
            raise ValueError("recovered XML differs from authenticated source subtree")
        out[path]=dict(section=section,locator=path,identifier=row["identifier"],xmlId=row["xmlId"],route=row["route"],
            startByte=entry["byteStart"],endByte=end_offset+1,sha256=digest(raw),
            namespaces=entry["ns"],originalXmlBase64=base64.b64encode(raw).decode("ascii"))
    p.StartNamespaceDeclHandler=namespace
    p.StartElementHandler=start
    p.EndElementHandler=end
    p.Parse(data,True)
    if frames or set(out)!=set(expected):
        raise ValueError("exact witness closure failed")
    return [out[path] for _,path,*_ in pins]


def write_witnesses(location, p, witnesses):
    if [w["section"] for w in witnesses]!=["1451","13d–1","5502"]:
        raise ValueError("wrong witness roster")
    body=(json.dumps(dict(schema="civic-title25-source-witnesses/v1",edition=p["edition"],
        scope=SCOPE,member=p["member"],memberSha256=p["sha256"],witnesses=witnesses),
        ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode("utf-8")
    if len(body)>CAP:
        raise ValueError("source witness artifact exceeds byte bound")
    with location.open("xb") as f:
        f.write(body)
    return digest(body)


if __name__=="__main__":
    projection=load_projection(Path(sys.argv[2]),SCOPE)
    if any(projection[k]!=v for k,v in TITLE25.items()):
        raise ValueError("incorrect Title 25 source binding")
    source=archive_member(Path(sys.argv[1]),projection)
    inventory=inspect(ET.fromstring(source),projection)
    if any(inventory[k]!=v for k,v in TITLE25_COUNTS.items()):
        raise ValueError("Title 25 inventory changed")
    witnesses=captured_slices(source,projection,PINS)
    result=write_witnesses(Path(sys.argv[3]),projection,witnesses)
    print("Witness bundle SHA-256:",result)
    for w in witnesses:
        print(w["identifier"],w["locator"],w["sha256"],w["endByte"]-w["startByte"])
