// Issue #863: Today must explain partial candidates just like Saturation.
// Execute the production renderer and search helpers; stub only DOM creation.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { searchCatalog, searchCatalogMatches } from "../site/assets/catalog-search.js";

const source = readFileSync("site/assets/app.js", "utf8");
function fn(name) {
  const start = source.indexOf(`function ${name}(`);
  assert(start >= 0, name);
  return source.slice(start, source.indexOf("\n}\n", start) + 2);
}
const nodes = new Map();
const byId = (id) => {
  if (!nodes.has(id)) nodes.set(id, { hidden: false, textContent: "", children: [] });
  return nodes.get(id);
};
// The homepage reads the compact search index (#1305); the full catalog is
// used only once another view has loaded it.
const state = {
  q: "protein structure prediction",
  benchmarkIndex: null,
  benchmarkIndexLoaded: false,
  benchmarkSearchRecords: [],
  benchmarkSearchLoaded: true,
};
const names = ["searchBenchmarkIndex", "fullMatchSlugs", "partialMatchNote", "renderTodayBenchmarks"];
const render = new Function("state", "byId", "replaceChildren", "searchCatalog", "searchCatalogMatches", "benchmarkResultRow", "t", `
  ${source.match(/const BENCHMARK_SEARCH_LIMIT = .*;/)[0]}
  let benchmarkIndexRerenderQueued = true;
  let fullMatchCache = { records: null, query: "", slugs: new Set() };
  ${names.map(fn).join("\n")}
  return renderTodayBenchmarks;
`)(state, byId, (node, children) => { node.children = children; }, searchCatalog, searchCatalogMatches,
  (record) => record, (text, values = {}) => Object.entries(values).reduce(
    (result, [key, value]) => result.replaceAll(`{${key}}`, String(value)), text,
  ),
);
const record = (slug, name) => ({ slug, key: `test:${slug}`, name, source: "test" });
const full = record("full", "Protein structure prediction");
const partial = [record("protein", "Protein folding"), record("structure", "Structure analysis")];
const note = () => byId("today-benchmarks-note").textContent;

state.benchmarkSearchRecords = partial;
assert.equal(render(), 2);
assert.equal(byId("today-benchmarks").hidden, false);
assert.match(note(), /No benchmark matches every word; these share only some/);

state.benchmarkSearchRecords = [full, ...partial];
assert.equal(render(), 3);
assert.match(note(), /1 match every word · 2 share only some/);

state.benchmarkSearchRecords = [full];
assert.equal(render(), 1);
assert.doesNotMatch(note(), /share only some/);

// Counts describe all candidates, not only the first 50 rendered rows.
state.benchmarkSearchRecords = [full, ...Array.from({ length: 50 }, (_, i) => record(`p${i}`, `Protein ${i}`))];
assert.equal(render(), 51);
assert.equal(byId("today-benchmarks-results").children.length, 50);
assert.match(note(), /Showing 50 of 51 registry records/);
assert.match(note(), /1 match every word · 50 share only some/);

// A failed/pending catalog must not inherit the previous query's match note.
state.benchmarkSearchRecords = null;
assert.equal(render(), 0);
assert.equal(note(), "The benchmark catalog could not be loaded.");
state.benchmarkSearchRecords = [];
state.benchmarkSearchLoaded = false;
assert.equal(render(), "pending");
assert.equal(note(), "Still checking the benchmark registry…");
state.benchmarkSearchLoaded = true;
assert.equal(render(), 0);
assert.equal(byId("today-benchmarks").hidden, true);
state.q = "";
assert.equal(render(), 0);
assert.equal(byId("today-benchmarks").hidden, true);
assert.deepEqual(byId("today-benchmarks-results").children, []);
// A failed load that Refresh reset is requested again: the latch that stops
// one request per keystroke is released once the load settles.
{
  let requests = 0;
  const retryState = { q: "protein", benchmarkIndex: null, benchmarkIndexLoaded: false,
    benchmarkSearchRecords: null, benchmarkSearchLoaded: false };
  const retry = new Function("state", "byId", "replaceChildren", "searchCatalog", "searchCatalogMatches",
    "benchmarkResultRow", "t", "loadBenchmarkSearch", "renderToday", `
    ${source.match(/const BENCHMARK_SEARCH_LIMIT = .*;/)[0]}
    let benchmarkIndexRerenderQueued = false;
    let fullMatchCache = { records: null, query: "", slugs: new Set() };
    ${names.map(fn).join("\n")}
    return renderTodayBenchmarks;
  `)(retryState, byId, (node, children) => { node.children = children; }, searchCatalog, searchCatalogMatches,
    (record) => record, (text) => text, () => { requests += 1; return Promise.resolve(null); }, () => {});
  retry();
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(retryState.benchmarkSearchLoaded, true);
  // What refreshData does to a failed compact load.
  retryState.benchmarkSearchLoaded = false;
  retry();
  assert.equal(requests, 2);
}

