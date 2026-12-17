// Executes site/assets/blog.js in a controlled DOM environment to test
// client-side language switching and i18n behavior for translated vs
// untranslated blog posts, and verifies error handling on malformed i18n payloads.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const blogJsSource = readFileSync(join(here, "..", "site", "assets", "blog.js"), "utf8");

// "untranslated" | "translated" | "zh-page" | "malformed-json"
const mode = process.argv[2] || "untranslated";
const targetLang = process.argv[3] || "zh"; // "zh" | "en"
const remember = process.argv[4] === "remember";

const escapeText = (text) =>
  text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

class MockNode {
  constructor(tag, id = "") {
    this.tagName = tag.toUpperCase();
    this.id = id;
    this.attributes = {};
    this.classList = {
      _classes: new Set(),
      add: (...cls) => cls.forEach((c) => this.classList._classes.add(c)),
      contains: (cls) => this.classList._classes.has(cls),
      remove: (...cls) => cls.forEach((c) => this.classList._classes.delete(c)),
    };
    this.dataset = {};
    this._text = "";
    this._markup = "";
    // Set once blog.js builds content with append(); serialized on read.
    this.childNodes = null;
    this.hidden = false;
    this.children = [];
    this.listeners = {};
  }
  querySelector() { return this.markup.includes("<a") ? {} : null; }
  // Links in the harness's own fixed English markup, as attribute-only nodes.
  querySelectorAll(selector) {
    if (selector !== "a") return [];
    return [...this.markup.matchAll(/<a\b([^>]*)>/g)].map(([, attrs]) => {
      const link = new MockNode("a");
      for (const [, name, val] of attrs.matchAll(/([\w-]+)="([^"]*)"/g)) link.setAttribute(name, val);
      return link;
    });
  }
  cloneNode(deep = false) {
    const copy = new MockNode(this.tagName);
    Object.assign(copy.attributes, this.attributes);
    if (deep) {
      copy._text = this.textContent;
      copy.markup = this.markup;
    }
    return copy;
  }
  replaceChildren(node) {
    this.childNodes = null;
    this._markup = node?.markup || "";
    this._text = node ? node.textContent : "";
  }
  append(...items) {
    this.childNodes ??= [];
    this.childNodes.push(...items);
  }
  get markup() {
    if (!this.childNodes) return this._markup;
    return this.childNodes
      .map((child) => (typeof child === "string" ? escapeText(child) : child.outerHTML))
      .join("");
  }
  set markup(val) {
    this.childNodes = null;
    this._markup = val;
  }
  get outerHTML() {
    const tag = this.tagName.toLowerCase();
    const attrs = Object.entries(this.attributes)
      .map(([name, val]) => ` ${name}="${val.replaceAll("&", "&amp;").replaceAll('"', "&quot;")}"`)
      .join("");
    return `<${tag}${attrs}>${this.markup}</${tag}>`;
  }
  get textContent() {
    if (!this.childNodes) return this._text;
    return this.childNodes
      .map((child) => (typeof child === "string" ? child : child.textContent))
      .join("");
  }
  set textContent(val) {
    this.childNodes = null;
    this._text = String(val);
  }
  getAttribute(name) {
    return this.attributes[name] ?? null;
  }
  setAttribute(name, val) {
    this.attributes[name] = String(val);
    if (name.startsWith("data-")) {
      const prop = name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      this.dataset[prop] = String(val);
    }
  }
  removeAttribute(name) {
    delete this.attributes[name];
  }
  hasAttribute(name) {
    return name in this.attributes;
  }
  addEventListener(event, handler) {
    if (!this.listeners[event]) this.listeners[event] = [];
    this.listeners[event].push(handler);
  }
  click() {
    const list = this.listeners["click"] || [];
    list.forEach((cb) => cb({ currentTarget: this }));
  }
}

const storage = new Map();
globalThis.localStorage = {
  getItem: (key) => storage.get(key) ?? null,
  setItem: (key, val) => storage.set(key, String(val)),
};

const consoleErrors = [];
const originalConsoleError = console.error;
console.error = (...args) => {
  consoleErrors.push(args.map(String).join(" "));
};

const docElement = new MockNode("html");
docElement.lang = "en";
// A /blog/zh/ page (#1538): Chinese only, with an hreflang link to English.
const englishAlternate = { href: "http://localhost:8734/blog/test/" };
if (mode === "zh-page") {
  docElement.lang = "zh-Hans";
  docElement.dataset.pageLang = "zh";
}

// Elements
const bakedI18n = new MockNode("script", "chrome-i18n");
if (mode === "malformed-json") {
  bakedI18n.textContent = "{invalid: json,";
} else {
  bakedI18n.textContent = JSON.stringify({
    Contact: "联系作者",
    "Switch to English": "切换到英文",
    "Switch to Chinese (中文)": "Switch to Chinese (中文)",
    "Star this repository on GitHub. {count} stars": "在 GitHub 上给这个仓库点 Star。{count} 个 star",
    Blog: "博客",
    Accept: "接受",
    Decline: "拒绝",
    "analytics-consent-text":
      mode === "consent-hostile"
        ? '允许分析？<img src=x onerror="alert(1)"><a href="javascript:alert(1)" onclick="alert(1)">隐私声明</a><script>alert(1)</script>'
        : '允许分析？ <a href="https://privacy.microsoft.com/privacystatement">隐私声明</a>',
  });
}

const langToggle = new MockNode("button", "lang-toggle");
langToggle.setAttribute("aria-pressed", "false");
langToggle.setAttribute("title", "Switch to Chinese (中文)");
const langToggleLabel = new MockNode("span", "lang-toggle-label");
langToggleLabel.textContent = "中";

