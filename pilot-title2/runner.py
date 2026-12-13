import gzip,hashlib,json,os,shutil,stat,subprocess,sys,zipfile
from collections import defaultdict
from pathlib import Path
from html import escape
from memory_capacity import available_memory
from transition import effective
H=lambda b:hashlib.sha256(b).hexdigest()
BASE=Path(__file__).resolve().parent
def need(condition,message):
 if not condition:raise ValueError(message)
def checkfile(p,d):
 need(p.is_file() and not p.is_symlink() and H(p.read_bytes())==d,'digest: '+str(p))
def gate(tmp,ssd):
 for p,amount in [(tmp,2290000000),(ssd,8*1024**3)]:
  v=os.statvfs(p);need(v.f_bavail*v.f_frsize>=amount and v.f_favail>=200000,'capacity: '+str(p))
 avail,version,depth=available_memory()
 print(f'memory preflight: {version}, {depth} accounting levels, {avail} available bytes',flush=True)
 need(avail>=6*1024**3,'memory capacity')
def closure(paths,expected):
 need(len(paths)==len(set(paths))==len(expected) and set(paths)==set(expected),'route mismatch')
def main(receipt=None):
 archive,body,template,deps,indexer,tmp,stage=map(lambda x:Path(x).resolve(),sys.argv[1:])
 pins=json.loads((BASE/'pins.json').read_text())
 checkfile(archive,pins['zip']);checkfile(indexer,pins['pagefind']);checkfile(BASE/'scope.gz',pins['scope'])
 with zipfile.ZipFile(archive) as z:
  need(z.namelist().count('usc02.xml')==1 and H(z.read('usc02.xml'))==pins['member'],'member')
 rows=effective(json.loads(gzip.decompress((BASE/'scope.gz').read_bytes())),receipt,pins['scope'])
 eligible=[r for r in rows if r['state']=='eligible-private']
 routes=[r['route'] for r in eligible];closure(routes,set(routes));need(len(routes)==1544 and len(rows)==1638,'owner coverage')
 chapters=defaultdict(list)
 for r in eligible:chapters[r['route'].rsplit('/',2)[0]].append(r)
 need(len(chapters)==47,'chapter scope')
 for p,d in pins['template'].items():checkfile(template/p,d)
 for p,d in pins['installed'].items():checkfile(deps/p,d)
 for r in eligible:checkfile(body/r['claim'],r['digest'])
 need(not stage.exists(),'fresh stage required');gate(tmp,stage.parent)
 stage.mkdir();output=stage/'reader';output.mkdir()
 for start in range(0,len(eligible),48):
  gate(tmp,stage.parent)
  import tempfile
  with tempfile.TemporaryDirectory(dir=tmp) as scratch:
   app=Path(scratch)
   for rel in pins['template']:
    if rel.startswith('src/pages/browse/'):continue
    dst=app/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(template/rel,dst)
   (app/'node_modules').symlink_to(deps,target_is_directory=True)
   batch=eligible[start:start+48];records={};admitted={}
   for r in batch:
    key=r['claim'].lower();dst=app/'content-data'/key;dst.parent.mkdir(parents=True,exist_ok=True)
    data=(body/r['claim']).read_bytes();need(H(data)==r['digest'],'body changed');dst.write_bytes(data);records[key]=r['digest']
    admitted[key[9:-3]]=r['identifier'].split('/s')[-1]
   c=json.dumps(dict(edition='pl-119-154',status='private-candidate',member=pins['member'],records=records),sort_keys=True,separators=(',',':')).encode()
   (app/'candidate.json').write_bytes(c)
   def edit(rel,old,new):
    f=app/rel;s=f.read_text();need(s.count(old)==1,'template seam');f.write_text(s.replace(old,new))
   edit('src/lib/private-candidate.ts',pins['oldPin'],H(c))
   old='coordinates.value.section.toLowerCase() !== entry.data.usc_section.toLowerCase()'
   edit('src/lib/section-navigation.ts',old,'('+old+' && ('+json.dumps(admitted)+' as Record<string,string>)[entry.id] !== entry.data.usc_section)')
   edit('src/layouts/BaseLayout.astro','</header>','<a href="/us-code-tracker/search/">Search this candidate</a></header>')
   subprocess.run(['node','node_modules/astro/bin/astro.mjs','build'],cwd=app,env=dict(os.environ,TMPDIR=scratch,PRIVATE_TITLE1='1',PRIVATE_BATCH_ROOT=scratch,ASTRO_TELEMETRY_DISABLED='1'),check=True,timeout=180)
   actual={str(p.relative_to(app/'dist')) for p in (app/'dist').rglob('*.html')};closure(actual,[r['route'] for r in batch])
   for route in actual:
    dst=output/route;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(app/'dist'/route,dst)
 gate(tmp,stage.parent);subprocess.run([indexer,'--site',output,'--output-path',stage/'pagefind'],check=True,timeout=180)
 bound={}
 for ch,rs in chapters.items():
  entries=[];ids=set()
  for r in sorted(rs,key=lambda r:list(map(int,r['locator'].split('/')))):
   data=(body/r['claim']).read_bytes();need(H(data)==r['digest'],'body mismatch')
   front=data.decode().split('\n---\n',1)[0].splitlines();label=json.loads(next(x[13:] for x in front if x.startswith('usc_section: ')))
   need(label not in ids,'duplicate anchor');ids.add(label)
   title=json.loads(next(x[7:] for x in front if x.startswith('title: ')));url='/us-code-tracker/'+r['route'][:-10]
   entries.append(f'<li id="section-{escape(label)}"><a href="{escape(url)}">{escape(title)}</a></li>')
   bound[url]=[r['xmlId'],r['locator'],H((output/r['route']).read_bytes())]
  dst=output/ch.replace('statute/','browse/',1)/'index.html';dst.parent.mkdir(parents=True,exist_ok=True)
  dst.write_text('<!doctype html><html lang="en"><meta charset="utf-8"><title>Title 2 chapter index</title><main><h1>'+escape(ch.split('/')[-1])+'</h1><p>Private PL 119-154</p><nav aria-label="Sections"><ol>'+''.join(entries)+'</ol></nav></main></html>')
 (stage/'routes.json').write_text(json.dumps(dict(edition='pl-119-154',owners=bound),sort_keys=True))
 if receipt is not None:
  (stage/'transition.json').write_text(json.dumps(receipt,sort_keys=True,separators=(',',':')))
 inventory={}
 for f in sorted(stage.rglob('*')):
  need(not f.is_symlink(),'link'); 
  if f.is_file():inventory[str(f.relative_to(stage))]=[f.stat().st_size,H(f.read_bytes())]
 (stage/'manifest.json').write_text(json.dumps(inventory,sort_keys=True,separators=(',',':')))
if __name__=='__main__':main()
