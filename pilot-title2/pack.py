import gzip,hashlib,io,json,tarfile,sys
from pathlib import Path
def pack(stage,target):
 raw=(stage/'manifest.json').read_bytes();inv=json.loads(raw);inv['manifest.json']=[len(raw),hashlib.sha256(raw).hexdigest()]
 if {str(f.relative_to(stage)) for f in stage.rglob('*') if f.is_file()}!=set(inv):raise ValueError('unexpected member')
 out=io.BytesIO()
 with gzip.GzipFile(fileobj=out,mode='wb',mtime=0,filename='') as gz,tarfile.open(fileobj=gz,mode='w|') as tar:
  for k,(n,d) in sorted(inv.items()):
   p=stage/k
   if p.is_symlink() or not p.resolve().is_relative_to(stage.resolve()):raise ValueError('unsafe file')
   b=p.read_bytes()
   if len(b)!=n or hashlib.sha256(b).hexdigest()!=d:raise ValueError('changed file')
   t=tarfile.TarInfo(k);t.size=n;t.mode=0o644;tar.addfile(t,io.BytesIO(b))
   if out.tell()>16777216:raise ValueError('asset size')
 buf=out.getvalue()
 if len(buf)>16777216:raise ValueError('asset size')
 with tarfile.open(fileobj=io.BytesIO(buf)) as tar:
  if tar.getnames()!=sorted(inv):raise ValueError('archive membership')
  for t in tar:
   if not t.isfile() or hashlib.sha256(tar.extractfile(t).read()).hexdigest()!=inv[t.name][1]:raise ValueError('restore mismatch')
 with target.open('xb') as f:f.write(buf)
 return hashlib.sha256(buf).hexdigest()
if __name__=='__main__':print(pack(*map(Path,sys.argv[1:])))

