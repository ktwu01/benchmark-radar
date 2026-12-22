// Regression checks for #953 interaction responsiveness optimizations:
// verify memoization invalidation, closed-drawer select deferral, and
// formatter caching without changing ordering, filtering, or formatted values.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const source = readFileSync("site/assets/app.js", "utf8");

function extractFn(name) {
  const start = source.indexOf(`function ${name}(`);
  assert(start >= 0, `missing function ${name}`);
  return source.slice(start, source.indexOf("\n}\n", start) + 2);
}

// 1. formatDate and railDate cache formatters per locale/options without
//    returning stale output across language switches.
{
  let currentLang = "en";
  const fns = new Function(
    "getLang",
    "t",
    `${extractFn("formatDate")}\n${extractFn("railDate")}\nreturn { formatDate, railDate };`,
  )(() => currentLang, (k) => k);

  const enLong1 = fns.formatDate("2026-12-20");
  const enLong2 = fns.formatDate("2026-12-20");
  assert.equal(enLong1, enLong2);
  assert.equal(fns.formatDate._formatters.size, 1);

  const enMed = fns.formatDate("2026-12-20", { dateStyle: "medium" });
  assert.notEqual(enMed, "");
  assert.equal(fns.formatDate._formatters.size, 2);

  currentLang = "zh";
  const zhLong = fns.formatDate("2026-12-20");
  assert.notEqual(zhLong, enLong1);
  assert.equal(fns.formatDate._formatters.size, 3);

  const zhRail = fns.railDate("2026-12-20T05:00:00Z");
  currentLang = "en";
  const enRail = fns.railDate("2026-12-20T05:00:00Z");
  assert.notEqual(zhRail, enRail);
  assert.equal(fns.railDate._formatters.size, 2);
}

// 2. filteredObservations preserves exact ordering, returns defensive copies,
//    and invalidates cleanly across sort, filter, query, and source changes.
{
  const state = {
    todayDate: "all",
    todaySort: "attention",
    q: "",
    source: "",
    kind: "",
    category: "",
    organization: "",
    event: "",
    data: { latest_date: "2026-12-20", facets: { dates: ["2026-12-20"] } },
  };
  let observations = [
    {
      snapshot_date: "2026-12-20",
      observation_kind: "evidence",
      source: "GitHub",
      source_id: "r1",
      title: "Alpha Bench",
      summary: "finance benchmark",
      categories: ["finance"],
      event_kind: "released",
      metrics: { stars: 50 },
      published_at: "2026-12-20T01:00:00Z",
    },
    {
      snapshot_date: "2026-12-20",
      observation_kind: "evidence",
      source: "GitHub",
      source_id: "r2",
      title: "Beta Bench",
      summary: "coding benchmark",
      categories: ["coding"],
      event_kind: "released",
      metrics: { stars: 200 },
      published_at: "2026-12-19T01:00:00Z",
    },
    {
      snapshot_date: "2026-12-20",
      observation_kind: "evidence",
      source: "GitHub Release",
      parser_version: "github-releases/4",
      source_id: "r3",
      title: "Release Tag",
      summary: "finance release",
      categories: ["finance"],
      event_kind: "updated",
      metrics: { stars: 50000, downloads: 15 },
      published_at: "2026-12-20T12:00:00Z",
    },
  ];
  const names = [
    "todayDateRange",
    "todayIsMultiDate",
    "payloadRevision",
    "payloadMatchesBuild",
    "freshSearchData",
    "searchIndexActive",
    "observationRecordKey",
    "latestObservationsByRecord",
    "observationAttention",
    "eventTimestamp",
    "isRelease",
    "filteredObservations",
  ];
  const api = new Function(
    "state",
    "allObservations",
    `${source.match(/const TODAY_WINDOWS = .*;/)[0]}\n${names.map(extractFn).join("\n")}\nreturn { ${names.join(",")} };`,
  )(state, () => observations);

  assert.equal(api.observationAttention(observations[2]), 15);
  const first = api.filteredObservations();
  assert.deepEqual(first.map((r) => r.source_id), ["r2", "r1", "r3"]);
  // Mutating the returned array must not corrupt the cached order.
  first.reverse();
  assert.deepEqual(api.filteredObservations().map((r) => r.source_id), ["r2", "r1", "r3"]);

  state.todaySort = "newest";
  assert.deepEqual(api.filteredObservations().map((r) => r.source_id), ["r3", "r1", "r2"]);

  state.category = "finance";
  assert.deepEqual(api.filteredObservations().map((r) => r.source_id), ["r3", "r1"]);

  state.category = "";
  state.todaySort = "attention";
  observations = observations.slice(0, 2);
  assert.deepEqual(api.filteredObservations().map((r) => r.source_id), ["r2", "r1"]);
}

