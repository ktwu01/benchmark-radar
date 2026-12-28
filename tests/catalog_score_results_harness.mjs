import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const source = readFileSync('site/assets/app.js', 'utf8');
function fn(name) {
  const start = source.indexOf(`function ${name}(`);
  assert(start >= 0, name);
  return source.slice(start, source.indexOf('\n}\n', start) + 2);
}
function constant(name) {
  const start = source.indexOf(`const ${name} = {`);
  return source.slice(start, source.indexOf('\n};', start) + 3);
}
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.ownText = ''; }
  set textContent(value) { this.ownText = value; }
  get textContent() { return this.ownText + this.children.map(child => child.textContent).join(' '); }
  append(child) { this.children.push(child); }
  addEventListener() {}
  setAttribute(key, value) { this.attrs[key] = value; }
}
let language = 'en';
const document = { createElement: tag => new Node(tag) };
const functions = ['t', 'element', 'formatDate', 'safeHttpUrl', 'catalogSourceMeta', 'catalogDisplayFactor', 'catalogSourceTable', 'catalogScoreResults', 'catalogScoresBlock', 'artifactKindLabel', 'linkHost', 'catalogResourceLinks', 'linkProvider', 'catalogOrigin', 'catalogSourceName', 'documentSourceName', 'catalogSiblingsBlock', 'catalogDocumentsBlock', 'catalogDocumentBoard', 'modelCardLabelCounts', 'cardLabel'];
const render = new Function('document', 'getLang', `
${constant('I18N')}
${constant('CATALOG_SOURCE_META')}
${source.match(/const ARTIFACT_KEYED_SOURCES = .*;\nconst ARTIFACT_ORIGINS = .*;/)[0]}
const dateValue = value => Date.parse(value);
const catalogScoreChart = () => null;
const documentBoards = new WeakMap();
const state = {catalogDocuments: null};
const infoDisclosure = text => element('details', {text});
${functions.map(fn).join('\n')}
return {catalogScoreResults, catalogScoresBlock, catalogResourceLinks, catalogSiblingsBlock, catalogDocumentsBlock, catalogDocumentBoard, modelCardLabelCounts, cardLabel, state};
`)(document, () => language);
const all = (node, predicate) => [node, ...node.children.flatMap(child => all(child, predicate))].filter(predicate);
const rows = Array.from({length: 1100}, (_, i) => ({
  obs_id: `observation-${i}`, model_name: `Model ${i}`, value: i,
  reported_date: i % 2 ? '2026-09-01' : null, date_precision: 'model_announcement',
}));
rows[0] = {obs_id: 'zero', model_name: '<Model zero>', raw_value: 0, value: 0, reported_date: null, source_url: 'javascript:alert(1)'};
rows[1] = {obs_id: 'document', model_name: 'Same model', value: 42, reported_date: '2026-09-02', date_precision: 'document_publication', instrument: 'Variant A', protocol: 'no tools', source_url: 'https://example.org/report'};
rows[2] = {obs_id: 'variant', model_name: 'Same model', value: 43, reported_date: '2026-09-02', date_precision: 'document_publication', instrument: 'Variant B', protocol: 'with tools'};
const originalOrder = rows.map(row => row.obs_id);
const section = render.catalogScoreResults('model_reports', rows);
assert.equal(section.tag, 'details', 'raw scores are folded by default');
assert(!('open' in section.attrs));
assert.equal(section.children[0].tag, 'summary');
assert.equal(section.children[0].textContent, 'Reported benchmark scores · Model reports');
const items = all(section, node => node.tag === 'li');
assert.equal(items.length, rows.length, 'large histories never truncate observations');
for (const row of rows) assert(items.some(item => item.textContent.includes(row.model_name)));
const zero = items.find(item => item.textContent.includes('<Model zero>'));
assert.equal(all(zero, node => node.className === 'catalog-result-value')[0].textContent, '0');
assert(zero.textContent.includes('Date unknown'));
assert.equal(all(zero, node => node.tag === 'a').length, 0, 'unsafe URLs are not linked');
assert(items.some(item => item.textContent.includes('Variant A') && item.textContent.includes('no tools')));
assert(items.some(item => item.textContent.includes('Variant B') && item.textContent.includes('with tools')));
assert.deepEqual(rows.map(row => row.obs_id), originalOrder, 'rendering does not reorder source observations');
assert.equal(render.catalogScoreResults('llm_stats', []), null);
const separate = render.catalogScoresBlock({scores_by_source: {
  model_reports: {rows}, llm_stats: {rows: [{model_name: 'Registry-only model', value: 99}]},
}});
const sources = all(separate, node => node.className === 'catalog-source');
assert.equal(sources.length, 2);
assert.deepEqual(sources.map(node => all(node, item => item.tag === 'li').length).sort((a,b) => a-b), [1, 1100]);
assert.equal(sources.filter(node => node.textContent.includes('Registry-only model')).length, 1);
language = 'zh';
const chinese = render.catalogScoreResults('model_reports', rows);
assert.equal(all(chinese, node => node.tag === 'summary')[0].textContent, 'Benchmark 已报告成绩 · 模型报告');
for (const label of ['模型发布日期', '文档发布日期', '日期未知', '打开来源记录 ↗']) assert(chinese.textContent.includes(label), label);
for (const label of ['Reported benchmark scores', 'Model reports', 'model release date', 'Document publication date', 'Date unknown', 'Open source record']) assert(!chinese.textContent.includes(label), label);
language = 'en';
assert(render.catalogScoreResults('model_reports', rows).textContent.includes('Reported benchmark scores · Model reports'));
const resources = {artifacts: [
  {kind: 'repo', url: 'https://github.com/example/bench'},
  {kind: 'repo', url: ' https://github.com/example/bench '},
  {kind: 'repo', url: 'https://github.com/example/other'},
  {kind: 'dataset', url: 'https://huggingface.co/datasets/example/bench'},
  {kind: 'paper', url: 'ftp://example.org/paper'},
], provenance: {source_url: 'https://github.com/example/bench'}};
const input = JSON.stringify(resources);
const links = render.catalogResourceLinks(resources);
assert.equal(links.length, 3, 'repeat destinations fold, distinct resources remain');
assert.equal(new Set(links.map(link => link.label)).size, 3, 'different resources remain distinguishable');
assert(links.every(link => link.label && link.kind));
assert.equal(JSON.stringify(resources), input, 'rendering does not change source records');
assert.equal(render.catalogResourceLinks({provenance: {source_url: 'https://example.org/evidence'}})[0].label, 'Original evidence');
assert.deepEqual(render.catalogResourceLinks({provenance: {source_url: 'ftp://example.org/evidence'}}), []);
// A record the external index found is named after its own paper or repository
// wherever it is listed (#1661); every other source keeps its name.
const sourceNames = block => all(block, node => node.className === 'catalog-sibling-meta').map(node => node.textContent.split(' · ')[0]);
assert.deepEqual(sourceNames(render.catalogSiblingsBlock({siblings: [
  {slug: 'a', name: 'A', key: 'arxiv:2607.27189', source: 'claire_radar', relation: 'equivalent'},
  {slug: 'b', name: 'B', key: 'llm-stats:b', source: 'llm_stats', relation: 'equivalent'},
]})), ['arXiv', 'LLM Stats']);
// A relation reads the same here as on the static benchmark page, whose labels
// the Python test passes in (#1507).
for (const [relation, label] of Object.entries(JSON.parse(process.argv[2] || '{}'))) {
  const block = render.catalogSiblingsBlock({related: [{slug: 'a', name: 'A', key: 'llm-stats:a', source: 'llm_stats', relation}]});
  const [meta] = all(block, node => node.className === 'catalog-sibling-meta');
  assert.equal(meta.textContent.split(' · ')[1], label, relation);
}
// A document is named by its own link, even when the record is keyed by another.
assert.deepEqual(sourceNames(render.catalogDocumentsBlock({key: 'github:owner/bench', source: 'claire_radar', documents: [
  {title: 'Bench', source: 'claire_radar', source_url: 'https://github.com/owner/bench'},
  {title: 'Site', source: 'claire_radar', source_url: 'https://example.org/bench'},
  {title: 'Card', source: 'model_reports', source_url: 'https://example.org/card'},
]})), ['GitHub', 'example.org', 'Model reports']);
// The document registry groups and filters by the whole source, and prints each
// document under its own link's source.
render.state.catalogDocuments = {
  document_count: 2, organizations: {claire_radar: 1, 'Example Lab': 1},
  documents: [
    {id: 'found', title: 'Bench', source: 'claire_radar', source_url: 'https://arxiv.org/abs/2610.07423', benchmarks: []},
    {id: 'card', title: 'Model', source: 'model_reports', organization: 'Example Lab', source_url: 'https://example.org/card', benchmarks: []},
  ],
  entries: [{organizations: ['claire_radar', 'Example Lab'], document_count: 2, document_ids: ['found', 'card']}],
};
const board = render.catalogDocumentBoard();
const [found, card] = board.entries[0].adopters;
assert.deepEqual([found, card].map(item => render.cardLabel(item, render.modelCardLabelCounts(board))), ['arXiv · Bench', 'Example Lab · Model']);
assert(!Object.keys(board.organizations).includes('arXiv'));
for (const item of [found, card]) assert(board.organizations[item.organization] === 1 && board.entries[0].organizations.includes(item.organization));
console.log('Complete histories, undated zero scores, source partitions, run variants, safe links, and Chinese/English rendering passed.');
