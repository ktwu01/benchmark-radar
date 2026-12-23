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
const orderNotes = new Map();
const renderSearchOrderNote = (id, shown) => orderNotes.set(id, shown);
const state = {
  q: "protein structure prediction",
  benchmarkIndex: null,
  benchmarkIndexLoaded: false,
  benchmarkSearchRecords: [],
  benchmarkSearchLoaded: true,
};
const names = ["searchBenchmarkIndex", "fullMatchSlugs", "partialMatchNote", "renderTodayBenchmarks"];
const render = new Function("state", "byId", "replaceChildren", "searchCatalog", "searchCatalogMatches", "benchmarkResultRow", "t", "renderSearchOrderNote", `
  ${source.match(/const BENCHMARK_SEARCH_LIMIT = .*;/)[0]}
  let benchmarkIndexRerenderQueued = true;
  let fullMatchCache = { records: null, query: "", slugs: new Set() };
  ${names.map(fn).join("\n")}
  return renderTodayBenchmarks;
`)(state, byId, (node, children) => { node.children = children; }, searchCatalog, searchCatalogMatches,
  (record) => record, (text, values = {}) => Object.entries(values).reduce(
    (result, [key, value]) => result.replaceAll(`{${key}}`, String(value)), text,
  ), renderSearchOrderNote,
);
const record = (slug, name) => ({ slug, key: `test:${slug}`, name, source: "test" });
const full = record("full", "Protein structure prediction");
const partial = [record("protein", "Protein folding"), record("structure", "Structure analysis")];
const note = () => byId("today-benchmarks-note").textContent;

state.benchmarkSearchRecords = partial;
assert.equal(render(), 2);
assert.equal(byId("today-benchmarks").hidden, false);
assert.match(note(), /No benchmark matches every word; these share only some/);
assert.equal(orderNotes.get("today-benchmarks-order"), true);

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
assert.equal(orderNotes.get("today-benchmarks-order"), false, "nothing is listed, so no order to explain");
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
    "benchmarkResultRow", "t", "loadBenchmarkSearch", "renderToday", "renderSearchOrderNote", `
    ${source.match(/const BENCHMARK_SEARCH_LIMIT = .*;/)[0]}
    let benchmarkIndexRerenderQueued = false;
    let fullMatchCache = { records: null, query: "", slugs: new Set() };
    ${names.map(fn).join("\n")}
    return renderTodayBenchmarks;
  `)(retryState, byId, (node, children) => { node.children = children; }, searchCatalog, searchCatalogMatches,
    (record) => record, (text) => text, () => { requests += 1; return Promise.resolve(null); }, () => {}, () => {});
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
      collected_by: "2026-10-11",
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
    (text, values = {}) => text.replace("{date}", values.date),
  );

  const badgesOf = (row) => row.children.find((child) => child.className === "benchmark-result-badges");
  // The count each badge prints, without fixing the words around it.
  const countsOf = (row) => badgesOf(row).children
    .filter((child) => child.className === "benchmark-evidence-badge")
    .map((child) => child.text.match(/\d[\d.,]*[kM]?/)[0]);
  const dateOf = (row) => badgesOf(row).children.find((child) => child.className === "benchmark-evidence-date");
  const printed = {
    lab_reports: "6", scored_models: "3", github_stars: "1.4k", hf_paper_upvotes: "88", hf_dataset_downloads: "0",
  };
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
    assert(badgesOf(rich), "expected evidence badges on record with disclosed counts");
    assert.deepEqual(countsOf(rich).sort(), Object.values(printed).sort());
    // One signal at a time: each prints its own count, a measured zero included.
    for (const [signal, count] of Object.entries(printed)) {
      const counts = { [signal]: richRecord.impact_counts[signal], collected_by: "2026-10-11" };
      rowState.benchmarkIndex = [{ ...richRecord, impact_counts: counts }];
      const row = renderRow(rowState.benchmarkIndex[0]);
      assert.deepEqual(countsOf(row), [count], signal);
      // Radar's own counts have no reading date; the GitHub and HF ones do.
      const observed = !["lab_reports", "scored_models"].includes(signal);
      assert.equal(Boolean(dateOf(row)), observed, signal);
      if (observed) assert.match(dateOf(row).text, /2026-10-11/);
    }
    rowState.benchmarkIndex = [richRecord, bareRecord];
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
// Saturation explains the search order only while the list is in it: a model
// filter lists the newest reported scores first (#1545).
{
  const listState = {
    data: {}, benchmarkIndex: [], benchmarkIndexLoaded: true, benchmarkVisibleLimit: 10,
    benchmarkQuery: "finance", benchmarkModel: "",
  };
  const renderList = new Function("state", "byId", "saturationRows", "scoreBrowseResultRow", "replaceChildren",
    "partialMatchNote", "renderSearchOrderNote", "t", `${fn("renderBenchmarkSearch")}\nreturn renderBenchmarkSearch;`)(
    listState, byId, () => [{ id: "finqa" }], (row) => row, () => {}, () => "", renderSearchOrderNote, (text) => text,
  );
  const explained = () => { renderList(); return orderNotes.get("benchmark-search-order"); };
  assert.equal(explained(), true);
  listState.benchmarkModel = "GPT";
  assert.equal(explained(), false);
  Object.assign(listState, { benchmarkQuery: "", benchmarkModel: "" });
  assert.equal(explained(), false);
}
console.log("Today search distinguishes full and partial candidates without changing ranking.");