const navContact = new MockNode("a");
navContact.setAttribute("data-i18n", "Contact");
navContact.textContent = "Contact";

const enContent = new MockNode("div");
enContent.dataset.langContent = "en";
enContent.textContent = "English body content";
enContent.hidden = false;

let zhContent = null;
if (mode === "zh-page") enContent.dataset.langContent = "zh";
if (mode === "translated") {
  zhContent = new MockNode("div");
  zhContent.dataset.langContent = "zh";
  zhContent.textContent = "中文正文内容";
  zhContent.hidden = true;
}

// One link of the English related-posts list (#1590).
const relatedLink = new MockNode("a");
relatedLink.setAttribute("href", "/blog/other/");

const allNodes = [bakedI18n, langToggle, langToggleLabel, navContact, enContent];
if (zhContent) allNodes.push(zhContent);

const documentListeners = {};
const consentNodes = [];
globalThis.document = {
  documentElement: docElement,
  createElement: (tag) => new MockNode(tag),
  addEventListener: (name, handler) => { documentListeners[name] = handler; },
  getElementById: (id) => {
    if (id === "chrome-i18n") return bakedI18n;
    if (id === "lang-toggle") return langToggle;
    if (id === "lang-toggle-label") return langToggleLabel;
    return null;
  },
  querySelectorAll: (selector) => {
    if (selector === "[data-lang-content]") {
      return zhContent ? [enContent, zhContent] : [enContent];
    }
    if (selector === '[data-lang-content="en"] [data-related-posts] a') return [relatedLink];
    if (selector === "[data-i18n]") return [navContact, ...consentNodes];
    if (selector === "[data-i18n-title]") return [];
    if (selector === "[data-i18n-aria]") return [];
    if (selector === '.view-nav [aria-current="page"]') return [];
    return [];
  },
  querySelector: (selector) => {
    if (selector === '[data-lang-content="zh"]') return zhContent;
    if (selector === '[data-lang-content="en"]') return enContent;
    if (selector === '.view-nav [aria-current="page"]') return null;
    if (mode === "zh-page" && selector === 'link[rel="alternate"][hreflang="en"]') {
      return englishAlternate;
    }
    return null;
  },
};

const navigations = [];
const windowListeners = {};
globalThis.window = {
  addEventListener: (name, handler) => { windowListeners[name] = handler; },
  location: {
    search: "",
    href: "http://localhost:8734/blog/test/",
    assign: (url) => navigations.push(url),
  },
};

// blog.js fetches GitHub badge counts on load. Keep the harness offline and
// deterministic: never hit the network, and never reject so language tests
// are not coupled to badge rendering.
globalThis.fetch = async () => ({ ok: false, json: async () => ({}) });

if (mode === "consent-query" || mode === "consent-hostile") window.location.search = "?lang=zh";
if (mode === "related-saved") {
  // A reader who once chose Chinese opens an English address.
  storage.set("benchmark-radar:lang", "zh");
  window.location.search = "?lang=en";
}
if (mode === "consent-saved") storage.set("benchmark-radar:lang", "zh");

// Evaluate blog.js in this sandbox
new Function(blogJsSource)();
const relatedHrefOnLoad = relatedLink.getAttribute("href");

// Now perform the language switch
if (targetLang && !mode.startsWith("consent-")) {
  // Can trigger either by clicking toggle or by calling showLanguage directly
  langToggle.click();
  // If the toggle flip didn't match targetLang (e.g. if targetLang was 'en' and initial was 'en'):
  const currentLang = docElement.lang === "zh-CN" ? "zh" : "en";
  if (currentLang !== targetLang && mode !== "zh-page") {
    langToggle.click();
  }
}

let consentResult = null;
if (mode.startsWith("consent-")) {
  for (const key of ["Accept", "Decline", "analytics-consent-text"]) {
    const node = new MockNode("p");
    node.setAttribute("data-i18n", key);
    node.textContent = key;
    if (key === "analytics-consent-text") node.markup = '<a href="https://privacy.microsoft.com/privacystatement">Privacy</a>';
    consentNodes.push(node);
  }
  documentListeners["analytics-consent-shown"]?.();
  consentResult = { labels: consentNodes.slice(0, 2).map(n => n.textContent), markup: consentNodes[2].markup };
  langToggle.click();
  consentResult.englishLabels = consentNodes.slice(0, 2).map(n => n.textContent);
  consentResult.englishMarkup = consentNodes[2].markup;
}
const result = {
  consentResult,
  mode,
  targetLang,
  htmlLang: docElement.lang,
  enHidden: enContent.hidden,
  zhHidden: zhContent ? zhContent.hidden : null,
  toggleAriaPressed: langToggle.getAttribute("aria-pressed"),
  toggleLabel: langToggleLabel.textContent,
  toggleTooltip: langToggle.getAttribute("data-tooltip"),
  toggleTitle: langToggle.getAttribute("title"),
  storedLang: storage.get("benchmark-radar:lang") ?? null,
  contactText: navContact.textContent,
  consoleErrors,
  navigations,
  relatedHrefOnLoad,
  relatedHref: relatedLink.getAttribute("href"),
};

// Last, so nothing above sees it: the choice changes to Chinese elsewhere.
for (const name of ["storage", "pageshow"]) {
  storage.set("benchmark-radar:lang", "en");
  windowListeners[name]?.();
  const before = relatedLink.getAttribute("href");
  storage.set("benchmark-radar:lang", "zh");
  windowListeners[name]?.();
  result[`relatedHrefOn_${name}`] = [before, relatedLink.getAttribute("href")];
}

process.stdout.write(JSON.stringify(result));
