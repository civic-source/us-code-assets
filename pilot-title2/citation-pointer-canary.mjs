import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { verifyReader } from './reader-smoke.mjs';
import { pointerTarget } from './pointer-target.mjs';

const [endpoint,origin,cases]=JSON.parse(readFileSync(0,'utf8'));
const socket=new WebSocket(endpoint);
let closeBrowser;
try {
  await new Promise((resolve,reject)=>{
    socket.addEventListener('open',resolve,{once:true});
    socket.addEventListener('error',()=>reject(Error('CDP connection failed')),{once:true});
  });
  let seq=0;
  const pending=new Map(), docs=new Map(), finished=new Set();
  socket.addEventListener('message',({data})=>{
    const m=JSON.parse(data);
    const handlers=pending.get(m.id);
    if(handlers) {
      pending.delete(m.id);
      m.error?handlers.reject(Error(m.error.message)):handlers.resolve(m.result);
    }
    if(m.method==='Network.responseReceived'&&m.params.type==='Document')
      docs.set(m.params.response.url,[m.params.requestId,m.params.response.status]);
    if(m.method==='Network.loadingFinished') finished.add(m.params.requestId);
  });
  const call=(method,params={})=>new Promise((resolve,reject)=>{
    pending.set(++seq,{resolve,reject});
    socket.send(JSON.stringify({id:seq,method,params}));
  });
  closeBrowser=()=>call('Browser.close');
  async function wait(fn) {
    for(let i=0;i<140;i++){
      const x=await fn();
      if(x) return x;
      await new Promise(r=>setTimeout(r,75));
    }
    throw Error('citation fixture browser gate timed out');
  }
  await call('Network.enable');
  await call('Page.enable');
  await verifyReader({call,docs,finished,wait,origin,cases});
  await call('Emulation.setScriptExecutionDisabled',{value:true});
  const url=origin+'/covered';
  const nav=await call('Page.navigate',{url});
  assert(!nav.errorText);
  await wait(()=>docs.has(url)&&finished.has(docs.get(url)[0]));
  const {root}=await call('DOM.getDocument',{depth:-1});
  const {nodeId}=await call('DOM.querySelector',{nodeId:root.nodeId,selector:'#covered'});
  const {node}=await call('DOM.describeNode',{nodeId,depth:-1});
  assert.equal(node.nodeName,'A');
  let pressed=false;
  await assert.rejects(pointerTarget((method,args)=>{
    if(method==='Input.dispatchMouseEvent'&&args.type!=='mouseMoved') pressed=true;
    return call(method,args);
  },node),/no visible pointer hit/);
  assert.equal(pressed,false);
  assert.equal((await call('Page.getFrameTree')).frameTree.frame.url,url);
  console.log('Actual Chrome occlusion negative refused before a pointer press.');
} finally {
  if (closeBrowser && socket.readyState===WebSocket.OPEN) {
    await Promise.race([
      closeBrowser().catch(()=>{}),
      new Promise(resolve=>socket.addEventListener('close',resolve,{once:true})),
      new Promise(resolve=>setTimeout(resolve,750)),
    ]);
  }
  socket.close();
}
