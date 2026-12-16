import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const sha = (x: Buffer | string) => createHash("sha256").update(x).digest("hex");
const [tracker, staged, witnessPath, output] = process.argv.slice(2);
assert(tracker && staged && witnessPath && output);
const witness = JSON.parse(readFileSync(witnessPath,"utf8"));
const source = "9597fbec3ad28092b7ed17ff237857589db1dd1e2bc2f38ace99403d44ce09eb";
const edition = "PL 119-154";
const owner = "/us/usc/t2/s4575";
const slug = "title-2/chapter-45/section-4575";
const publisherId = "iddd19b935-3a6e-11f1-a0f3-db3efcbbb4ee";
assert.equal(witness.sourceSha256,source);
assert.equal(witness.edition,edition);
assert.equal(witness.slug,slug);

const candidate = JSON.parse(readFileSync(staged,"utf8"));
assert.equal(candidate.state,"candidate-only");
assert.equal(candidate.provenance.sourceSha256,source);
assert.equal(candidate.provenance.release,edition);
assert.equal(candidate.provenance.bodyProfile,"source-fidelity-v1");
const match = candidate.records.filter((r:{identifier:string})=> r.identifier===owner);
assert.equal(match.length,1);
const [row] = match;
assert.equal(row.publisherId,publisherId);
assert.equal(row.chapterIdentifier,"/us/usc/t2/ch45");
assert(row.sourceStatus === null || row.sourceStatus === "active");
assert.equal(row.path.replace(/^statutes\//,"").replace(/\.md$/,"").toLowerCase(),slug);
assert.equal(sha(row.bodyMarkdown),row.bodySha256);
const {withSourceFootnoteLinks} = await import(pathToFileURL(resolve(tracker,"apps/web/src/lib/anchored-entry.ts")).href);
const proof = { owner, bodySha256: row.bodySha256, edition, memberSha256:source,
  ownerLocator:witness.ownerLocator, occurrences:witness.occurrences, edges:witness.edges };
const rendered = await withSourceFootnoteLinks({sourceOwner:owner,body:row.bodyMarkdown,rendered:{html:""}},
  proof,{edition,memberSha256:source,proofSha256:sha(JSON.stringify(proof))});
if (!rendered.ok) throw rendered.error;
writeFileSync(output, JSON.stringify({slug,owner,publisherId,edition,html:rendered.value.rendered.html}),{flag:"wx"});
console.log(JSON.stringify({scope:"nonpublishing-one-owner",candidateSha256:sha(readFileSync(staged)),
  markdownSha256:row.bodySha256,readerBodySha256:sha(rendered.value.rendered.html)}));
