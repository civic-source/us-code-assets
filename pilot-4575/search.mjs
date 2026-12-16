import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join, resolve, sep } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
const root=resolve(process.argv[2],"pagefind");
globalThis.fetch=async input=>{
  const parsed=new URL(typeof input==="string"?input:input instanceof URL?input.href:input.url);
  assert.equal(parsed.protocol,"file:");
  const file=fileURLToPath(parsed);
  assert(file.startsWith(root+sep));
  return new Response(await readFile(file),{headers:{"content-type":file.endsWith(".wasm")?"application/wasm":"application/octet-stream"}});
};
const { createInstance }=await import(pathToFileURL(join(root,"pagefind.js")).href);
const index=createInstance({basePath:pathToFileURL(root+sep).href,baseUrl:"/us-code-tracker/"});
const path="/us-code-tracker/statute/title-2/chapter-45/section-4575/";
try {
  for(const [q,phrase] of [["population of the State is less than","$1,518,333"],["if such population is 28","$2,619,720"],
     ["shall be deemed to be whichever","whichever of the following is the higher"]]){
    const result=await index.search('"'+q+'"');
    const hits=await Promise.all(result.results.map(h=>h.data()));
    assert(hits.some(h=>h.url===path && h.content.includes(phrase)), "missing repaired compensation text in Pagefind");
  }
  console.log(JSON.stringify({route:path,queriesPassed:3}));
} finally {await index.destroy();}
