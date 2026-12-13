import { ok, err } from '@civic-source/types';
import type { Result, IXmlToMarkdownAdapter } from '@civic-source/types';
import { USLM_ELEMENTS } from './constants.js';
import { createLogger, normalizeUscSection } from '@civic-source/shared';
import { parseUslmXml } from './parser.js';
import { extractTextFromNodes, findElements, getElementName } from './xml-utils.js';
import { private1511, bindPrivateScope } from './candidate-1511.js';
import { generateMarkdownForSection } from './markdown-generator.js';
import type { MarkdownFile } from './markdown-generator.js';

import { buildSectionPath } from './markdown-format.js';

const LEVEL_TITLES = new Set(['7', '12', '19', '21', '25', '29', '38', '42']);
const LEVEL_PARENTS = new Set(['chapter', 'subchapter', 'subtitle']);
const LEVEL_BODY = new Set(['content', 'chapeau', 'paragraph', 'subsection']);

interface SectionEntry {
  recovered: boolean;
  chapterNum: string;
  sectionChildren: unknown[];
  sectionNum: string;
  identifier: string | undefined;
  routeNum?: string;
  chapterIdentifier: string | undefined;
}

const log = createLogger('transformer');

/** Extract a number string from a USLM identifier attribute or num child */
function extractNumFromId(
  children: unknown[],
  attrs: Record<string, string>,
  fallback: string
): string {
  const id = attrs['@_identifier'];
  if (id) {
    const match = /(\d+[\w-]*)$/.exec(id);
    if (match?.[1]) return match[1];
  }
  const firstNum = findElements(children, USLM_ELEMENTS.num)[0];
  if (firstNum) {
    const text = extractTextFromNodes(firstNum.children).replace(/[^0-9a-zA-Z-]/g, '');
    return text || fallback;
  }
  return fallback;
}

/** Recognize only complete same-title section locators. Compound records retain
 * their legacy representation pending a separate publication contract. */
function sourceIdentityKind(identifier: string | undefined, title: string) {
  const prefix = `/us/usc/t${title}/s`;
  const validToken = (token: string) => /^\d+[A-Za-z0-9–-]*$/.test(token);
  const parts = identifier?.split(/\s+/) ?? [];
  if (parts.length > 1 && parts.every(part => part.startsWith(prefix) && validToken(part.slice(prefix.length)))) {
    return 'grouped';
  }
  if (!identifier?.startsWith(prefix)) return 'unknown';
  const tokens = identifier.slice(prefix.length).split('...');
  if (tokens.length === 2 && tokens.every(validToken)) return 'ranged';
  return tokens.length === 1 && tokens.every(validToken) ? 'regular' : 'unknown';
}

/** Container element names that may wrap sections at any depth */
const CONTAINER_TAGS: ReadonlySet<string> = new Set([
  USLM_ELEMENTS.subtitle,
  USLM_ELEMENTS.part,
  USLM_ELEMENTS.subpart,
  USLM_ELEMENTS.chapter,
  USLM_ELEMENTS.subchapter,
  USLM_ELEMENTS.division,
]);

/**
 * Recursively walk the tree to find all <section> elements at any depth.
 * Tracks the nearest <chapter> ancestor to assign chapter context.
 */
