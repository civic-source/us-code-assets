import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';


export function stage(rows, bodies, store) {
  const expected = new Map();
  const keys = new Set();
  for (const row of rows.filter(r => r.expected)) {
    assert(!/[\r\n]/.test(row.path));
    assert(/^statutes\/title-2\/chapter-[A-Za-z0-9-]+\/section-[A-Za-z0-9-]+\.md$/.test(row.path));
    assert(!keys.has(row.path.toLowerCase()) && !expected.has(row.locator));
    keys.add(row.path.toLowerCase());
    expected.set(row.locator, row);
  }
  assert.equal(bodies.size, expected.size);
  for (const [owner, row] of expected) {
    const bytes = bodies.get(owner);
    assert(bytes && bytes.length === row.bytes && hash(bytes) === row.expected);
  }
  store.begin();
  for (const [owner, row] of expected) store.write(row.path, bodies.get(owner));
  const inventory = store.inspect();
  assert.equal(inventory.size, expected.size);
  for (const row of expected.values()) assert.equal(inventory.get(row.path), row.expected);
  return store.commit();
}
// parent is a trusted runner-owned directory; invocation owns the new root exclusively.
export function diskStore(parent) {
  let root, pending;
  return {
    begin() {
      assert.equal(fs.realpathSync(parent), parent);
      const st=fs.statSync(parent);assert(st.uid===process.getuid() && (st.mode&0o077)===0);
      root = fs.mkdtempSync(path.join(parent,'title2-'));
      pending = path.join(root,'pending');
      fs.mkdirSync(pending,{mode:0o700});
    },
    write(key, bytes) {
      const target = path.join(pending,key);
      fs.mkdirSync(path.dirname(target),{recursive:true,mode:0o700});
      fs.writeFileSync(target,bytes,{flag:'wx',mode:0o600});
    },
    inspect() {
      const found=new Map();
      function visit(dir) {
        for (const item of fs.readdirSync(dir,{withFileTypes:true})) {
          const p=path.join(dir,item.name);
          if(item.isDirectory()) {visit(p);continue;}
          assert(item.isFile() && fs.lstatSync(p).nlink===1);
          found.set(path.relative(pending,p),hash(fs.readFileSync(p)));
        }
      }
      visit(pending);return found;
    },
    commit() {
      const ready=path.join(root,'ready');
      fs.renameSync(pending,ready);
      return ready;
    }
  };
}
import { XmlToMarkdownAdapter } from './src/transformer.ts';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const hash=b=>createHash('sha256').update(b).digest('hex');
const [oraclePath,mode='all']=process.argv.slice(2);
const oracle=readFileSync(oraclePath);assert.equal(hash(oracle),'240801ad6e8c7425aeef3ed018af1356117dab67ed929baa6697048e659056a5');
const {records}=JSON.parse(oracle), owners=new Map(records.map(r=>[r.locator,r]));
const xml=readFileSync(0);assert.equal(hash(xml),'9597fbec3ad28092b7ed17ff237857589db1dd1e2bc2f38ace99403d44ce09eb');
const selected=new Set(records.filter(r=>r.expected).map(r=>r.locator));
assert.equal(mode,'all');
const captured=new Map();let failure;
const seen=new Set(), destinations=new Set();let bytes=0;
const adapter=new XmlToMarkdownAdapter('PL 119-154');
adapter.observeCandidate=(o,f)=>{try{
 const r=owners.get(o.path);assert(r && r.id===o.xmlId && r.identifier===o.identifier,'foreign owner');
 if(!selected.has(o.path))return;
 assert.equal(f.path,r.path);assert(!seen.has(o.path)&&!destinations.has(f.path),'duplicate');
 
 // Reproduce the retained private intermediate's declared timestamp field, before comparison.
 const split=f.content.indexOf('\n---\n',4);assert(f.content.startsWith('---\n') && split>0);
 const header=f.content.slice(0,split);const time=/^generated_at: "\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z"$/gm;
 assert.equal([...header.matchAll(time)].length,1);
 const body=Buffer.from(header.replace(time,'generated_at: "unpublished-dry-run"')+f.content.slice(split));
 assert.equal(hash(body),r.expected,'body digest mismatch at '+o.path);assert.equal(body.length,r.bytes);bytes+=body.length;seen.add(o.path);destinations.add(f.path);captured.set(o.path,body);
 }catch(error){failure??=error;throw error;}
};
const result=adapter.transformToFiles(xml.toString('utf8'));if(failure)throw failure;assert(result.ok,'source transform refused');assert.equal(seen.size,selected.size);
console.log(JSON.stringify({mode,checked:seen.size,bytes,withheld:records.filter(r=>!r.expected).length}));
if(process.argv[4]){assert.equal(mode,'all');console.log(JSON.stringify({ready:stage(records,captured,diskStore(process.argv[4]))}));}