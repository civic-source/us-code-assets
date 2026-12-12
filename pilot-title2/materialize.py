import base64,gzip,hashlib,json,sys
from pathlib import Path
P=Path(__file__).resolve().parent;tracker,work=map(Path,sys.argv[1:])
pins=json.loads((P/'pins.json').read_bytes())
def checked(b,d):
 if hashlib.sha256(b).hexdigest()!=d:raise ValueError(d)
 return b
checked((tracker/'pnpm-lock.yaml').read_bytes(),pins['lockSHA'])
for key in ['owners.json','scope.gz']:
 b=base64.b64decode((P/(key+'.b64')).read_text(),validate=True)
 if key=='owners.json':b=gzip.decompress(b)
 (P/key).write_bytes(checked(b,pins['oracle' if key=='owners.json' else 'scope']))
for dest,entries in json.loads((P/'sources.json').read_bytes()).items():
 for name,entry in entries.items():
  source=(P/'overlay'/dest/name) if entry['overlay'] else tracker/entry['base']
  target=work/dest/name;target.parent.mkdir(parents=True,exist_ok=True)
  target.write_bytes(checked(source.read_bytes(),entry['sha']))