function findAllSections(
  nodes: unknown[],
  currentChapter: string,
  title: string,
  owners: Map<string, string>,
  chapterIdentifier?: string, parentTag = "", inSubdivision = false, inLevel = false
): SectionEntry[] {
  const results: SectionEntry[] = [];

  for (const node of nodes) {
    if (node === null || typeof node !== 'object' || Array.isArray(node)) continue;
    const obj = node as Record<string, unknown>;
    const tag = getElementName(node);
    if (tag === null) continue;

    if (tag === USLM_ELEMENTS.section) {
      const children = obj[tag] as unknown[];
      const attrs = getAttrsFromNode(obj);
      const sectionNum = extractNumFromId(children, attrs, '0');
      if (inSubdivision && (currentChapter === '0' || !/^\d+$/.test(sectionNum) ||
          attrs['@_identifier'] !== `/us/usc/t54/s${sectionNum}` ||
          findElements(children, USLM_ELEMENTS.num)[0]?.attrs['@_value'] !== sectionNum)) continue;
      if (inLevel) {
        const label = findElements(children, USLM_ELEMENTS.num)[0]?.attrs['@_value'];
        const hasBody = children.some(child => LEVEL_BODY.has(getElementName(child) ?? ''));
        if (attrs['@_status'] !== undefined || !hasBody || currentChapter === '0' ||
            !/^\d+[A-Za-z0-9]*$/.test(sectionNum) || label !== sectionNum ||
            attrs['@_identifier'] !== `/us/usc/t${title}/s${sectionNum}`) continue;
      }
      results.push({ recovered: inLevel || inSubdivision, chapterNum: currentChapter, sectionChildren: children, sectionNum, identifier: attrs['@_identifier'], chapterIdentifier });
    } else if (CONTAINER_TAGS.has(tag) || (tag === 'level' && LEVEL_TITLES.has(title) && LEVEL_PARENTS.has(parentTag)) || (title === '54' && parentTag === USLM_ELEMENTS.division && tag === 'subdivision')) {
      const children = obj[tag] as unknown[];
      const attrs = getAttrsFromNode(obj);
      // Update chapter context when we enter a chapter element
      let nextChapter = currentChapter;
      let nextIdentifier = chapterIdentifier;
      if (tag === USLM_ELEMENTS.chapter) {
        const identifier = attrs['@_identifier'];
        const nums = findElements(children, USLM_ELEMENTS.num);
        const label = nums[0]?.attrs['@_value'];
        nextIdentifier = undefined;
        nextChapter = extractNumFromId(children, attrs, currentChapter);
        if (/\p{Dash}/u.test(identifier ?? '') || /\p{Dash}/u.test(label ?? '')) {
          if (!label || !/^\d+[A-Za-z]+[–-]\d+$/.test(label) || nums.length !== 1 ||
              identifier !== `/us/usc/t${title}/ch${label}` ||
              extractTextFromNodes(nums[0]!.children) !== `CHAPTER ${label}—`) {
            throw new Error(`Unqualified chapter identity: ${identifier}`);
          }
          nextChapter = label.replace('–', '-');
          const key = nextChapter.toLowerCase();
          if (owners.has(key)) throw new Error(`Competing chapter owners: ${owners.get(key)} and ${identifier}`);
          owners.set(key, identifier);
          nextIdentifier = identifier;
        }
      }
      results.push(...findAllSections(children, nextChapter, title, owners, nextIdentifier, tag, inSubdivision || tag === 'subdivision', inLevel || tag === 'level'));
    }
  }

  return results;
}

/** Extract :@ attributes from a preserveOrder node */
function getAttrsFromNode(obj: Record<string, unknown>): Record<string, string> {
  if (':@' in obj && obj[':@'] !== null && typeof obj[':@'] === 'object') {
    const raw = obj[':@'] as Record<string, unknown>;
    const result: Record<string, string> = {};
    for (const [k, v] of Object.entries(raw)) {
      result[k] = String(v);
    }
    return result;
  }
  return {};
}

/** XML-to-Markdown transformer implementing IXmlToMarkdownAdapter */
export class XmlToMarkdownAdapter implements IXmlToMarkdownAdapter {
  private readonly currentThrough: string;

  observeCandidate?: (owner: {path: string; identifier: string | null; xmlId: string | null}, product: MarkdownFile) => void;

  private1511Scope: Uint8Array|undefined;

  constructor(currentThrough = 'Unknown') {
    this.currentThrough = currentThrough;
  }

  /** Transform a USLM XML string into a single combined markdown string */
  transform(xml: string): Result<string> {
    const result = this.transformToFiles(xml);
    if (!result.ok) return result;

    const combined = result.value.map((f) => f.content).join('\n---\n\n');
    return ok(combined);
  }

