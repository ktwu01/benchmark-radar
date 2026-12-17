// Merge-gate harness for #1608: proves every browser route works with
// /data/radar.json unavailable (HTTP 404), covering:
// - missing/mismatched Today window failure + retry without archive fallback
// - gzipped per-day historical payload load, failure preserving URL, and Refresh retry
// - gzipped Explore graph payload with AUTHORED_BY permalink edges vs canvas-only
//   edges in exact source order, without mutating state.data.corpus or wiping searchData
// - Explore "View matching observations ->" handoff running Today's loader
// - Refresh after visiting Explore never requesting /data/radar.json
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const here = dirname(fileURLToPath(import.meta.url));
const source = readFileSync(join(here, "..", "site", "assets", "app.js"), "utf8");

class StubNode {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.attributes = {};
    this.dataset = {};
    this._text = "";
    this.hidden = false;
    this.open = false;
    this.value = "";
    this.listeners = new Map();
    this.style = {};
    this.classList = { toggle: () => {}, add: () => {}, remove: () => {} };
  }
  set textContent(v) {
    this._text = String(v);
    this.children = [];
  }
  get textContent() {
    return this.children.length ? this.children.map((c) => c.textContent).join("") : this._text;
  }
  setAttribute(k, v) {
    this.attributes[k] = String(v);
  }
  getAttribute(k) {
    return this.attributes[k] ?? null;
  }
  removeAttribute(k) {
    delete this.attributes[k];
  }
  append(...items) {
    for (const item of items) if (item) this.children.push(item);
  }
  appendChild(item) {
    this.append(item);
    return item;
  }
  replaceChildren(...items) {
    this.children = items.filter(Boolean);
  }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }
  async dispatch(type, event = {}) {
    for (const fn of this.listeners.get(type) || []) await fn(event);
  }
  querySelectorAll() {
    return [];
  }
  querySelector() {
    return null;
  }
  matches() {
    return false;
  }
}

const registry = new Map();
const getNode = (id) => {
  if (!registry.has(id)) registry.set(id, new StubNode("div"));
  return registry.get(id);
};

globalThis.document = {
  documentElement: new StubNode("html"),
  title: "",
  createElement: (tag) => new StubNode(tag),
  createElementNS: (_ns, tag) => new StubNode(tag),
  createTextNode: (v) => ({ tag: "#text", textContent: String(v) }),
  getElementById: getNode,
  addEventListener: () => {},
  querySelectorAll: () => [],
  querySelector: () => null,
};
let locationAssignCalls = 0;
globalThis.window = {
  addEventListener: () => {},
  scrollTo: () => {},
  history: {
    pushState: (_s, _t, url) => {
      const parsed = new URL(url, "https://benchmark-radar.org");
      window.location.pathname = parsed.pathname;
      window.location.search = parsed.search;
    },
    replaceState: (_s, _t, url) => {
      const parsed = new URL(url, "https://benchmark-radar.org");
      window.location.pathname = parsed.pathname;
      window.location.search = parsed.search;
    },
  },
  location: {
    pathname: "/",
    search: "",
    hash: "",
    href: "https://benchmark-radar.org/",
    assign: () => {
      locationAssignCalls += 1;
    },
  },
};
globalThis.byId = getNode;

const fetchedPaths = [];
let failWindow = false;
let failDay = false;
let failGraph = false;
let currentRev = "rev-1";
let holdDayRev1 = null;
let holdPopStateFail = null;

const dayPayload = (date, rev) => ({
  schema_version: 2,
  generated_at: "2026-09-05T06:00:00Z",
  payload_revision: rev,
  date,
  day: {
    date,
    generated_at: `${date}T06:00:00Z`,
    evidence_items: [
      {
        source: "arXiv",
        source_id: `paper-${date}`,
        title: `Historical Bench ${date}`,
        url: `https://arxiv.org/abs/${date}`,
        summary: "Summary",
        categories: ["reasoning"],
        event_kind: "released",
        total_score: 72,
      },
    ],
    attention: { observations: [] },
    selection: { recommendation_score: 50, minimum_score: 20 },
    ingest_health: [],
    producer_health: [],
    coverage_gaps: [],
    required_coverage_gaps: [],
    source_counts: { arXiv: 1 },
    contributing_source_counts: { arXiv: 1 },
    category_counts: { reasoning: 1 },
    event_kind_counts: { released: 1 },
  },
});

