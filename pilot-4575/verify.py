#!/usr/bin/env python3
"""Check the same one-owner rehearsal before and after packaging, never as approval."""
from dataclasses import dataclass, field
from hashlib import sha256
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import sys
import tarfile
import xml.etree.ElementTree as ET

U="{http://xml.house.gov/schemas/uslm/1.0}"
IDENT="/us/usc/t2/s4575"
PID="iddd19b935-3a6e-11f1-a0f3-db3efcbbb4ee"
SLUG="title-2/chapter-45/section-4575"
ROUTE=f"statute/{SLUG}/index.html"
EDITION="PL 119-154"
PIN="9597fbec3ad28092b7ed17ff237857589db1dd1e2bc2f38ace99403d44ce09eb"
VOID={"area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"}

def sha(data):
    return sha256(data).hexdigest()

def check(ok, reason):
    if not ok:
        raise ValueError(reason)

def words(s):
    return " ".join(s.split())

def xml_expected(source):
    raw=source.read_bytes()
    check(sha(raw)==PIN,"wrong official XML member")
    root=ET.fromstring(raw)
    check(root.findtext(f"{U}meta/{U}docPublicationName")=="Online@119-154","wrong edition")
    section,=[n for n in root.iter(U+"section") if n.get("identifier")==IDENT]
    check(section.get("id")==PID and section.get("status") in {None,"active"},"wrong source owner")
    node=section
    for role,num in (("subsection","d"),("paragraph","1"),("subparagraph","A")):
        node,=[n for n in node.findall(U+role) if n.find(U+"num").get("value")==num]
    kinds=[n.tag.removeprefix(U) for n in node]
    check(kinds==["num"]+["chapeau"]*26+["continuation","subclause","subclause"]+["continuation"]*3,
          "source provision changed its order or scope")
    lead=node[1]
    refs=[n for n in lead.iter(U+"ref") if n.get("class")=="footnoteRef"]
    notes=[n for n in lead.iter(U+"note") if n.get("type")=="footnote"]
    check(len(refs)==len(notes)==1,"unexpected compensation footnote shape")
    ref,note=refs[0],notes[0]
    note_id=note.get("id")
    check(note_id=="fn002098" and ref.get("idref")==note_id and
          words("".join(ref.itertext()))==note.findtext(U+"num"),"unexpected compensation footnote identity")
    def prose(n):
        return (n.text or "")+"".join(("" if c is note else prose(c))+(c.tail or "") for c in n)
    text=[words(prose(n)) for n in node]
    return {"blocks":text[:28]+[tuple(text[28:30])]+text[30:],
            "noteId":note_id,"noteText":words("".join(note.itertext())),
            "noteMarker":note.findtext(U+"num")}

@dataclass
class Node:
    tag:str
    attrs:dict=field(default_factory=dict)
    items:list=field(default_factory=list)

    def children(self):
        return [n for n in self.items if isinstance(n,Node)]

    def walk(self, lineage=()):
        yield self,lineage
        for n in self.children():
            yield from n.walk((*lineage,self))

    def text(self):
        return "".join(n.text() if isinstance(n,Node) else n for n in self.items)

class DOM(HTMLParser):
    def __init__(self,payload):
        super().__init__(convert_charrefs=True)
        self.stack=[Node("root")]
        self.feed(payload.decode("utf-8"))
        self.close()
        check(len(self.stack)==1,"unclosed HTML tags")

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        check(len(a)==len(attrs),"duplicate HTML attributes")
        n=Node(tag,a)
        self.stack[-1].items.append(n)
        if tag not in VOID:
            self.stack.append(n)

    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self,tag):
        check(len(self.stack)>1 and self.stack[-1].tag==tag,f"unmatched HTML end tag {tag}")
        self.stack.pop()

    def handle_data(self,data):
        self.stack[-1].items.append(data)

def visible(node):
    return (not {"hidden","inert","aria-hidden","style"}.intersection(node.attrs)
            and node.tag not in {"script","style","template","details","noscript"})

def direct_text(node):
    return any(isinstance(item,str) and item.strip() for item in node.items)