  /** Transform XML into individual MarkdownFile objects (one per section) */
  transformToFiles(xml: string): Result<MarkdownFile[]> {
    const timer = log.startTimer('Full transformation');

    const parseResult = parseUslmXml(xml);
    if (!parseResult.ok) return parseResult;

    const { root, titleNumber } = parseResult.value;
    const titleNum = titleNumber ?? '0';

    // Find the title node — may be inside lawDoc (USLM 2.0) or uscDoc (USLM 1.0)
    const docRoot = findElements(root, USLM_ELEMENTS.lawDoc)[0]
      ?? findElements(root, USLM_ELEMENTS.uscDoc)[0];
    const docChildren = docRoot ? docRoot.children : root;

    // USLM 1.0 wraps content in <main>; USLM 2.0 has <title> directly under root
    const mainEl = findElements(docChildren, USLM_ELEMENTS.main)[0];
    const titleSource = mainEl ? mainEl.children : docChildren;
    const firstTitle = findElements(titleSource, USLM_ELEMENTS.title)[0];

    if (!firstTitle) {
      return err(new Error('No title element found in document'));
    }

    const sourceOwners = new WeakMap<unknown[], {path:string;identifier:string|null;xmlId:string|null}>();
    function visit(children: unknown[], parent: string) {
      let ordinal = 0;
      for (const node of children) {
        const tag = getElementName(node);
        if (!tag || tag.startsWith('?') || tag.startsWith('#') || tag.startsWith('!')) continue;
        const obj = node as Record<string, unknown>;
        const descendants = obj[tag];
        if (!Array.isArray(descendants)) continue;
        const path = parent + '/' + (++ordinal);
        if (tag === 'section') {
          const attrs = getAttrsFromNode(obj);
          sourceOwners.set(descendants,{path:path.slice(1),identifier:attrs['@_identifier'] ?? null,xmlId:attrs['@_id'] ?? null});
        }
        visit(descendants,path);
      }
    }
    visit(root,'');
    const titleChildren = firstTitle.children;
    let entries: SectionEntry[];
    try {
      entries = findAllSections(titleChildren, '0', titleNum, new Map());
    } catch (error) {
      return err(error instanceof Error ? error : new Error(String(error)));
    }
    const citations = new Map<string, boolean>();
    const occupied = new Map<string, boolean>();
    for (const entry of entries) {
      const nums = findElements(entry.sectionChildren, USLM_ELEMENTS.num);
      const label = nums[0]?.attrs['@_value'];
      const kind = sourceIdentityKind(entry.identifier, titleNum);
      const dashed = kind !== 'grouped' && kind !== 'ranged' && !!(label?.includes('–') || entry.identifier?.includes('–'));
      let routeNum = entry.sectionNum;
      if (dashed) {
        // Only single provisions with a complete, agreeing source identity qualify.
        const marker = nums[0] && extractTextFromNodes(nums[0].children);
        if (nums.length !== 1 || !label || marker !== `§ ${label}.` || !/^\d+[A-Za-z]*(?:[–-]\d+[A-Za-z]*)+$/.test(label)
          || entry.identifier !== `/us/usc/t${titleNum}/s${label}`) {
          return err(new Error(`Unverified dashed section identity: ${entry.identifier}`));
        }
        const key = normalizeUscSection(label);
        if (!key) return err(new Error(`Invalid dashed section label: ${label}`));
        entry.sectionNum = label;
        routeNum = key;
        entry.routeNum = key;
      }
      const path = buildSectionPath(titleNum, entry.chapterNum, routeNum);
      if (occupied.has(path) && (dashed || entry.recovered || occupied.get(path))) {
        return err(new Error(`Conflicting owners for ${path}`));
      }
      occupied.set(path, dashed || entry.recovered);
      if (citations.has(routeNum) && (entry.recovered || citations.get(routeNum))) return err(new Error("Competing citation " + routeNum));
      citations.set(routeNum, entry.recovered);
    }
    const files: MarkdownFile[] = [];
    let context:ReturnType<typeof bindPrivateScope>|undefined;
    try {
      if (this.private1511Scope) context=bindPrivateScope(this.private1511Scope,xml,this.currentThrough);
    } catch (e) {
      return err(e instanceof Error?e:new Error(String(e)));
    }
    let processed = 0;
    let skipped = 0;

    for (const entry of entries) {
      const { chapterNum, sectionChildren, sectionNum } = entry;
      const owner = sourceOwners.get(sectionChildren);
      try {
        if (!owner) throw new Error('missing source owner object');
        const file = generateMarkdownForSection(
          sectionChildren,
          titleNum,
          chapterNum,
          sectionNum,
          this.currentThrough,
          undefined,
          entry.routeNum,
          entry.chapterIdentifier,
          context ? body=>private1511(body,sectionChildren,owner,context!) : undefined
        );
        this.observeCandidate?.(owner,file);
        files.push(file);
        processed++;
      } catch (error: unknown) {
        skipped++;
        const message = error instanceof Error ? error.message : String(error);
        if (entry.routeNum || (context && owner?.identifier==='/us/usc/t2/s1511')) return err(new Error(`Cannot generate qualified section ${entry.identifier}: ${message}`));
        log.warn('Skipping malformed section', { sectionNum, chapterNum, error: message });
      }
    }

    timer();
    log.info('Transformation complete', { processed, skipped, totalFiles: files.length });
    log.logMemory();

    return ok(files);
  }
}

