// Run the production search shortcut code (#438) against fake key events and
// a fake page, and print what each press does.
import { readFileSync } from "node:fs";

const source = readFileSync("site/assets/app.js", "utf8");
function fn(name) {
  const start = source.indexOf(`function ${name}(`);
  if (start < 0) throw new Error(name);
  return source.slice(start, source.indexOf("\n}\n", start) + 2);
}
const lib = new Function(
  `${["isTypingTarget", "visibleSearchBox", "searchShortcutPressed", "syncSearchShortcutTarget"].map(fn).join("\n")}
  return { isTypingTarget, visibleSearchBox, searchShortcutPressed, syncSearchShortcutTarget };`,
)();

const key = (k, extra = {}) => ({ key: k, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, ...extra });
const typingIn = (tag) => lib.isTypingTarget({ tagName: tag });
const out = {
  slash_on_page: lib.searchShortcutPressed(key("/"), typingIn("body")),
  slash_while_typing: lib.searchShortcutPressed(key("/"), typingIn("input")),
  slash_in_textarea: lib.searchShortcutPressed(key("/"), typingIn("textarea")),
  slash_in_editable: lib.searchShortcutPressed(key("/"), lib.isTypingTarget({ tagName: "div", isContentEditable: true })),
  ctrl_k_while_typing: lib.searchShortcutPressed(key("k", { ctrlKey: true }), true),
  cmd_k: lib.searchShortcutPressed(key("K", { metaKey: true }), false),
  ctrl_shift_k: lib.searchShortcutPressed(key("K", { ctrlKey: true, shiftKey: true }), false),
  plain_k: lib.searchShortcutPressed(key("k"), false),
  already_handled: lib.searchShortcutPressed({ ...key("/"), defaultPrevented: true }, false),
  composing: lib.searchShortcutPressed({ ...key("/"), isComposing: true }, false),
};
// The box chosen is the first one on screen: hidden views' boxes are skipped.
const box = (id, shown, disabled = false) => {
  const attrs = {};
  return {
    id, disabled, offsetParent: shown ? {} : null, attrs,
    setAttribute: (name, value) => { attrs[name] = value; },
    removeAttribute: (name) => { delete attrs[name]; },
  };
};
const root = (boxes, dialogOpen = false) => ({
  querySelectorAll: () => boxes,
  querySelector: (selector) => (selector === "dialog[open]" && dialogOpen ? {} : null),
});
out.picks_visible_box = lib.visibleSearchBox(root([box("today", false), box("library", true)]))?.id ?? null;
out.skips_disabled_box = lib.visibleSearchBox(root([box("today", true, true), box("models", true)]))?.id ?? null;
out.no_box_on_screen = lib.visibleSearchBox(root([box("today", false)]));
// An open sheet makes the page behind it inert: no target, so the press is not taken.
out.no_target_behind_open_sheet = lib.visibleSearchBox(root([box("library", true)], true));
// Only the box the shortcut focuses announces it; a second filter in the view does not.
const first = box("benchmark-search-input", true);
const second = box("benchmark-model-input", true);
second.attrs["aria-keyshortcuts"] = "/ Control+K Meta+K";
lib.syncSearchShortcutTarget(root([box("today", false), first, second]));
out.announced_on = [first, second].filter((b) => b.attrs["aria-keyshortcuts"]).map((b) => b.id);
const sheet = box("library", true);
lib.syncSearchShortcutTarget(root([sheet], true));
out.announced_behind_sheet = Boolean(sheet.attrs["aria-keyshortcuts"]);
// Closing a sheet with Escape fires only a non-bubbling `close`. Bind the real
// handler against a fake page, open a sheet, close it, and see whether the
// search box announces the shortcut again.
{
  const bind = new Function(
    "document", "window",
    `${["isTypingTarget", "visibleSearchBox", "searchShortcutPressed", "syncSearchShortcutTarget", "bindSearchShortcut"].map(fn).join("\n")}
    bindSearchShortcut();`,
  );
  const listeners = [];
  const target = (name) => ({ addEventListener: (type, cb, capture) => listeners.push({ on: name, type, cb, capture: Boolean(capture) }) });
  const search = box("search-filter", true);
  let sheetOpen = false;
  const page = { ...target("document"), ...root([search]), querySelector: (sel) => (sel === "dialog[open]" && sheetOpen ? {} : null) };
  // Run the re-pick immediately instead of on the next frame.
  globalThis.requestAnimationFrame = (cb) => { cb(); return 0; };
  bind(page, target("window"));
  sheetOpen = true;
  listeners.filter((l) => l.type === "click").forEach((l) => l.cb());
  const hiddenWhileOpen = !search.attrs["aria-keyshortcuts"];
  sheetOpen = false;
  listeners.filter((l) => l.type === "close" && l.on === "document" && l.capture).forEach((l) => l.cb());
  out.reannounced_after_escape = hiddenWhileOpen && Boolean(search.attrs["aria-keyshortcuts"]);
}
console.log(JSON.stringify(out));