const graphPayload = (rev) => ({
  schema_version: 2,
  generated_at: "2026-09-05T06:00:00Z",
  payload_revision: rev,
  corpus: {
    schema_version: 1,
    entity_count: 5,
    edge_count: 4,
    observation_count: 2,
    entities: [
      {
        id: "artifact:a1",
        type: "artifact",
        label: "Bench One",
        url: "https://example.org/b1",
        first_seen_at: "2026-09-01T00:00:00Z",
        last_seen_at: "2026-09-05T00:00:00Z",
        observation_count: 3,
        latest_score: 80,
        seen_day_count: 4,
      },
      { id: "topic:reasoning", type: "topic", label: "Reasoning", seen_day_count: 4 },
      { id: "org:lab", type: "organization", label: "Example Lab", seen_day_count: 4 },
      { id: "source:arxiv", type: "source", label: "arXiv", seen_day_count: 4 },
      { id: "person:alice", type: "person", label: "Alice Author", seen_day_count: 2 },
    ],
    edges: [
      { source: "artifact:a1", target: "person:alice", type: "AUTHORED_BY" },
      { source: "artifact:a1", target: "topic:reasoning", type: "HAS_TOPIC" },
      { source: "artifact:a1", target: "org:lab", type: "RELEASED_BY" },
      { source: "artifact:a1", target: "source:arxiv", type: "FOUND_VIA" },
    ],
  },
});

const bootstrapPayload = (rev) => ({
  schema_version: 2,
  bootstrap: true,
  generated_at: "2026-09-05T06:00:00Z",
  payload_revision: rev,
  latest_date: "2026-09-05",
  snapshot_count: 2,
  days: [dayPayload("2026-09-05", rev).day],
  facets: {
    dates: ["2026-08-20", "2026-09-05"],
    kinds: ["evidence", "attention"],
    categories: ["reasoning"],
    sources: ["arXiv"],
    organizations: [],
    event_kinds: ["released"],
  },
  corpus: {
    aggregates: {
      entity_types: { artifact: 1, organization: 1, person: 1, source: 1, topic: 1 },
      topics: [{ topic: "reasoning", entity_count: 1, source_breadth: 1, velocity: 0 }],
      observed_window_days: 7,
    },
  },
});

const gzResponse = (obj) => {
  const buf = gzipSync(Buffer.from(JSON.stringify(obj), "utf8"));
  return {
    ok: true,
    status: 200,
    arrayBuffer: async () => buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength),
  };
};

globalThis.fetch = async (path) => {
  fetchedPaths.push(path);
  if (path.startsWith("/data/radar.json")) {
    return { ok: false, status: 404, json: async () => { throw new Error("404"); } };
  }
  if (path === "/data/radar-bootstrap.json") {
    return { ok: true, status: 200, json: async () => bootstrapPayload(currentRev) };
  }
  if (path.startsWith("/data/radar-window-30d.json")) {
    if (failWindow) return { ok: false, status: 500 };
    return {
      ok: true,
      status: 200,
      json: async () => ({
        schema_version: 2,
        generated_at: "2026-09-05T06:00:00Z",
        payload_revision: currentRev,
        latest_date: "2026-09-05",
        days: [dayPayload("2026-08-20", currentRev).day, dayPayload("2026-09-05", currentRev).day],
      }),
    };
  }
  if (path.startsWith("/data/days/")) {
    const match = path.match(/^\/data\/days\/(\d{4}-\d{2}-\d{2})\.json\.gz(?:\?v=([^&]+))?/);
    const reqDate = match[1];
    const reqRev = match[2] || currentRev;
    if (holdDayRev1 && reqRev === "rev-1") {
      return new Promise((resolve) => {
        holdDayRev1 = () => resolve(gzResponse(dayPayload(reqDate, "rev-1")));
      });
    }
    if (holdPopStateFail && reqDate === "2026-08-20") {
      return new Promise((resolve) => {
        holdPopStateFail = () => resolve({ ok: false, status: 503 });
      });
    }
    if (failDay) return { ok: false, status: 503 };
    return gzResponse(dayPayload(reqDate, reqRev));
  }
  if (path.startsWith("/data/radar-graph.json.gz")) {
    if (failGraph) return { ok: false, status: 503 };
    return gzResponse(graphPayload(currentRev));
  }
  if (path.startsWith("/data/radar-search.json")) {
    return {
      ok: true,
      status: 200,
      json: async () => ({
        schema_version: 2,
        generated_at: "2026-09-05T06:00:00Z",
        payload_revision: currentRev,
        row_count: 0,
        base: "search/test",
        row_shard_size: 32,
        gram_shards: 4096,
        columns: {},
        shared_records: [],
      }),
    };
  }
  throw new Error(`Unexpected fetch: ${path}`);
};