def page(payload, expected):
    nodes=list(DOM(payload).stack[0].walk())
    declared=[(n,l) for n,l in nodes if n.tag=="meta" and "charset" in n.attrs]
    check(len(declared)==1 and declared[0][0].attrs["charset"].lower()=="utf-8"
          and declared[0][1][-1].tag=="head" and declared[0][1][-1].children()[0] is declared[0][0]
          and payload.lower().find(b'charset="utf-8"') in range(1000),"missing early UTF-8 declaration")
    note=expected["noteId"]
    note_link=f"civic-fn-{note}"
    callout=f"civic-fnref-{note}"
    scoped={"main-content","current-statute-body","subsec-d","subsec-d-1","subsec-d-1-A",
            "subsec-d-1-A-I","subsec-d-1-A-II",note_link,callout}
    actual=[n.attrs["id"] for n,_ in nodes if n.attrs.get("id") in scoped]
    check(len(actual)==len(scoped) and set(actual)==scoped, "duplicate or missing scoped fragment id")
    matches=[(n,l) for n,l in nodes if n.attrs.get("id")=="current-statute-body"]
    check(len(matches)==1,"wrong number of statute owners")
    owner,lineage=matches[0]
    for k,v in {"data-publisher-id":PID,"data-publisher-identifier":IDENT,"data-statute-route":SLUG,
                "data-statute-status":"active","data-statute-edition":EDITION}.items():
        check(owner.attrs.get(k)==v,f"wrong owner {k}")
    check([n.tag for n in lineage][-2:]==["main","article"] and lineage[-2].attrs.get("id")=="main-content"
          and "data-pagefind-body" in lineage[-1].attrs,"wrong reader lane")
    check([n.attrs.get("href") for n,l in nodes if n.tag=="link" and n.attrs.get("rel")=="canonical"
           and any(p.tag=="head" for p in l)]==[f"https://civic-source.github.io/us-code-tracker/statute/{SLUG}/"],
          "wrong canonical route")
    check([n.attrs.get("content") for n,l in nodes if n.tag=="meta" and n.attrs.get("name")=="accepted-release"
           and any(p.tag=="head" for p in l)]==["pl-119-154"],"wrong reader edition marker")
    check(sum(n.tag=="h1" for n,_ in nodes)==1,"wrong heading count")
    matches=[(n,l) for n,l in nodes if n.attrs.get("id")=="subsec-d-1-A"]
    check(len(matches)==1,"missing or duplicate compensation owner")
    n,l=matches[0]
    check(n.tag=="li" and any(p is owner for p in l) and [p.attrs["id"] for p in l if p.attrs.get("id","").startswith("subsec-")]
          ==["subsec-d","subsec-d-1"],"wrong compensation ancestry")
    check(all(visible(p) for p,_ in n.walk()) and all(map(visible,l)),
          "operative text not visibly rendered")
    children=n.children()
    check([p.tag for p in children]==["p"]*28+["ul"]+["p"]*3,"wrong compensation block layout")
    check(not direct_text(n),"unowned compensation text")
    numbering_list=children[28]
    check(not direct_text(numbering_list),"unowned compensation subclause text")
    numbered=numbering_list.children()
    check([p.tag for p in numbered]==["li","li"] and [p.attrs.get("id") for p in numbered]==
          ["subsec-d-1-A-I","subsec-d-1-A-II"],"wrong continuation subclauses")
    seen=[words(p.text()) for p in children[:28]]+[tuple(words(p.text()) for p in numbered)]+[
        words(p.text()) for p in children[29:]]
    check(seen==expected["blocks"],"wrong compensation words, order, or continuation")
    refs=[x for x,_ in children[1].walk() if x.attrs.get("id")==callout]
    notes=[(x,l) for x,l in owner.walk() if x.attrs.get("id")==note_link]
    check(len(refs)==len(notes)==1 and refs[0].tag=="a" and refs[0].attrs.get("role")=="doc-noteref"
          and words(refs[0].text())==expected["noteMarker"]
          and refs[0].attrs.get("href")=="#"+note_link,"misplaced compensation callout")
    note_node,note_parents=notes[0]
    backs=[x for x in note_node.children() if x.attrs.get("role")=="doc-backlink"]
    check(all(p is not n for p in note_parents) and all(map(visible,note_parents))
          and all(visible(p) for p,_ in note_node.walk()) and note_node.tag=="p"
          and note_node.attrs.get("role")=="doc-footnote"
          and words(note_node.text())==expected["noteText"] and len(backs)==1
          and backs[0].tag=="a" and note_node.children()[0] is backs[0]
          and words(backs[0].text())==expected["noteMarker"]
          and backs[0].attrs.get("href")=="#"+callout,"wrong compensation note and backlink")
    return n

