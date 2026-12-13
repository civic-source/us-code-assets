import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { pointerTarget } from '../../pilot-title2/pointer-target.mjs';

const [endpoint,origin,index,cases,hashes]=JSON.parse(readFileSync(0,'utf8'));
const socket=new WebSocket(endpoint);
let closeChrome;
try {
  await new Promise((resolve,reject)=>{
    socket.addEventListener('open',resolve,{once:true});
    socket.addEventListener('error',()=>reject(Error('Chrome connection failed')),{once:true});
  });
  let seq=0;
  const pending=new Map(), docs=new Map(), done=new Set();
  socket.addEventListener('message',({data})=>{
    const m=JSON.parse(data), handlers=pending.get(m.id);
    if(handlers) {
      pending.delete(m.id);
      m.error?handlers.reject(Error(m.error.message)):handlers.resolve(m.result);
    }
    if(m.method==='Network.responseReceived'&&m.params.type==='Document')
      docs.set(m.params.response.url,[m.params.requestId,m.params.response.status]);
    if(m.method==='Network.loadingFinished') done.add(m.params.requestId);
  });
  const call=(method,params={})=>new Promise((resolve,reject)=>{
    pending.set(++seq,{resolve,reject});
    socket.send(JSON.stringify({id:seq,method,params}));
  });
  closeChrome=()=>call('Browser.close');

  async function wait(fn,label) {
    for(let i=0;i<140;i++){
      const value=await fn();
      if(value) return value;
      await new Promise(resolve=>setTimeout(resolve,50));
    }
    throw Error('Timed out: '+label);
  }
  async function requireDoc(path) {
    const url=origin+path;
    await wait(()=>docs.has(url)&&done.has(docs.get(url)[0]),path);
    const [id,status]=docs.get(url);
    assert.equal(status,200);
    assert.equal((await call('Page.getFrameTree')).frameTree.frame.url,url);
    const data=await call('Network.getResponseBody',{requestId:id});
    const actual=createHash('sha256').update(Buffer.from(data.body,data.base64Encoded?'base64':'utf8')).digest('hex');
    assert.equal(actual,hashes[path]);
  }
  async function visit(path) {
    const url=origin+path;
    docs.delete(url);
    const navigation=await call('Page.navigate',{url});
    assert(!navigation.errorText);
    await requireDoc(path);
  }
  async function query(selector) {
    const {root}=await call('DOM.getDocument');
    return (await call('DOM.querySelector',{nodeId:root.nodeId,selector})).nodeId;
  }
  async function all(selector) {
    const {root}=await call('DOM.getDocument');
    return (await call('DOM.querySelectorAll',{nodeId:root.nodeId,selector})).nodeIds;
  }
  async function follow(path) {
    docs.delete(origin+path);
    const nodeId=await wait(()=>query('a[href="'+path+'"]'),path+' link');
    const {node}=await call('DOM.describeNode',{nodeId,depth:-1});
    const {x,y}=await pointerTarget(call,{...node,nodeId});
    for(const type of ['mousePressed','mouseReleased'])
      await call('Input.dispatchMouseEvent',{type,x,y,button:'left',clickCount:1});
    await requireDoc(path);
  }
  async function htmlOf(selector) {
    const nodeId=await wait(()=>query(selector),selector);
    return (await call('DOM.getOuterHTML',{nodeId})).outerHTML;
  }
  async function keyboardScrollTable() {
    const region=await wait(()=>query('.table-scroll[tabindex="0"]'),'focusable table scroller');
    await call('DOM.focus',{nodeId:region});
    const nodeId=await query('table thead th');
    const left=async()=>(await call('DOM.getBoxModel',{nodeId})).model.content[0];
    const before=await left();
    for(const type of ['rawKeyDown','keyUp']) {
      await call('Input.dispatchKeyEvent',{type,key:'ArrowRight',code:'ArrowRight',
        windowsVirtualKeyCode:39,nativeVirtualKeyCode:39});
    }
    await wait(async()=>await left()<before-2,'keyboard table scroll');
  }

  await call('Page.enable');
  await call('Network.enable');
  await call('Network.setCacheDisabled',{cacheDisabled:true});
  await call('Emulation.setScriptExecutionDisabled',{value:true});
  for(const [width,height] of [[1280,800],[360,740]]) {
    await call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
    for(const [label,path,chapter] of cases) {
      await visit(index);
      await follow(path);
      assert.equal((await all('main h1')).length,1);
      assert((await htmlOf('h1')).includes(label));
      assert((await htmlOf('meta[name="candidate-edition"]')).includes('pl-119-154'));
      if(label==='13d–1') {
        assert.equal((await all('article > ol > li')).length,2);
        assert.equal((await all('article > ol + p[data-src="continuation"]')).length,1);
        assert.equal((await all('#subsec-2 a[data-source-target="/us/usc/t42/s601"]')).length,1);
      }
      if(label==='5502') {
        assert.equal((await all('#subsec-a table thead th[scope="col"]')).length,4);
        assert.equal((await all('#subsec-a table tbody tr')).length,21);
        assert.equal((await all('#subsec-a table tbody td')).length,84);
        assert.equal((await all('p table')).length,0);
        if(width===360) await keyboardScrollTable();
      }
      const metrics=await call('Page.getLayoutMetrics');
      assert(metrics.cssContentSize.width<=metrics.cssVisualViewport.clientWidth+1,'reader page horizontally overflows');
      await follow(chapter);
      await follow(path);
      console.log('No-JS',width+'px',label,hashes[path],'chapter round trip and visible structure passed');
    }
  }
} finally {
  if(closeChrome && socket.readyState===WebSocket.OPEN) {
    await Promise.race([
      closeChrome().catch(()=>{}),
      new Promise(resolve=>socket.addEventListener('close',resolve,{once:true})),
      new Promise(resolve=>setTimeout(resolve,750)),
    ]);
  }
  socket.close();
}
