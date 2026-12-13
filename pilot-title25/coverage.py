"""Classify source coverage against verified witness shapes, never admit/render."""
import base64
import gzip
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET
from xml.sax.saxutils import quoteattr

from audit import NS, TITLE25, TITLE25_COUNTS, inspect, load_projection
from excerpt import PINS, SCOPE, archive_member, captured_slices

REFERENCE = "be2066eee2ba4b4188549736c061efc2444df72ea4e9c15ece38822ad0e85837"
EXPECTED_RAW = [
    "da98115bf74bfee8fc15cc8dd334779b5dd141b3ffc050cf3005a544959e8f81",
    "50592c5341bcad9d8318c402956e113d19e8c1b5679f8bf013c85f8191b3490e",
    "e3a73f3aac0b6df9b5f649cd89ca2f30d7f199203429f4477cff058e27d23600",
]
EXPECTED_OCCURRENCES = [
    (71,"bea4fe2c5fc6f0714d6ccab34ec84e89f3b7d71096f74bbd5cd50407765d567d"),
    (100,"07740be16fd1e7b208dbe0dccc3c9329cc5ae1ccdb8cccfa78f94cb688fd5360"),
    (190,"4bc7def241812e8d7d1f85d8d410eee3afc288b169aab9e9a1d77a5978dc2213"),
]
H = "{http://www.w3.org/1999/xhtml}"
BLOCKS = {NS+x for x in ("section","subsection","paragraph","continuation","content","p","note","notes","sourceCredit")}
QUOTATIONS = {NS+"quotedContent",NS+"quotedText"}
INLINE = {NS+x for x in ("ref","date","b","inline","num","heading","quotedContent","quotedText")} | {H+"span"}


def D(blob):
    return sha256(blob).hexdigest()


def json_bytes(v):
    return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()


def visible(s):
    # Do not erase non-ASCII spaces or punctuation.
    return bool(s and s.strip(" \t\r\n"))


def lineage(tag,lane,in_quote):
    if tag in {NS+"note",NS+"notes",NS+"sourceCredit"}:
        lane="editorial"
    return lane, in_quote or tag in QUOTATIONS


def stream(root, absolute):
    def walk(node,parent,path,lane,in_quote):
        context,quoted=lineage(node.tag,lane,in_quote)
        if node.tag in BLOCKS:
            owner=path
        else:
            owner=parent[2] if parent else path
        parent_tag=parent[0] if parent else ""
        key=(parent_tag,node.tag,context,quoted)
        yield ("node",key,path,owner,tuple(sorted(node.attrib)))
        if node.text:
            yield ("text",key,path,owner,node.text)
        for i,child in enumerate(node,1):
            child_path=f"{path}/{i}"
            yield from walk(child,(node.tag,path,owner),child_path,context,quoted)
            if child.tail:
                # A tail belongs to the parent, never the child node or child lane.
                yield ("tail",(child.tag,node.tag,context,quoted),child_path,owner,child.tail)
    yield from walk(root,None,absolute,"operative",False)

def wrapper(row):
    raw=base64.b64decode(row["originalXmlBase64"],validate=True)
    if D(raw)!=row["sha256"]:
        raise ValueError("wrong exact XML witness")
    ns="".join(" xmlns"+(":"+k if k else "")+"="+quoteattr(v) for k,v in sorted(row["namespaces"].items()))
    node,=ET.fromstring(("<witness"+ns+">").encode()+raw+b"</witness>")
    return node


def derive(witnesses):
    if [r["sha256"] for r in witnesses]!=EXPECTED_RAW:
        raise ValueError("reference source samples changed")
    nodes={}
    text=set()
    for w in witnesses:
        for kind,key,_,_,value in stream(wrapper(w),w["locator"]):
            if kind=="node":
                nodes.setdefault(key,set()).add(value)
            elif visible(value):
                text.add((kind,key))
    return nodes,text


