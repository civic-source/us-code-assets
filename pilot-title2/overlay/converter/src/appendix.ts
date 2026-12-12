import { createHash } from 'node:crypto';
import { err, ok, type Result } from '@civic-source/types';
import { parseUslmXml } from './parser.js';
import { findElements } from './xml-utils.js';

interface AppendixExpectation { member: string; edition: string }
interface AppendixOwner extends AppendixExpectation {
  docNumber: string;
  sha256: string;
  identifier: string | null;
}
export type AppendixReport =
  | { kind: 'unsupported-body'; owner: AppendixOwner; families: readonly string[] }
  | { kind: 'publisher-notice'; owner: AppendixOwner; number: string; heading: string; paragraphs: string[] };

// Exact member bytes from the OLRC Online@119-154 all-title XML archive,
// SHA-256 c86f7ded723834e42a5daad41b7f1d30d93435d83587e8dbdf309b33b00c2b4e.
const inventory = new Map<string, { docNumber: string; sha256: string; families: readonly string[] }>([
  ['usc05A.xml', { docNumber: '5a', sha256: '8b229015ce070bacbbeb10bbc11f015474ab1e905f9d6bf23f32968fd5af95cb', families: ['compiled acts', 'reorganization plans'] }],
  ['usc11a.xml', { docNumber: '11a', sha256: '795676ac094f3519541a3b669fe7082528bf2f739eb75e3ee80de3ef4d9a98c2', families: ['court rules'] }],
  ['usc18a.xml', { docNumber: '18a', sha256: 'fcc5809f248e3b1cea51546bf65c2d961b2c5bf4ca567a76012f64aa38e6eda1', families: ['compiled acts', 'levels', 'court rules'] }],
  ['usc28a.xml', { docNumber: '28a', sha256: 'b53a496849bb81beb50d02a7052907a2b9858284c2fe26f68547f1424553dd16', families: ['levels', 'court rules'] }],
  ['usc50A.xml', { docNumber: '50a', sha256: 'bd9b68af0fcc8d90752ab1c7a7792fdccb3fddaec4e89f3e9672e36c5624c62b', families: [] }],
]);

type Element = ReturnType<typeof findElements>[number];

function only(nodes: unknown[], name: string): Element {
  const matches = findElements(nodes, name);
  if (matches.length !== 1 || !matches[0]) throw new Error(`Expected one ${name}`);
  return matches[0];
}

function literal(element: Element): string {
  const [node] = element.children;
  if (element.children.length !== 1 || !node || typeof node !== 'object' ||
      !('#text' in node) || typeof node['#text'] !== 'string') throw new Error('Expected plain publisher text');
  return node['#text'];
}

/** Report-only. No statute path, fallback title, or accepted-publication record is created. */
export function inspectAppendix(bytes: Uint8Array, expected: AppendixExpectation): Result<AppendixReport> {
  const pin = inventory.get(expected.member);
  if (!pin || expected.edition !== 'Online@119-154' || createHash('sha256').update(bytes).digest('hex') !== pin.sha256) {
    return err(new Error('Unverified appendix member or edition'));
  }
  const parsed = parseUslmXml(Buffer.from(bytes).toString('utf8'));
  if (!parsed.ok) return parsed;
  try {
    const doc = only(parsed.value.root, 'uscDoc');
    const meta = only(doc.children, 'meta');
    const appendix = only(doc.children, 'appendix');
    const num = only(appendix.children, 'num');
    const identifier = appendix.attrs['@_identifier'] ?? null;
    const literalId = pin.docNumber === '50a' ? null : `/us/usc/t${pin.docNumber}`;
    if (literal(only(meta.children, 'type')) !== 'USCTitleAppendix' ||
        literal(only(meta.children, 'docNumber')) !== pin.docNumber ||
        literal(only(meta.children, 'docPublicationName')) !== expected.edition ||
        num.attrs['@_value'] !== pin.docNumber || identifier !== literalId ||
        (doc.attrs['@_identifier'] ?? null) !== literalId) return err(new Error('Conflicting appendix owner'));
    const owner = { member: expected.member, edition: expected.edition, docNumber: pin.docNumber, sha256: pin.sha256, identifier };
    if (pin.docNumber !== '50a') return ok({ kind: 'unsupported-body', owner, families: pin.families });
    const notes = only(appendix.children, 'notes');
    const paragraphs = [only(appendix.children, 'note'), only(notes.children, 'note')]
      .map(note => literal(only(note.children, 'p')));
    return ok({ kind: 'publisher-notice', owner, number: literal(num),
      heading: literal(only(appendix.children, 'heading')), paragraphs });
  } catch (error) {
    return err(error instanceof Error ? error : new Error('Invalid appendix structure'));
  }
}