globalThis.localStorage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
globalThis.matchMedia = () => ({ matches: false, addEventListener: () => {} });

const end = source.indexOf("\ninitialize();");
const stripped = source
  .slice(0, end)
  .replace(/^import [\s\S]*?from\s+"[^"]+";\s*$/gm, "");
const runnable = `
const starPrompt = () => null;
const enableNearestTouchTargets = () => {};
const briefingCaption = () => "";
const radarCaption = () => "";
const summaryCaption = () => "";
const searchCatalog = () => [];
const searchCatalogMatches = () => [];
const SKYLINE_DOMAINS = [];
const SKYLINE_START_DATE = "2024-01-01";
${stripped}
globalThis.__routes = {
  state,
  applyDashboardData,
  ensureDataForState,
  ensureWindowData,
  ensureDayData,
  ensureGraphData,
  ensureSearchData,
  refreshData,
  renderToday,
  renderTrendMap,
  dailySnapshot,
  observationDays,
  freshDayData,
  freshGraphData,
  freshWindowData,
  freshSearchData,
  stateNeedsDayData,
  stateNeedsTrendsData,
  onPopState,
  bindEvents,
  initialize,
};`;
new Function(runnable)();
const R = globalThis.__routes;

R.applyDashboardData(bootstrapPayload(currentRev), 1);

// 1. Missing/failed Today window must NOT fall back to /data/radar.json, and recovers on retry.
R.state.view = "today";
R.state.todayDate = "30d";
failWindow = true;
await assert.rejects(() => R.ensureWindowData(), /HTTP 500/);
failWindow = false;
await R.ensureWindowData();
assert.equal(R.observationDays().length, 2);

// 2. Historical single-day payload: failure preserves requested date, gzipped load succeeds,
// and Refresh reloads with the new revision without touching /data/radar.json.
R.state.todayDate = "2026-08-20";
failDay = true;
await assert.rejects(() => R.ensureDayData("2026-08-20"), /HTTP 503/);
assert.equal(R.state.todayDate, "2026-08-20");
failDay = false;
await R.ensureDayData("2026-08-20");
assert.equal(R.dailySnapshot("2026-08-20").evidence_items[0].source_id, "paper-2026-08-20");
assert.equal(R.observationDays().length, 1);

// 3. All dates search index stays intact after loading Explore graph.
R.state.todayDate = "all";
await R.ensureSearchData();
assert.ok(R.state.searchData, "search index loaded");

// 4. Explore graph: failure + Refresh retry; gzipped load keeps state.data.corpus clean,
// keeps state.searchData intact, preserves AUTHORED_BY on ?entity= permalinks while
// restricting canvas click neighbors to HAS_TOPIC / RELEASED_BY / FOUND_VIA in order.
R.state.view = "map";
R.state.entity = "artifact:a1";
failGraph = true;
await assert.rejects(() => R.ensureGraphData(), /HTTP 503/);
failGraph = false;
await R.refreshData();
assert.ok(R.freshGraphData(), "graph recovered via Refresh");
assert.equal(R.state.data.corpus.entities, undefined, "graph never mutates state.data.corpus");
assert.ok(R.state.searchData, "Explore graph never discards All dates searchData");

const graph = R.freshGraphData();
assert.deepEqual(
  graph.allRelatedById.get("artifact:a1").map((e) => e.id),
  ["person:alice", "topic:reasoning", "org:lab", "source:arxiv"],
  "permalink lookup preserves all incident edges including AUTHORED_BY in source order",
);
assert.deepEqual(
  graph.canvasRelatedById.get("artifact:a1").map((e) => e.id),
  ["topic:reasoning", "org:lab", "source:arxiv"],
  "canvas click neighbors use only HAS_TOPIC, RELEASED_BY, FOUND_VIA in source order",
);

