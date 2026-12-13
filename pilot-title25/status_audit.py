"""Record publisher status and owner lineage, never infer legal effect."""
from collections import Counter
from hashlib import sha256
import gzip
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

from audit import NS, TITLE25, TITLE25_COUNTS, inspect, load_projection
from excerpt import SCOPE, archive_member

SCHEMA_SHA="2c07305501bbe77153aad62b15757a79fad4665fc82dd3fe5cf33bc2bdf16dc1"
KNOWN={"proposed","withdrawn","cancelled","pending","operational","suspended","renumbered",
       "repealed","expired","terminated","hadItsEffect","omitted","notAdopted","transferred",
       "redesignated","reserved","vacant","crossReference","unknown"}
BODY_TAGS={NS+x for x in ("content","chapeau","continuation","subsection","paragraph","p")}
PERIOD=("startPeriod","endPeriod")


def digest(b):
    return sha256(b).hexdigest()


def own_text(element):
    return "".join(element.itertext()) if element is not None else ""


def status(label):
    if label is None:
        return "absent"
    return label if label in KNOWN else "unrecognized"


def record(node, row, ancestors):
    raw=node.get("status")
    own_period={k:node.get(k) for k in PERIOD if k in node.attrib}
    inherited=[]
    for parent,location in reversed(ancestors):
        fields={k:parent.get(k) for k in ("status",*PERIOD) if k in parent.attrib}
        if fields:
            inherited.append([location,parent.tag,fields])
    heading=own_text(node.find(NS+"heading"))
    return dict(locator=row["locator"],identifier=row["identifier"],xmlId=row["xmlId"],
        priorScopeState=row["state"],route=row.get("route"),publisherStatusRaw=raw,
        sourceStatusClass=status(raw),ownPeriodFields=own_period,ancestorFacts=inherited,
        explicitProvisionChildren=[c.tag.rsplit("}",1)[-1] for c in node if c.tag in BODY_TAGS],
        hasSourceCredit=node.find(NS+"sourceCredit") is not None,
        noteCount=sum(1 for _ in node.iter(NS+"note")),
        headingSha256=digest(heading.encode("utf-8")))


def census(root, projection):
    rows={r["locator"]:r for r in projection["rows"]}
    out=[]
    def visit(n, path, ancestors):
        if n.tag==NS+"section":
            row=rows[path]
            if n.get("id")!=row["xmlId"] or n.get("identifier")!=row["identifier"]:
                raise ValueError("publisher status owner identity mismatch")
            out.append(record(n,row,ancestors))
        for i,c in enumerate(n,1):
            visit(c,path+"/"+str(i),ancestors+((n,path),))
    visit(root,"1",())
    if len(out)!=len(rows) or {x["locator"] for x in out}!=set(rows):
        raise ValueError("publisher status source closure mismatch")
    hist=Counter()
    shapes=Counter()
    has_period=Counter()
    examples={}
    inherited=0
    for item in out:
        lane=item["priorScopeState"]
        label=item["sourceStatusClass"]
        has_body="direct-provision-children" if item["explicitProvisionChildren"] else "no-direct-provision-children"
        hist[(lane,label)]+=1
        shapes[(lane,label,has_body)]+=1
        if item["ownPeriodFields"]:
            has_period[lane]+=1
        if item["ancestorFacts"]:
            inherited+=1
        if lane=="eligible-private":
            examples.setdefault((label,has_body),dict(identifier=item["identifier"],locator=item["locator"],route=item["route"]))
    def ordered(c):
        return [[*k,v] for k,v in sorted(c.items())]
    return dict(schema="civic-publisher-status-inventory/v1",scope=SCOPE,member=projection["member"],
        memberSha256=projection["sha256"],edition=projection["edition"],statusEnumSchemaSha256=SCHEMA_SHA,
        limits=["Publisher labels are preserved as source facts.",
                "Absent is not mapped to active, nor is an ancestor label applied as an inference.",
                "Direct provision child counts are structural, not effective-law findings."],
        summary=dict(countsByScopeAndStatus=ordered(hist),shapes=ordered(shapes),
                     explicitPeriodOwnerCounts=dict(has_period),ancestorFactOwners=inherited,
                     exampleRoutes=[[k[0],k[1],v] for k,v in sorted(examples.items())]),
        owners=out)


if __name__=="__main__":
    p=load_projection(Path(sys.argv[2]),SCOPE)
    if any(p[k]!=v for k,v in TITLE25.items()):
        raise ValueError("incorrect Title 25 census binding")
    root=ET.fromstring(archive_member(Path(sys.argv[1]),p))
    source=inspect(root,p)
    if any(source[k]!=v for k,v in TITLE25_COUNTS.items()):
        raise ValueError("Title 25 source bounds changed")
    result=census(root,p)
    n=sum(r["publisherStatusRaw"] is not None for r in result["owners"] if r["priorScopeState"]=="eligible-private")
    print("Explicit publisher status among eligible routes:",n)
    print("Title 25 source status summary:",json.dumps(result["summary"],ensure_ascii=False,sort_keys=True))
    raw=(json.dumps(result,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n").encode()
    if len(raw)>2097152:
        raise ValueError("publisher status report exceeds raw byte cap")
    zipped=gzip.compress(raw,compresslevel=9,mtime=0)
    if len(zipped)>524288 or gzip.decompress(zipped)!=raw:
        raise ValueError("publisher status report exceeds gzip cap or differs on restore")
    with Path(sys.argv[3]).open("xb") as report:
        report.write(zipped)
    print("Publisher status report SHA-256:",digest(raw))
    print("Publisher status gzip SHA-256:",digest(zipped))
