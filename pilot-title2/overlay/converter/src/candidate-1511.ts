import { createHash } from 'node:crypto';
import { gunzipSync } from 'node:zlib';
import { formatListItem } from './markdown-format.js';
import { extractHeading, extractTextFromNodes, findElements } from './xml-utils.js';

const SECTION = '/us/usc/t2/s1511';
const XML = '9597fbec3ad28092b7ed17ff237857589db1dd1e2bc2f38ace99403d44ce09eb';
const ID = 'iddcde37d0-3a6e-11f1-a0f3-db3efcbbb4ee';
const ORIGIN = '/us/pl/104/4/tI/s110';
const TITLE2 = '/us/usc/t2/s';
const TARGETS = new Map([
  [TITLE2+'1532',['1/2/1/42/9/4','iddcde3812-3a6e-11f1-a0f3-db3efcbbb4ee','statute/title-2/chapter-25/section-1532/index.html']],
  [TITLE2+'658',['1/2/1/29/8/4/3','iddcb32efa-3a6e-11f1-a0f3-db3efcbbb4ee','statute/title-2/chapter-17a/section-658/index.html']]
]);
type Owner = {path:string;identifier:string|null;xmlId:string|null};
type Scope = {locator:string;xmlId:string;identifier:string;route:string;state:string};
type Context = {xmlSha: string; scope: Scope[]; edition:string};
const SCOPE='e6772097a67d0a49fbc3c1b58c16c4b76e56df1a15dd90708c48e55bc060d953';
const OWN_ROUTE='statute/title-2/chapter-25/section-1511/index.html';
export const QUOTE_SOURCE='Quote source: Pub. L. 104–4, title I, § 110.';
export function bindPrivateScope(bytes:Uint8Array, xml:string, edition:string):Context {
  const xmlSha=sourceHash(xml);
  if(xmlSha!==XML || edition!=='PL 119-154' || createHash('sha256').update(bytes).digest('hex')!==SCOPE) throw new Error('private edition or scope not pinned');
  const scope=JSON.parse(gunzipSync(bytes,{maxOutputLength:2_000_000}).toString('utf8')) as Scope[];
  if(scope.length!==1638 || new Set(scope.map(r=>r.locator)).size!==1638) throw new Error('scope owner inventory changed');
  return {xmlSha,scope,edition};
}
function only<T>(xs:T[],why:string): T {
  if(xs.length!==1) throw new Error(why);
  return xs[0]!;
}
export function toPath(ctx:Context, id:string):string {
  const hit=only(ctx.scope.filter(x=>x.identifier===id),'ambiguous or absent manifest target');
  if (only(ctx.scope.filter(x=>x.route===hit.route && x.state==='eligible-private'),'competing route')!==hit) throw new Error('target route unqualified');
  const target=TARGETS.get(id);
  if(!target || hit.locator!==target[0] || hit.xmlId!==target[1] || hit.route!==target[2]) throw new Error('target provenance mismatch');
  if(hit.state!=='eligible-private' || !/^statute\/title-2\/chapter-[a-z0-9-]+\/section-[a-z0-9-]+\/index\.html$/.test(hit.route)) {
    throw new Error('unqualified destination');
  }
  return '/us-code-tracker/'+hit.route.slice(0,-'index.html'.length);
}
function exactText(nodes:unknown[]):string {
  return extractTextFromNodes(nodes);
}
function markdownLiteral(s:string):string {
  return s.replace(/[\\`*_{}\[\]#!|~]/g, ch=>'\\'+ch);
}
function byValue(nodes:unknown[], tag:string, value:string):unknown[] {
  return only(findElements(nodes,tag).filter(e=>(
    findElements(e.children,'num').some(n=>n.attrs['@_value']===value)
  )), 'missing or duplicate provision').children;
}
function patchLink(body:string, nodes:unknown[], target:string, ctx:Context, marker:string, depth:number):string {
  const content=only(findElements(nodes,'content'),'content shape changed').children;
  const container=findElements(content,'p');
  const found=only(findElements(container.length===1?container[0]!.children:content,'ref'), 'missing or competing XML ref');
  if(found.attrs['@_href']!==target || found.attrs['@_idref']) throw new Error('source target mismatch');
  const label=exactText(found.children);
  const ownedLine=formatListItem(marker,[extractHeading(nodes),exactText(content)].filter(Boolean).join(' '),depth);
  return linkOwningLine(body,ownedLine,label,toPath(ctx,target));
}
export function linkOwningLine(body:string, original:string, label:string, dest:string):string {
  const lines=body.split('\n');
  const i=lines.indexOf(original);
  if(i<0 || i!==lines.lastIndexOf(original) || !/^[A-Za-z0-9. ]+$/.test(label) || original.split(label).length!==2) throw new Error('ambiguous or missing owning line');
  lines[i]=original.replace(label,'['+label+']('+dest+')');
  return lines.join('\n');
}
function noteProjection(note: {children:unknown[];attrs:Record<string,string>}) {
  const h=exactText(only(findElements(note.children,'heading'),'note heading changed').children);
  const ps=findElements(note.children,'p');
  if(ps.length===0) return '### '+markdownLiteral(h);
  const p=only(ps,'unexpected note paragraph count').children;
  if(note.attrs['@_topic']!=='effectiveDate') return '#### '+markdownLiteral(h)+'\n\n'+markdownLiteral(exactText(p));
  const q=only(findElements(p,'quotedContent'),'effective-date quote changed');
  if(q.attrs['@_origin']!==ORIGIN) throw new Error('foreign quote origin');
  const idx=p.findIndex(x=>x && typeof x==='object' && 'quotedContent' in x);
  if(p.slice(idx+1).some(n=>exactText([n]))) throw new Error('post-quote prose needs explicit handling');
  return '#### '+markdownLiteral(h)+'\n\n'+markdownLiteral(exactText(p.slice(0,idx)))+'\n\n> '+markdownLiteral(exactText(q.children))+'\n\n'+QUOTE_SOURCE;
}
export function private1511(body:string, children:unknown[], own:Owner, ctx:Context):string {
  if(own.identifier!==SECTION) return body;
  const row=only(ctx.scope.filter(x=>x.identifier===SECTION),'section owner not unique');
  if(ctx.edition!=='PL 119-154' || ctx.xmlSha!==XML || row.route!==OWN_ROUTE || own.xmlId!==ID || row.xmlId!==ID || row.locator!==own.path || row.state!=='eligible-private') {
    throw new Error('private §1511 source owner not qualified');
  }
  const noteSet=only(findElements(children,'notes'),'notes owner changed');
  const notes=findElements(noteSet.children,'note');
  const expected=['editorialNotes','referencesInText','statutoryNotes','effectiveDate'];
  if(notes.length!==4 || notes.some((x,i)=>x.attrs['@_topic']!==expected[i])) throw new Error('note classification changed');
  const [operative, previous, next]=body.split('\n## Notes\n');
  if(operative===undefined || previous===undefined || next!==undefined) throw new Error('notes layout changed');
  const b=byValue(children,'subsection','b');
  const c=byValue(children,'subsection','c');
  const one=patchLink(operative,byValue(b,'paragraph','1'),TITLE2+'1532',ctx,'(1)',1);
  const two=patchLink(one,c,TITLE2+'658',ctx,'(c)',0);
  return two+'\n## Notes\n\n'+notes.map(noteProjection).join('\n\n');
}
export const sourceHash=(s:string)=>createHash('sha256').update(s).digest('hex');