def classify(node,path,grammar):
    allowed,text_allowed=grammar
    occurrence_hash=sha256()
    sequence_hash=sha256()
    occurrences=0
    first=None
    for kind,key,here,owner,element in stream(node,path):
        if kind=="node":
            if key not in allowed and first is None:
                first=[kind,here,owner,*key]
            elif key in allowed:
                if element not in allowed[key] and first is None:
                    first=["attribute-combination",here,owner,*key,list(element)]
            if first is None and key[1] in INLINE and any(c.tag not in INLINE for c in node_at(node,path,here)):
                first=["unexpected-block-in-inline",here,owner,*key]
        else:
            occurrences+=1
            sequence_hash.update(json_bytes(element)+b"\n")
            occurrence_hash.update(json_bytes([kind,key,here,owner,element])+b"\n")
            if visible(element) and (kind,key) not in text_allowed and first is None:
                first=["text-placement",here,owner,kind,*key]
    independent_hash=sha256()
    independent_count=0
    for value in node.itertext():
        if value:
            independent_count+=1
            independent_hash.update(json_bytes(value)+b"\n")
    if independent_count!=occurrences or independent_hash.digest()!=sequence_hash.digest():
        raise ValueError(f"source character occurrence stream did not close at {path}")
    return occurrences,occurrence_hash.hexdigest(),first


def node_at(root,base,target):
    if target!=base and not target.startswith(base+"/"):
        raise ValueError("locator outside scoped owner")
    for pos in target[len(base):].split("/"):
        if pos:
            root=list(root)[int(pos)-1]
    return root


def build_report(root,p,witnesses):
    grammar=derive(witnesses)
    for w,expected in zip(witnesses,EXPECTED_OCCURRENCES,strict=True):
        count,digest,first=classify(wrapper(w),w["locator"],grammar)
        if (count,digest)!=expected or first is not None:
            raise ValueError("baseline witness structurally unsupported")
    inventory=inspect(root,p)
    if any(inventory[k]!=v for k,v in TITLE25_COUNTS.items()):
        raise ValueError("official source owner inventory changed")
    out=[]
    for row in p["rows"]:
        if row["state"]!="eligible-private":
            continue
        owner=node_at(root,"1",row["locator"])
        if owner.get("id")!=row["xmlId"] or owner.get("identifier")!=row["identifier"]:
            raise ValueError("different source owner")
        n,d,f=classify(owner,row["locator"],grammar)
        out.append(dict(locator=row["locator"],xmlId=row["xmlId"],route=row["route"],sourceTextSlotsIncludingWhitespace=n,
                        sourceOccurrenceSha256=d,disposition="held-unmodeled" if f else "modeled-source-only",
                        firstUnsupported=f))
    if len(out)!=2364 or len({r["route"] for r in out})!=2364:
        raise ValueError("coverage report failed scope closure")
    return dict(schema="civic-source-shape-coverage/v1",edition=p["edition"],title=25,scope=SCOPE,
                member=p["member"],memberSha256=p["sha256"],witnessReceipt=REFERENCE,
                baselineHolds=inventory["held"],
                limits=["Grammar checks only substantive text placements.",
                        "The ordered fingerprint includes all decoded source text/tail slots, including spaces.",
                        "Attribute-name combinations are witnessed exactly; values and rendered cells are not qualified here."],
                counts=dict(Counter(r["disposition"] for r in out)),owners=out)


if __name__=="__main__":
    p=load_projection(Path(sys.argv[2]),SCOPE)
    if any(p[k]!=v for k,v in TITLE25.items()):
        raise ValueError("expected exact Title 25 source identity")
    source=archive_member(Path(sys.argv[1]),p)
    witnesses=captured_slices(source,p,PINS)
    result=build_report(ET.fromstring(source),p,witnesses)
    output=json_bytes(result)+b"\n"
    print("Source-only coverage counts:",json.dumps(result["counts"],sort_keys=True),flush=True)
    print("Source report raw bytes:",len(output),flush=True)
    if len(output)>2097152:
        raise ValueError("raw source coverage report exceeds bound")
    compressed=gzip.compress(output,compresslevel=9,mtime=0)
    if len(compressed)>524288 or gzip.decompress(compressed)!=output:
        raise ValueError("compressed source coverage report exceeds bound or differs on restore")
    with Path(sys.argv[3]).open("xb") as f:
        f.write(compressed)
    print("Source coverage report SHA-256:",D(output))
    print("Compressed source report SHA-256:",D(compressed))