def pack(payload, path):
    with tarfile.open(path, "w", format=tarfile.USTAR_FORMAT) as f:
        info=tarfile.TarInfo(ROUTE)
        info.size=len(payload)
        info.mode=0o644
        f.addfile(info,io.BytesIO(payload))

def verify_tar(path,expected):
    check(path.stat().st_size<=8*1024*1024,"rehearsal exceeds budget")
    with tarfile.open(path,"r:") as f:
        info,=f.getmembers()
        check(info.name==ROUTE and info.isfile() and info.size<=2*1024*1024,
              "unexpected rehearsal member")
        payload=f.extractfile(info).read()
    page(payload,expected)
    return payload

def main(source,site,out):
    expected=xml_expected(source)
    payload=(site/ROUTE).read_bytes()
    page(payload,expected)
    first=b"$1,518,333"; second=b"$1,573,297"
    check(payload.count(first)==payload.count(second)==1,"ambiguous mutation controls")
    drop=payload.replace(first,b"$1,518,334",1)
    swap=payload.replace(first,b"$0CONTROL").replace(second,first).replace(b"$0CONTROL",second)
    check(len(payload)==len(drop)==len(swap),"mutation is not same size")
    missing,count=re.subn(rb"<p>\$1,518,333[^<]+</p>",b"",payload,count=1)
    check(count==1,"first schedule paragraph not found")
    callout=b'<a href="#civic-fn-fn002098" id="civic-fnref-fn002098" role="doc-noteref">1</a>'
    note=b'<p id="civic-fn-fn002098" role="doc-footnote">'
    nested=b'<li id="subsec-d-1-A-I">'
    check(all(payload.count(x)==1 for x in (callout,note,nested,b'</body>')),"ambiguous review controls")
    pseudo=payload.replace(callout,callout.replace(b"<a ",b"<span ",1).replace(b"</a>",b"</span>",1),1)
    hidden=payload.replace(note,note.replace(b"<p ",b"<p hidden ",1),1)
    no_charset=re.sub(rb'<meta charset="utf-8"[^>]*>',b"",payload,count=1)
    check(no_charset!=payload,"ambiguous charset mutation")
    duplicate=payload.replace(b"</body>", b'<div id="civic-fnref-fn002098">Other</div></body>',1)
    unowned=payload.replace(nested,b"UNOWNED "+nested,1)
    for label,bad,reason in (
        ("same-size-substitution",drop,"wrong compensation words, order, or continuation"),
        ("same-size-reorder",swap,"wrong compensation words, order, or continuation"),
        ("missing-schedule-paragraph",missing,"wrong compensation block layout"),
        ("fake-link-element",pseudo,"misplaced compensation callout"),
        ("hidden-note",hidden,"wrong compensation note and backlink"),
        ("duplicate-callout-id",duplicate,"duplicate or missing scoped fragment id"),
        ("unowned-continuation-text",unowned,"unowned compensation subclause text"),
        ("no-charset",no_charset,"missing early UTF-8 declaration"),
    ):
        bad_path=out/f"{label}.tar"
        pack(bad,bad_path)
        try:
            verify_tar(bad_path,expected)
        except ValueError as e:
            check(str(e)==reason,"mutation failed for wrong reason")
        else:
            raise ValueError("bad compensation archive passed")
    archive=out/"one-owner.tar"
    pack(payload,archive)
    check(payload==verify_tar(archive,expected),"archive does not match HTML")
    assert len(expected["blocks"][2:27])==25
    print(json.dumps({"scope":"nonpublishing-one-owner","releaseEligible":False,"sourceSha256":PIN,
        "route":ROUTE,"publisherId":PID,"xmlExpectedScopeSha256":sha(json.dumps(expected,ensure_ascii=False).encode()),
        "htmlSha256":sha(payload),"archiveSha256":sha(archive.read_bytes()),"archiveBytes":archive.stat().st_size,
        "scheduleEntries":25,"checkedContinuationParagraphs":4,"checkedContinuationSubclauses":2,
        "rejects":["same-size-substitution","same-size-reorder","missing-schedule-paragraph",
                   "fake-link-element","hidden-note","duplicate-callout-id","unowned-continuation-text","no-charset"]},sort_keys=True))

if __name__=="__main__":
    main(*(Path(arg) for arg in sys.argv[1:]))
