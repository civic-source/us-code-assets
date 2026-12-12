from pathlib import Path
import hashlib,json,subprocess,sys,zipfile
from runner import gate,main as render
archive,template,deps,indexer,tmp,stage=map(lambda p:Path(p).resolve(),sys.argv[1:])
gate(tmp,stage.parent)
root=Path(__file__).resolve().parent
with archive.open('rb') as f:
 if hashlib.file_digest(f,'sha256').hexdigest()!='c86f7ded723834e42a5daad41b7f1d30d93435d83587e8dbdf309b33b00c2b4e':raise ValueError('archive')
with zipfile.ZipFile(archive) as z:
 if z.namelist().count('usc02.xml')!=1:raise ValueError('member')
 xml=z.read('usc02.xml')
out=subprocess.run(['node',root/'producer-stage.cjs',root/'owners.json','all',tmp],input=xml,stdout=subprocess.PIPE,check=True)
body=Path(json.loads(out.stdout.splitlines()[-1])['ready'])
if body.name!='ready' or body.parent.parent!=tmp:raise ValueError('foreign transaction')
sys.argv=[sys.argv[0],archive,body,template,deps,indexer,tmp,stage]
render()

