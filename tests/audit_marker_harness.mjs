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
const names = ["metricLabel", "benchmarkResultRow", "libraryRow"];
const lib = new Function(
  "element", "t", "catalogSourceName", "recordSourceLabel", "libraryArtifactLinks",
  "librarySignalFact", "formatDate", "state", "starPrompt", "librarySavedSlugs",
  "setLibrarySaved", "renderLibrary", "selectFrontier", "setView", "renderSaturation",
  `let libraryStarPrompt = null;\n${names.map(fn).join("\n")}\nreturn {${names.join(",")}};`,
)(
  element, (key) => key, () => "Source", () => "Source", () => [], () => null,
  (value) => value, { lfrontier: "" }, () => null, () => new Set(), () => {}, () => {},
  () => {}, () => {}, () => {},
);

const records = JSON.parse(process.argv[2]);
const out = records.map((record) => {
  const result = lib.benchmarkResultRow(record);
  const row = lib.libraryRow(record, new Map(), new Set());
  return {
    slug: record.slug,
    result: flatten(result),
    library: flatten(row),
    libraryLinks: links(row),
    label: record.audit_count
      ? lib.metricLabel(record.audit_count, "independent audit", "independent audits")
      : null,
  };
});
console.log(JSON.stringify(out));
