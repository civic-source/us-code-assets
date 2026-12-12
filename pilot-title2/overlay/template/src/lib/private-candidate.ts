import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
const hash=(b:Buffer)=>createHash('sha256').update(b).digest('hex');
export function candidate(){
 if(process.env.PRIVATE_BATCH_ROOT!==process.cwd()||process.env.PRIVATE_TITLE1!=='1')throw Error('Private fixture required');
 const b=fs.readFileSync('candidate.json');
 if(hash(b)!=='03798d1c201d07bb80ff570abe1cfa76ca12e7027f8160adafd4971fa0b79469')throw Error('Candidate digest mismatch');
 return JSON.parse(b.toString());
}
const context=candidate();
const directory='content-data/statutes';
const files=fs.readdirSync(directory,{recursive:true,withFileTypes:true}).filter(f=>f.isFile());
if(files.length!==Object.keys(context.records).length)throw Error('Wrong cohort');
for(const f of files){
 const p=path.join(f.parentPath,f.name);if(hash(fs.readFileSync(p))!==context.records[path.relative('content-data',p)])throw Error('Candidate member mismatch');
}
