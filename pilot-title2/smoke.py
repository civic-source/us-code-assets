import gzip,hashlib,json,subprocess,sys
from html.parser import HTMLParser
from pathlib import Path
from threading import Thread
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
import mimetypes
from transition import EXPECTED,verified_stage_receipt
stage=Path(sys.argv[1]);mode=sys.argv[3];receipt_digest=verified_stage_receipt(stage,mode);scope=json.loads(gzip.decompress(Path(sys.argv[2]).read_bytes()))
rows=json.loads((stage/'routes.json').read_bytes())
assert rows['edition']=='pl-119-154'
owners=rows['owners'];prefix='/us-code-tracker/'
assert len(owners)==1544 and set(owners)=={prefix+r['route'][:-10] for r in scope if r['state']=='eligible-private'}
class Links(HTMLParser):
 def __init__(self):super().__init__();self.links=[]
 def handle_starttag(self,tag,attrs):
  if tag=='a':self.links.append(dict(attrs).get('href'))
chapters={}
for r in sorted((x for x in scope if x['state']=='eligible-private'),key=lambda r:tuple(map(int,r['locator'].split('/')))):
 ch=r['route'].rsplit('/',2)[0].replace('statute/','browse/',1)+'/';chapters.setdefault(ch,[]).append(prefix+r['route'][:-10])
assert len(chapters)==47
for ch,links in chapters.items():
 a=Links();a.feed((stage/'reader'/ch/'index.html').read_text());assert a.links==links
for url,(_,_,digest) in owners.items():assert hashlib.sha256((stage/'reader'/url[len(prefix):]/'index.html').read_bytes()).hexdigest()==digest
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  key=urlsplit(self.path).path
  if not key.startswith(prefix) or '..' in key:return self.send_error(404)
  key=key[len(prefix):];p=(stage if key.startswith('pagefind/') else stage/'reader')/key
  if p.is_dir():p=p/'index.html'
  if not p.is_file() or not p.resolve().is_relative_to(stage.resolve()):return self.send_error(404)
  b=p.read_bytes();self.send_response(200);self.send_header('Content-Type',mimetypes.guess_type(p)[0] or 'application/octet-stream');self.end_headers();self.wfile.write(b)
srv=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=srv.serve_forever,daemon=True).start()
origin=f'http://127.0.0.1:{srv.server_port}';ch=next(iter(chapters));url=chapters[ch][0]
# Probe both ends of the admitted inventory and follow a chapter round trip.
first=chapters[ch][0];last=chapters[next(reversed(chapters))][-1]
by_route={prefix+r['route'][:-10]:r for r in scope if r['state']=='eligible-private'}
def article_case(path,click=False):
 r=by_route[path]
 title_parser=TitleText()
 title_parser.feed((stage/'reader'/r['route']).read_text())
 label=r['identifier'].rsplit('/s',1)[1]
 start='Section '+label+' - '
 assert title_parser.title.startswith(start),(path,'document title',title_parser.title)
 return dict(path=path,digest=owners[path][2],heading='§ '+label+'. '+title_parser.title[len(start):],
             back=path.rsplit('/',2)[0].replace('/statute/','/browse/',1)+'/',click=click)
class TitleText(HTMLParser):
 def __init__(self):super().__init__();self.active=False;self.title=''
 def handle_starttag(self,tag,attrs):
  if tag=='title':self.active=True
 def handle_endtag(self,tag):
  if tag=='title':self.active=False
 def handle_data(self,data):
  if self.active:self.title+=data
inventory=json.loads((stage/'manifest.json').read_bytes())
chapter_case=dict(path=prefix+ch,chapter=True,section=first,heading=ch.rstrip('/').rsplit('/',1)[1],
                  digest=inventory['reader/'+ch+'index.html'][1])
cases=[chapter_case,article_case(first,True),dict(chapter_case,click=True),article_case(last)]
extra=None
if mode=='private-1511':
 assert receipt_digest and inventory['transition.json'][1]==receipt_digest
 extra=prefix+EXPECTED['route'][:-10]
 assert owners[extra][:2]==[EXPECTED['xmlId'],EXPECTED['locator']]
 for target,link_owner in [('/us/usc/t2/s1532','subsec-b-1'),('/us/usc/t2/s658','subsec-c')]:
  candidates=[p for p,r in by_route.items() if r['identifier']==target]
  assert len(candidates)==1
  cases.extend([dict(article_case(extra),anchors=['subsec-a','subsec-b','subsec-b-1','subsec-b-2','subsec-c']),
                dict(article_case(candidates[0],True),linkOwner=link_owner)])