// 3. syncFilters keeps closed-drawer <select> option counts minimal while
//    preserving active values, and populates full facets once opened.
{
  const makeSelect = () => {
    const el = {
      options: [],
      _value: "",
      get value() {
        return this._value;
      },
      set value(next) {
        if (this.options.some((opt) => opt.value === next)) {
          this._value = next;
        } else if (this.options.length) {
          this._value = this.options[0].value;
        } else {
          this._value = "";
        }
      },
    };
    return el;
  };
  const drawer = { hidden: true };
  const elements = {
    "filters-drawer": drawer,
    "kind-filter": makeSelect(),
    "category-filter": makeSelect(),
    "source-filter": makeSelect(),
    "organization-filter": makeSelect(),
    "event-filter": makeSelect(),
    "search-filter": { value: "" },
  };
  const state = {
    q: "finance",
    kind: "",
    category: "",
    source: "",
    organization: "OrgB",
    event: "",
    data: { facets: { kinds: ["evidence", "attention"] } },
  };
  const observations = [
    { categories: ["finance"], source: "arXiv", organizations: ["OrgA", "OrgB"], event_kind: "released" },
    { categories: ["coding"], source: "GitHub", organizations: ["OrgC", "OrgD", "OrgE"], event_kind: "updated" },
  ];
  let allObsCalls = 0;
  const replaceChildren = (target, nodes) => {
    target.options = nodes;
    const selected = nodes.find((n) => n.selected);
    target._value = selected ? selected.value : (nodes[0]?.value ?? "");
  };
  const option = (value, label, selected = false) => ({ value, label, selected });
  const api = new Function(
    "state",
    "byId",
    "allObservations",
    "replaceChildren",
    "option",
    "PLACEHOLDER_CATEGORIES",
    `${extractFn("populateSelect")}\n${extractFn("syncFilters")}\nreturn { syncFilters };`,
  )(
    state,
    (id) => elements[id],
    () => {
      allObsCalls += 1;
      return observations;
    },
    replaceChildren,
    option,
    new Set(["other", "uncategorized"]),
  );

  // Closed drawer: never scans observations or inserts all organizations,
  // yet preserves active organization value so filter reads remain exact.
  api.syncFilters();
  assert.equal(allObsCalls, 0);
  assert.equal(elements["organization-filter"].options.length, 2);
  assert.equal(elements["organization-filter"].value, "OrgB");
  assert.equal(elements["search-filter"].value, "finance");

  // Open drawer: populates full facet lists and retains selection.
  drawer.hidden = false;
  api.syncFilters();
  assert.equal(allObsCalls, 1);
  assert.equal(elements["organization-filter"].options.length, 6);
  assert.equal(elements["organization-filter"].value, "OrgB");
  assert.equal(elements["category-filter"].options.length, 3);
  assert.equal(elements["source-filter"].options.length, 3);

  // Repeated sync while open with same observations skips DOM rebuild.
  const prevOrgOptions = elements["organization-filter"].options;
  api.syncFilters();
  assert.equal(elements["organization-filter"].options, prevOrgOptions);

  // Closing drawer collapses the select back down to active selection only.
  drawer.hidden = true;
  api.syncFilters();
  assert.equal(elements["organization-filter"].options.length, 2);
  assert.equal(elements["organization-filter"].value, "OrgB");
}