// A full catalog another view loaded answers with the same records.
state.q = "protein structure prediction";
state.benchmarkSearchRecords = [];
state.benchmarkIndex = [full, ...partial];
state.benchmarkIndexLoaded = true;
assert.equal(render(), 3);
assert.match(note(), /1 match every word · 2 share only some/);

// Evidence badges (#1545): show every measured count, zero included, on searched
// homepage and Saturation rows, omit unknown ones, and never leak a bare impact score.
{
  const el = (tag, opts = {}, children = []) => ({
    tag,
    className: opts.className || "",
    text: opts.text || "",
    attrs: opts.attrs || {},
    children: children.filter(Boolean),
    addEventListener() {},
  });
  const flattenText = (node) =>
    [node?.text || "", ...(node?.children || []).map(flattenText)].filter(Boolean).join(" ");
  const metricLabel = (count, singular, plural) => `${count} ${count === 1 ? singular : plural}`;
  const richRecord = {
    slug: "finqa",
    name: "FinQA",
    source: "model_reports",
    score_count: 10,
    impact: 0.91,
    impact_counts: {
      lab_reports: 6,
      scored_models: 3,
      github_stars: 1402,
      hf_paper_upvotes: 88,
      hf_dataset_downloads: 0,
    },
  };
  const bareRecord = {
    slug: "bare",
    name: "Bare Bench",
    source: "claire_radar",
    impact: 0.5,
  };
  const rowState = {
    lfrontier: null, benchmarkQuery: "finqa", benchmarkModel: "", benchmarkIndex: [richRecord, bareRecord],
  };
  const harness = new Function(
    "state",
    "element",
    "metricLabel",
    "catalogSourceName",
    "recordSourceLabel",
    "benchmarkDateLabel",
    "formatDate",
    "matchesScoreCutoff",
    "foldName",
    "latestMatchingModel",
    "openSaturation",
    "t",
    `
    ${fn("formatEvidenceCount")}
    ${fn("benchmarkEvidenceBadges")}
    ${fn("benchmarkResultRow")}
    ${fn("scoreBrowseResultRow")}
    return { benchmarkResultRow, scoreBrowseResultRow };
  `,
  )(
    rowState,
    el,
    metricLabel,
    (r) => r.source,
    (r) => r.source,
    () => "Released",
    (d) => d,
    () => true,
    (v) => String(v || "").toLowerCase(),
    () => null,
    () => {},
    (text) => text,
  );

  const badgesOf = (row) => row.children.find((child) => child.className === "benchmark-result-badges");
  for (const renderRow of [
    (rec) => harness.benchmarkResultRow(rec, { inert: true }),
    (rec) =>
      harness.scoreBrowseResultRow({
        id: rec.slug,
        name: rec.name,
        source: rec.source,
        record: rec,
        date: null,
        summary: { numeric_count: rec.score_count || 0 },
      }).children[0],
  ]) {
    const rich = renderRow(richRecord);
    const badgeBox = badgesOf(rich);
    assert(badgeBox, "expected evidence badges on record with disclosed counts");
    assert.equal(badgeBox.children.length, Object.keys(richRecord.impact_counts).length);
    assert(badgeBox.children.some((child) => /(^|\D)0(\D|$)/.test(child.text)), "a measured zero is shown");
    const rendered = flattenText(rich);
    assert(!rendered.includes("0.91"), "bare impact float must not appear on result row");

    const bare = renderRow(bareRecord);
    assert.equal(badgesOf(bare), undefined);
    assert(!flattenText(bare).includes("0.5"));
  }
  // Without a query the Saturation list keeps the rows its static seed has.
  rowState.benchmarkQuery = "";
  const browsed = harness.scoreBrowseResultRow({
    id: richRecord.slug, name: richRecord.name, record: richRecord, summary: {},
  });
  assert.equal(badgesOf(browsed.children[0]), undefined);
}
console.log("Today search distinguishes full and partial candidates without changing ranking.");
