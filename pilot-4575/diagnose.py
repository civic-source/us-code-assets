"""Emit only bounded machine metadata, not arbitrary process output."""
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

PINS = (
    ("missing-module", rb"ERR_MODULE_NOT_FOUND|Cannot find (?:module|package)|Failed to resolve import"),
    ("permission", rb"\b(?:EACCES|EPERM|Permission denied|Operation not permitted)\b"),
    ("network", rb"\b(?:ENETUNREACH|ENOTFOUND|ECONNREFUSED|EAI_AGAIN)\b"),
    ("out-of-space", rb"\b(?:ENOSPC|no space left on device)\b"),
    ("native-tool", rb"(?i)esbuild.{0,100}(?:binary|platform|version)|pagefind.{0,100}(?:binary|platform)"),
    ("heap-limit", rb"(?i)heap out of memory|allocation failed"),
    ("unknown-artifact", rb"(?i)file not found|\bENOENT\b"),
    ("site-build", rb"(?i)could not build|failed to load config|failed to parse|error during build"),
)

if __name__ == "__main__":
    _, stdout, stderr = sys.argv
    output=[]
    for f in (stdout,stderr):
        p=Path(f)
        with p.open("rb") as stream:
            byte_count=p.stat().st_size
            stream.seek(max(0,byte_count-65536))
            tail=stream.read(65536)
        output.append({"bytes":byte_count,"tailSha256":sha256(tail).hexdigest(),
                       "failureClasses":[k for k,pattern in PINS if re.search(pattern,tail)]})
    print(json.dumps({"diagnostics":"bounded-tail-no-raw-output","stdout":output[0],"stderr":output[1]},sort_keys=True))
