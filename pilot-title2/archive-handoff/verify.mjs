import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { pointerTarget } from '../pointer-target.mjs';

const [endpoint,valid,stale,citation,digest,generation,manifest]=JSON.parse(readFileSync(0,'utf8'));
const prefix='/us-code-tracker/';
const search=prefix+'search/';
const chapter=prefix+'browse/title-2/chapter-25/';
const socket=new WebSocket(endpoint);
let shutdown;
try {
  await new Promise((resolve,reject)=>{
    socket.addEventListener('open',resolve,{once:true});
    socket.addEventListener('error',()=>reject(Error('Chrome connection failed')),{once:true});
  });
  let seq=0;
  const pending=new Map(), documents=new Map(), finished=new Set();
  socket.addEventListener('message',({data})=>{
    const m=JSON.parse(data);
    const reply=pending.get(m.id);
    if(reply) {
      pending.delete(m.id);
      m.error?reply.reject(Error(m.error.message)):reply.resolve(m.result);
    }
    if(m.method==='Network.responseReceived'&&m.params.type==='Document')
      documents.set(m.params.response.url,[m.params.requestId,m.params.response.status]);
    if(m.method==='Network.loadingFinished') finished.add(m.params.requestId);
  });
  const call=(method,params={})=>new Promise((resolve,reject)=>{
    const id=++seq;
    pending.set(id,{resolve,reject});
    socket.send(JSON.stringify({id,method,params}));
  });
  shutdown=()=>call('Browser.close');
  async function wait(fn,label) {
    for(let i=0;i<120;i++) {
      const value=await fn();
      if(value) return value;
      await new Promise(resolve=>setTimeout(resolve,75));
    }
    throw Error('Timed out: '+label);
  }
  async function requireResponse(url,expected) {
    await wait(()=>documents.has(url)&&finished.has(documents.get(url)[0]),url);
    const [id,status]=documents.get(url);
    assert.equal(status,200);
    assert.equal((await call('Page.getFrameTree')).frameTree.frame.url,url);
    const data=await call('Network.getResponseBody',{requestId:id});
    const actual=createHash('sha256').update(Buffer.from(data.body,data.base64Encoded?'base64':'utf8')).digest('hex');
    if(expected) assert.equal(actual,expected);
    return actual;
  }
  async function navigate(url) {
    documents.delete(url);
    const nav=await call('Page.navigate',{url});
    assert(!nav.errorText);
    await requireResponse(url);
  }
  async function locate(selector) {
    const {root}=await call('DOM.getDocument');
    const {nodeId}=await call('DOM.querySelector',{nodeId:root.nodeId,selector});
    return nodeId;
  }
  async function click(selector) {
    const nodeId=await wait(()=>locate(selector),selector);
    const {node}=await call('DOM.describeNode',{nodeId,depth:-1});
    const {x,y}=await pointerTarget(call,{...node,nodeId});
    for(const type of ['mousePressed','mouseReleased']) {
      await call('Input.dispatchMouseEvent',{type,x,y,button:'left',clickCount:1});
    }
  }
  function link(path,area='') { return area+'a[href="'+path+'"]'; }
  await call('Network.enable');
  await call('Network.setCacheDisabled',{cacheDisabled:true});
  await call('Page.enable');
  await call('Emulation.setScriptExecutionDisabled',{value:true});
  await navigate(valid+search);
  documents.delete(valid+citation);
  await click(link(citation,'main ul '));
  await requireResponse(valid+citation,digest);
  documents.delete(valid+chapter);
  await click(link(chapter,'nav '));
  await requireResponse(valid+chapter);
  documents.delete(valid+citation);
  await click(link(citation,'nav '));
  await requireResponse(valid+citation,digest);
  console.log('Exact citation and chapter round trip opened pinned archive bytes without JavaScript.');
  await call('Emulation.setScriptExecutionDisabled',{value:false});
  async function query(origin) {
    await navigate(origin+search);
    const {result}=await call('Runtime.evaluate',{expression:'document.readyState',returnByValue:true});
    if(result.value!=='complete') {
      await wait(async()=> (await call('Runtime.evaluate',{expression:'document.readyState',returnByValue:true})).result.value==='complete','search loader document');
    }
    const nodeId=await wait(()=>locate('input'),'search input');
    await call('DOM.focus',{nodeId});
    await call('Input.insertText',{text:'Cost of regulations'});
    await click('button');
  }
  await query(valid);
  documents.delete(valid+citation);
  await click(link(citation,'#results '));
  await requireResponse(valid+citation,digest);
  console.log('Original private loader search click opened exact archive bytes, generation '+generation+'.');

  await query(stale);
  await wait(async()=>{
    const {result}=await call('Runtime.evaluate',{
      expression:"document.querySelector('[role=status]').textContent.startsWith('Search unavailable')",
      returnByValue:true
    });
    return result.value;
  },manifest+' refusal');
  assert.equal(await locate('#results a'),0);
  await call('Emulation.setScriptExecutionDisabled',{value:true});
  documents.delete(stale+citation);
  await click(link(citation,'main ul '));
  await requireResponse(stale+citation,digest);
  console.log('Stale search manifest refused without hiding the side-by-side exact citation.');
} finally {
  if(shutdown && socket.readyState===WebSocket.OPEN) {
    await Promise.race([
      shutdown().catch(()=>{}),
      new Promise(resolve=>socket.addEventListener('close',resolve,{once:true})),
      new Promise(resolve=>setTimeout(resolve,750)),
    ]);
  }
  socket.close();
}
