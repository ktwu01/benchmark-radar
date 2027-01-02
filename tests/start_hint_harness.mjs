// Run the production first-visit tip code (#498) against a fake page and
// storage, and print whether the tip shows at each step.
import { readFileSync } from "node:fs";

const source = readFileSync("site/assets/app.js", "utf8");
function fn(name) {
  const start = source.indexOf(`function ${name}(`);
  if (start < 0) throw new Error(name);
  return source.slice(start, source.indexOf("\n}\n", start) + 2);
}
const key = source.match(/const START_HINT_KEY = "([^"]+)";/)[1];

function page() {
  const handlers = {};
  const node = (id) => ({ id, hidden: true, addEventListener: (_, f) => (handlers[id] = f) });
  const nodes = { "start-hint": node("start-hint"), "start-hint-link": node("start-hint-link"), "start-hint-dismiss": node("start-hint-dismiss") };
  return { nodes, handlers, byId: (id) => nodes[id] };
}

function run(storage) {
  const p = page();
  const window = { localStorage: storage };
  const lib = new Function(
    "window", "byId", "START_HINT_KEY",
    `${["startHintDone", "markStartHintDone", "bindStartHint"].map(fn).join("\n")}\nreturn { bindStartHint };`,
  )(window, p.byId, key);
  lib.bindStartHint();
  return p;
}

const memory = () => {
  const store = {};
  return {
    getItem: (k) => (k in store ? store[k] : null),
    setItem: (k, v) => (store[k] = String(v)),
    removeItem: (k) => delete store[k],
  };
};
const out = {};
const storage = memory();
let p = run(storage);
out.first_visit = !p.nodes["start-hint"].hidden;
p.handlers["start-hint-dismiss"]();
out.after_dismiss = !p.nodes["start-hint"].hidden;
out.next_visit_after_dismiss = !run(storage).nodes["start-hint"].hidden;
const followed = memory();
p = run(followed);
p.handlers["start-hint-link"]();
// The page Back restores from the cache is this same page.
out.after_following_same_page = !p.nodes["start-hint"].hidden;
out.next_visit_after_following = !run(followed).nodes["start-hint"].hidden;
const blocked = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
out.without_storage = !run(blocked).nodes["start-hint"].hidden;
// Readable but full: nothing stored yet, and every write fails.
const full = { getItem: () => null, setItem: () => { throw new Error("quota"); }, removeItem: () => {} };
out.readable_but_full = !run(full).nodes["start-hint"].hidden;
console.log(JSON.stringify(out));