R.renderTrendMap();
const detailText = getNode("map-detail").textContent;
assert.ok(detailText.includes("Alice Author"), "permalink detail shows AUTHORED_BY neighbor");
assert.ok(detailText.includes("4"), "detail renders scalar seen_day_count");

// 5. Explore "View matching observations ->" button runs Today's loader before rendering.
const viewBtn = getNode("map-detail").children.find((c) => c.className?.includes("map-view-results"));
assert.ok(viewBtn, "View matching observations button exists");
R.state.todayDate = "2026-08-20";
R.state.dayData = {};
await viewBtn.dispatch("click");
assert.equal(R.state.view, "today");
assert.ok(R.freshDayData("2026-08-20"), "Today handoff fetched per-day payload before rendering");

// 6. Revision change invalidates cached day, window, search, and graph on Refresh
// even with identical generated_at (Codex P2 #2).
currentRev = "rev-2";
R.state.view = "today";
R.state.todayDate = "2026-08-20";
await R.refreshData();
assert.equal(R.freshDayData("2026-08-20").payload_revision, "rev-2");
assert.equal(R.freshGraphData(), null, "stale graph invalidated on revision change");
assert.equal(R.freshWindowData("30d"), null, "stale window invalidated on revision change");
assert.equal(R.freshSearchData(), null, "stale search invalidated on revision change");

// 7. Late rev-1 day response settling AFTER rev-2 data is cached must NOT evict rev-2 (Codex P2 #1).
currentRev = "rev-1";
R.applyDashboardData(bootstrapPayload("rev-1"), 2);
R.state.dayData = {};
holdDayRev1 = true;
const slowRev1 = R.ensureDayData("2026-08-20");
currentRev = "rev-2";
R.applyDashboardData(bootstrapPayload("rev-2"), 3);
await R.ensureDayData("2026-08-20");
assert.equal(R.freshDayData("2026-08-20").payload_revision, "rev-2");
holdDayRev1();
await slowRev1;
holdDayRev1 = null;
assert.equal(R.freshDayData("2026-08-20").payload_revision, "rev-2", "late rev-1 did not evict rev-2");

// 8. Newer Trends payload advancing latest_date without evidence_items causes Latest Today
// to fetch its per-day payload instead of rendering zero evidence (Codex P2 #3).
currentRev = "rev-3";
R.applyDashboardData({
  schema_version: 2,
  bootstrap: false,
  generated_at: "2026-09-06T06:00:00Z",
  payload_revision: "rev-3",
  latest_date: "2026-09-06",
  days: [
    { date: "2026-08-20", evidence_count: 1, required_coverage_gaps: [] },
    { date: "2026-09-05", evidence_count: 1, required_coverage_gaps: [] },
    { date: "2026-09-06", evidence_count: 1, required_coverage_gaps: [] },
  ],
  facets: {
    dates: ["2026-08-20", "2026-09-05", "2026-09-06"],
    kinds: ["evidence", "attention"],
    categories: ["reasoning"],
    sources: ["arXiv"],
    organizations: [],
    event_kinds: ["released"],
  },
  corpus: { aggregates: {} },
}, 3);
R.state.view = "today";
R.state.todayDate = "2026-09-06";
assert.equal(R.stateNeedsDayData(), true, "new Trends latest_date without evidence_items triggers day load");
await R.ensureDataForState();
assert.equal(R.dailySnapshot("2026-09-06").evidence_items[0].source_id, "paper-2026-09-06");

// 9. Explore graph failure renders an inline Retry button right inside #map-canvas (Codex P2 #4).
R.state.view = "map";
R.state.entity = "";
R.state.graphData = null;
const explorer = getNode("relationship-explorer");
explorer.open = false;
R.renderTrendMap();
const waitForGraph = async () => {
  await Promise.allSettled([R.state.graphPromise].filter(Boolean));
  // Flush the chained .then/.catch in loadExploreGraph() after ensureGraphData settles.
  await Promise.resolve();
  await Promise.resolve();
};
failGraph = true;
explorer.open = true;
await explorer.dispatch("toggle");
await waitForGraph();
const retryBtn = getNode("map-canvas").children.find((c) => c.tag === "button");
assert.ok(retryBtn, "Explore failure renders an inline Retry button");
failGraph = false;
await retryBtn.dispatch("click");
await waitForGraph();
assert.ok(R.freshGraphData(), "Explore inline Retry recovers graph");

