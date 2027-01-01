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
  `${["isTypingTarget", "visibleSearchBox", "searchShortcutPressed"].map(fn).join("\n")}
  return { isTypingTarget, visibleSearchBox, searchShortcutPressed };`,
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
const box = (id, shown, disabled = false) => ({ id, disabled, offsetParent: shown ? {} : null });
const root = (boxes) => ({ querySelectorAll: () => boxes });
out.picks_visible_box = lib.visibleSearchBox(root([box("today", false), box("library", true)]))?.id ?? null;
out.skips_disabled_box = lib.visibleSearchBox(root([box("today", true, true), box("models", true)]))?.id ?? null;
out.no_box_on_screen = lib.visibleSearchBox(root([box("today", false)]));
console.log(JSON.stringify(out));
