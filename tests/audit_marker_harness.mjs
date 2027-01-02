// Run the production result-row renderers with small records, without a
// browser, and print what each row shows (#1547).
import { readFileSync } from "node:fs";

const source = readFileSync("site/assets/app.js", "utf8");
function fn(name) {
  const start = source.indexOf(`function ${name}(`);
  if (start < 0) throw new Error(name);
  return source.slice(start, source.indexOf("\n}\n", start) + 2);
}
// A minimal element(): the tag, its attributes and its text, flattened.
function element(tag, props = {}, children = []) {
  const kids = (Array.isArray(children) ? children : [children]).filter(Boolean);
  return {
    tag,
    className: props.className || "",
    attrs: props.attrs || {},
    text: props.text || "",
    children: kids,
    addEventListener() {},
  };
}
const flatten = (node) => [node.text, ...node.children.map(flatten)].join(" ");
const links = (node) => [
  ...(node.tag === "a" ? [node.attrs.href] : []),
  ...node.children.flatMap(links),
];
const names = ["metricLabel", "benchmarkResultRow", "libraryRow", "scoreBrowseResultRow"];
const lib = new Function(
  "element", "t", "catalogSourceName", "recordSourceLabel", "libraryArtifactLinks",
  "librarySignalFact", "formatDate", "state", "starPrompt", "librarySavedSlugs",
  "setLibrarySaved", "renderLibrary", "selectFrontier", "setView", "renderSaturation",
  "foldName", "latestMatchingModel", "benchmarkDateLabel", "matchesScoreCutoff", "openSaturation",
  "benchmarkEvidenceBadges", "catalogDocumentBoard", "renderAdoptionFrontier", "renderBenchmarkSearch",
  "writeUrl", "libraryCitationFact",
  `let libraryStarPrompt = null;\n${names.map(fn).join("\n")}\nreturn {${names.join(",")}};`,
)(
  element, (key) => key, () => "Source", () => "Source", () => [], () => null,
  (value) => value, { lfrontier: "", benchmarkIndex: [], benchmarkModel: "" }, () => null,
  () => new Set(), () => {}, () => {}, () => {}, () => {}, () => {},
  (value) => String(value || "").toLowerCase(), () => null, () => "Released", () => true, () => {},
  // Evidence badges (#1545) are their own feature; rows here carry none.
  () => null, () => {}, () => {}, () => {}, () => {},
  // So is the citation fact (#540), tested in library_harness.mjs.
  () => null,
);

const records = JSON.parse(process.argv[2]);
const out = records.map((record) => {
  const result = lib.benchmarkResultRow(record);
  const row = lib.libraryRow(record, new Map(), new Set());
  const saturation = lib.scoreBrowseResultRow({ id: record.slug, name: record.name, record, summary: null, date: null });
  return {
    slug: record.slug,
    result: flatten(result),
    library: flatten(row),
    saturation: flatten(saturation),
    libraryLinks: links(row),
    label: record.audit_count
      ? lib.metricLabel(record.audit_count, "independent audit", "independent audits")
      : null,
  };
});
console.log(JSON.stringify(out));