// 10. Superseded Back onPopState failure must NOT reload a newer Forward destination (Codex P2 #5).
R.state.dayData = {};
holdPopStateFail = true;
window.location.pathname = "/";
window.location.search = "?date=2026-08-20";
const backPromise = R.onPopState();
window.location.search = "";
const forwardPromise = R.onPopState();
await forwardPromise;
holdPopStateFail();
await backPromise;
holdPopStateFail = null;
assert.equal(locationAssignCalls, 0, "superseded Back failure must not call location.assign()");

// 11. Refresh advancing build revision resets trendsDataLoaded so Trends reloads full history (Codex R4 #1).
currentRev = "rev-4";
R.applyDashboardData({
  ...bootstrapPayload("rev-4"),
  bootstrap: false,
  days: [
    { date: "2026-08-20", evidence_count: 1, required_coverage_gaps: [] },
    { date: "2026-09-05", evidence_count: 1, required_coverage_gaps: [] },
  ],
}, 3);
assert.equal(R.state.trendsDataLoaded, true);
currentRev = "rev-5";
R.state.view = "today";
R.state.todayDate = "2026-09-05";
await R.refreshData();
assert.equal(R.state.trendsDataLoaded, false, "revision change resets trendsDataLoaded");
R.state.view = "trends";
assert.equal(R.stateNeedsTrendsData(), true, "Trends will fetch rev-5 history");

// 12. Late date-picker failure from rev-5 must NOT clear results from a successful Refresh to rev-6 (Codex R4 #2).
R.bindEvents();
R.state.view = "today";
R.state.todayDate = "2026-09-05";
R.state.windowData = {};
let releasePickerFail = null;
const origFetch = globalThis.fetch;
globalThis.fetch = async (path, opts) => {
  if (path.startsWith("/data/radar-window-30d.json?v=rev-5")) {
    fetchedPaths.push(path);
    return new Promise((resolve) => {
      releasePickerFail = () => resolve({ ok: false, status: 503 });
    });
  }
  return origFetch(path, opts);
};
const picker = getNode("today-date");
picker.value = "30d";
const pickerPromise = picker.dispatch("change", { target: picker });
currentRev = "rev-6";
await R.refreshData();
const rowsBeforeLateFail = getNode("today-list").children.length;
assert.ok(rowsBeforeLateFail > 0, "Refresh rendered rev-6 30d rows");
releasePickerFail();
await pickerPromise;
globalThis.fetch = origFetch;
assert.equal(getNode("today-list").children.length, rowsBeforeLateFail, "late picker failure must not erase rev-6 rows");
assert.equal(getNode("today-load-error").hidden, true, "late picker failure must not show error");

// 13. Direct /explore/?entity=... permalink failing graph load in initialize() binds disclosure + inline Retry (Codex R4 #3).
const mapView = getNode("map-view");
mapView.id = "map-view";
mapView.querySelector = () => new StubNode("div");
const origQSA = document.querySelectorAll;
document.querySelectorAll = (sel) => (sel === ".view" ? [mapView] : []);
getNode("error-state").parentElement = { prepend: () => {} };
const freshExplorer = getNode("relationship-explorer");
freshExplorer.dataset = {};
freshExplorer.listeners = new Map();
freshExplorer.open = false;
R.state.graphData = null;
R.state.graphPromise = null;
window.location.pathname = "/explore/";
window.location.search = "?entity=artifact%3Aa1";
failGraph = true;
await R.initialize();
assert.ok(freshExplorer.listeners.has("toggle"), "direct Explore failure still binds disclosure");
const directRetry = getNode("map-canvas").children.find((c) => c.tag === "button");
assert.ok(directRetry, "direct Explore failure shows inline Retry button");
failGraph = false;
await directRetry.dispatch("click");
await waitForGraph();
assert.ok(R.freshGraphData(), "direct Explore inline Retry recovers graph");
assert.equal(getNode("error-state").hidden, true, "error banner clears once direct Retry succeeds");
document.querySelectorAll = origQSA;

// Merge-gate invariant: /data/radar.json was NEVER requested anywhere.
assert.deepEqual(
  fetchedPaths.filter((p) => p.startsWith("/data/radar.json")),
  [],
  `Monolithic archive must never be fetched; saw ${JSON.stringify(fetchedPaths)}`,
);
console.log("All browser routes passed with /data/radar.json unavailable:", fetchedPaths.length, "requests");
