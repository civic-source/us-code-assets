// Runs inside the existing CDP browser session. Page scripts remain disabled throughout these navigations.
import { pointerTarget } from './pointer-target.mjs';

export async function verifyReader({call, docs, finished, wait, origin, cases}) {
  const {createHash} = await import('node:crypto');
  const assert = (ok, label) => { if (!ok) throw Error(label); };
  const attr = (n, key) => {
    const a = n.attributes || [];
    for (let i=0;i<a.length;i+=2) if(a[i]===key) return a[i+1];
  };
  const text = n => n.nodeType===3 ? n.nodeValue : (n.children||[]).map(text).join('');
  const flatten = n => [n,...(n.children||[]).flatMap(flatten)];
  await call('Emulation.setScriptExecutionDisabled',{value:true});
  await call('Network.setCacheDisabled',{cacheDisabled:true});
  let previous;
  for (const c of cases) {
    const target=origin+c.path;
    const evidence={requested:c.path, action:c.click?'click':'navigate'};
    try {
      docs.delete(target);
      if(c.click) {
        const roots=c.linkOwner?previous.filter(n=>n.nodeName==='LI' && attr(n,'id')===c.linkOwner):[];
        if(c.linkOwner) assert(roots.length===1,'citation owner absent or ambiguous');
        const links=(c.linkOwner?flatten(roots[0]):previous).filter(n=>n.nodeName==='A' && attr(n,'href')===c.path);
        if(c.linkOwner) assert(links.length===1,'ambiguous owner-linked destination');
        const link=links[0];
        assert(link,'link absent from previous document');
        let x,y;
        if (c.linkOwner) {
          evidence.pointer = {};
          ({ x,y } = await pointerTarget(call,link,evidence.pointer));
          Object.assign(evidence.pointer,{x,y});
        } else {
          await call('DOM.scrollIntoViewIfNeeded',{nodeId:link.nodeId});
          const {model}=await call('DOM.getBoxModel',{nodeId:link.nodeId});
          const q=model.content;
          x=(q[0]+q[4])/2;
          y=(q[1]+q[5])/2;
        }
        for(const type of ['mousePressed','mouseReleased'])
          await call('Input.dispatchMouseEvent',{type,x,y,button:'left',clickCount:1});
      } else {
        const nav=await call('Page.navigate',{url:target});
        evidence.navigationError=nav.errorText;
        assert(!nav.errorText,'navigation failed');
      }
      await wait(()=>docs.has(target) && finished.has(docs.get(target)[0]));
      const [id,status]=docs.get(target);
      const frame=(await call('Page.getFrameTree')).frameTree.frame;
      Object.assign(evidence,{status,final:frame.url,unreachable:frame.unreachableUrl});
      assert(status===200,'document HTTP status');
      assert(frame.url===target && !frame.unreachableUrl,'document URL or error page');
      const r=await call('Network.getResponseBody',{requestId:id});
      evidence.sha256=createHash('sha256').update(Buffer.from(r.body,r.base64Encoded?'base64':'utf8')).digest('hex');
      assert(evidence.sha256===c.digest,'document digest');
      const {root}=await call('DOM.getDocument',{depth:-1});
      previous=flatten(root);
      const heads=previous.filter(n=>n.nodeName==='H1').map(n=>text(n).trim());
      evidence.h1=heads;assert(heads.length===1 && heads[0]===c.heading,'H1 mismatch');
      if(c.chapter) {
        assert(previous.some(n=>n.nodeName==='P' && text(n).trim()==='Private PL 119-154'),'chapter edition');
        assert(previous.some(n=>n.nodeName==='NAV' && flatten(n).some(x=>x.nodeName==='A' && attr(x,'href')===c.section)),'chapter section link');
      } else {
        assert(previous.some(n=>n.nodeName==='ARTICLE' && flatten(n).some(x=>x.nodeName==='H1')),'article heading owner');
        assert(previous.some(n=>n.nodeName==='META' && attr(n,'name')==='candidate-edition' && attr(n,'content')==='pl-119-154'),'article edition');
        assert(previous.some(n=>n.nodeName==='NAV' && attr(n,'aria-label')==='Chapter' && flatten(n).some(x=>x.nodeName==='A' && attr(x,'href')===c.back)),'chapter return');
      }
      if(c.anchors) {
        const article=previous.filter(n=>n.nodeName==='ARTICLE');
        assert(article.length===1,'ambiguous article');
        const children=article[0].children||[];
        const notes=children.filter(n=>n.nodeName==='H3'||n.nodeName==='H4').map(n=>text(n).trim());
        assert(JSON.stringify(notes)===JSON.stringify(['Editorial Notes','References in Text','Statutory Notes and Related Subsidiaries','Effective Date']),'note order');
        const quote=children.findIndex(n=>n.nodeName==='BLOCKQUOTE');
        const credit='Quote source: Pub. L. 104–4, title I, § 110.';
        const afterQuote=children.slice(quote+1).find(n=>n.nodeType===1);
        assert(quote>=0 && afterQuote?.nodeName==='P' && text(afterQuote).trim()===credit && !text(children[quote]).includes(credit),'separate quote attribution');
        const anchorLabels={
          'subsec-a':['(a)','Sense of Congress'],
          'subsec-b':['(b)','Statement of cost'],
          'subsec-b-1':['(1)','an estimate by the relevant agency'],
          'subsec-b-2':['(2)','the cost estimate prepared by the Congressional Budget Office'],
          'subsec-c':['(c)','Cooperation of Office of Management and Budget'],
        };
        for(const id of c.anchors) {
          const nodes=previous.filter(n=>attr(n,'id')===id);
          assert(nodes.length===1 && nodes[0].nodeName==='LI','fragment missing or ambiguous');
          const nav=await call('Page.navigate',{url:target+'#'+id});assert(!nav.errorText,'fragment navigation');
          await wait(async()=>{
            const frame=(await call('Page.getFrameTree')).frameTree.frame;
            return frame.url===target && frame.urlFragment==='#'+id && !frame.unreachableUrl;
          });
          const {root:fragmentRoot}=await call('DOM.getDocument',{depth:-1});
          previous=flatten(fragmentRoot);
          const articles=previous.filter(n=>n.nodeName==='ARTICLE');
          assert(articles.length===1,'missing article after navigation');
          const actual=flatten(articles[0]).filter(n=>attr(n,'id')===id);
          const [label,start]=anchorLabels[id];
          assert(actual.length===1 && actual[0].nodeName==='LI','fragment outside expected article');
          assert(text(actual[0]).trim().startsWith(label+' '+start),'fragment provision mislabeled');
        }
      }
      console.error('reader verified',JSON.stringify(evidence));
    } catch(err) {
      const frame=(await call('Page.getFrameTree')).frameTree.frame;
      console.error('reader refused',JSON.stringify({...evidence,final:frame.url,unreachable:frame.unreachableUrl}));
      throw err;
    }
  }
  await call('Emulation.setScriptExecutionDisabled',{value:false});
}