# Browser navigation uses only owners independently bound to this edition and generation.
class Probe(Handler):
 def do_GET(self):
  if self.path not in (prefix+'probe',prefix+'probe-1511'):return super().do_GET()
  if self.path.endswith('1511') and not extra:return self.send_error(404)
  target=extra if self.path.endswith('1511') else None
  js="""import * as pf from './pagefind/pagefind.js';
const owners=OWNERS,edition='pl-119-154',prefix='/us-code-tracker/';
function bind(raw,e){
 if(e!==edition||typeof raw!=='string'||!Object.hasOwn(owners,raw)||!raw.startsWith(prefix+'statute/title-2/'))throw Error('unbound');
 const u=new URL(raw,location.origin);if(u.origin!==location.origin||u.pathname!==raw||u.search||u.hash)throw Error('unsafe');
 return owners[raw];
}
try{
 const required=TARGET, pathOf=hit=>hit.url.startsWith('/statute/')?prefix+hit.url.slice(1):hit.url;
 const hits=await pf.search(required?'Cost of regulations':'Congress');
 let hit;
 if(required){for(const r of hits.results){const candidate=await r.data();if(pathOf(candidate)===required){hit=candidate;break}}}
 else{hit=await hits.results[0].data()}
 if(!hit)throw Error('expected search owner absent');
 const manifestPath=pathOf(hit);
 const [id,locator,digest]=bind(manifestPath,edition);
 for(const [p,e] of [[manifestPath,'pl-119-142'],['/wrong/'+manifestPath,edition],[prefix+'statute/title-18/chapter-7/section-111/',edition],['https://example.invalid'+manifestPath,edition]]){
  let rejected=false;try{bind(p,e)}catch{rejected=true}if(!rejected)throw Error('bad negative');
 }
 const a=document.createElement('a');a.href=manifestPath;a.textContent=hit.meta.title||'Open result';a.id='result';
 a.dataset.binding=JSON.stringify([id,locator,digest,manifestPath]);document.body.append(a);
}catch(e){document.body.dataset.error=String(e)}"""
  b=('<!doctype html><script type="module">'+js.replace('OWNERS',json.dumps(owners).replace('<','\\u003c')).replace('TARGET',json.dumps(target))+'</script><body></body>').encode()
  self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(b)
srv.RequestHandlerClass=Probe
# CDP captures the clicked document response itself; the filesystem oracle is independent.
from chrome_ready import chrome_page
cdp=r"""import assert from 'node:assert/strict';import {createHash} from 'node:crypto';
const [origin,prefix,readerModule,readerCases,extraCase]=process.argv.slice(2);
const ws=new WebSocket(pageEndpoint);
await new Promise((resolve,reject)=>{
 ws.addEventListener('open',resolve,{once:true});
 ws.addEventListener('error',()=>reject(Error('CDP connection failed')),{once:true});
});
let seq=0;const pending=new Map(),docs=new Map(),finished=new Set();
ws.onmessage=({data})=>{const m=JSON.parse(data);if(m.id){const [ok,no]=pending.get(m.id);pending.delete(m.id);m.error?no(Error(m.error.message)):ok(m.result)}
else if(m.method==='Network.responseReceived'&&m.params.type==='Document')docs.set(m.params.response.url,[m.params.requestId,m.params.response.status]);
else if(m.method==='Network.loadingFinished')finished.add(m.params.requestId)};
const call=(method,params={})=>new Promise((ok,no)=>{pending.set(++seq,[ok,no]);ws.send(JSON.stringify({id:seq,method,params}))});
const evalJS=async expression=>(await call('Runtime.evaluate',{expression,returnByValue:true})).result.value;
async function wait(fn){for(let i=0;i<250;i++){const x=await fn();if(x)return x;await new Promise(r=>setTimeout(r,80))}throw Error('browser gate timeout')}
await call('Network.enable');await call('Page.enable');
const {verifyReader}=await import(readerModule);
await verifyReader({call,docs,finished,wait,origin,cases:JSON.parse(readerCases)});
const outputs=[];
for(const [probe,expected] of [['probe',null],['probe-1511',JSON.parse(extraCase)]]) {
 if(probe==='probe-1511'&&!expected)continue;
 await call('Page.navigate',{url:origin+prefix+probe});
 await wait(async()=>await evalJS('location.href')===origin+prefix+probe);
 const binding=JSON.parse(await wait(()=>evalJS('document.querySelector("#result")?.dataset.binding')));
 if(expected)assert.equal(binding[3],expected);
 const dest=origin+binding[3];docs.delete(dest);
 await evalJS('document.getElementById("result").click()');
 await wait(()=>docs.has(dest)&&finished.has(docs.get(dest)[0]));
 const [id,status]=docs.get(dest);assert.equal(status,200);
 const response=await call('Network.getResponseBody',{requestId:id});
 const bytes=Buffer.from(response.body,response.base64Encoded?'base64':'utf8');
 assert.equal(createHash('sha256').update(bytes).digest('hex'),binding[2]);
 assert.equal(await evalJS('location.href'),dest);
 assert(await evalJS('!!document.querySelector("article") && !!document.querySelector("h1")'));
 outputs.push(binding);
}
console.log(JSON.stringify(outputs));ws.close()"""
with chrome_page() as endpoint:
 source='const pageEndpoint='+json.dumps(endpoint)+';\n'+cdp
 args=['node','--input-type=module','-',origin,prefix,Path(__file__).with_name('reader-smoke.mjs').resolve().as_uri(),json.dumps(cases),json.dumps(extra)]
 try:
  result=subprocess.run(args,input=source,text=True,capture_output=True,timeout=100)
 except subprocess.TimeoutExpired:
  raise SystemExit('Title 2 CDP reader and search checks timed out') from None
 if result.returncode:
  details=result.stderr.replace(endpoint,'[loopback debugger endpoint]')[-4000:]
  if details:print(details,file=sys.stderr)
  raise SystemExit(f'Title 2 CDP reader and search checks failed (exit {result.returncode})')
 bindings=json.loads(result.stdout);assert len(bindings)==(2 if mode=='private-1511' else 1)
 for oid,loc,digest,route in bindings:assert owners[route]==[oid,loc,digest]
 if extra:assert bindings[-1][-1]==extra
 for line in result.stderr.splitlines():
  if line.startswith('reader verified '):
   print(line.replace(endpoint,'[loopback debugger endpoint]'))
 print('same-run Pagefind bindings verified',json.dumps(bindings,separators=(',',':')))
