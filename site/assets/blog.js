// Client behavior for the generated blog pages.
//
// The chrome around the reading pane is extracted from site/index.html at
// build time, so this script lights up exactly the bits the dashboard's
// app.js would have handled — with the same visible contracts: the language
// toggle flips title, glyph, and aria-pressed; the repository Star badge fills
// its count from the same GitHub endpoint; the footer share control uses
// navigator.share with a clipboard fallback; and the chrome itself translates
// from the same reviewed I18N table app.js uses, baked into the page at build
// time as #chrome-i18n.
//
// The body's language blocks stay a pure visibility change and never a fetch.
// Pages without a stored translation ship no toggle at all: a control that
// switches to identical text is broken, and translating here would publish
// text nobody reviewed.
//
// The stored preference is shared with the dashboard under the same key, so a
// reader who chose 中文 there keeps it here. Only an explicit click writes to
// it. Falling back to English on an untranslated brief must not quietly reset
// the preference the reader set somewhere else.
const LANG_STORAGE_KEY = "benchmark-radar:lang";
const LANGS = ["en", "zh"];
// A /blog/zh/ page is written in one language (#1538). It always opens in
// that language, and its toggle goes to the hreflang page in the other one.
const PAGE_LANG = document.documentElement.dataset.pageLang;
const HREFLANG = { en: "en", zh: "zh-Hans" };

function savedLanguage() {
  if (LANGS.includes(PAGE_LANG)) return PAGE_LANG;
  const param = new URLSearchParams(window.location.search).get("lang");
  if (LANGS.includes(param)) return param;
  try {
    const saved = localStorage.getItem(LANG_STORAGE_KEY);
    if (LANGS.includes(saved)) return saved;
  } catch (_) {
    // Storage can be unavailable in private browsing and text-only readers.
  }
  return "en";
}

let chromeI18N = null;
try {
  const baked = document.getElementById("chrome-i18n");
  if (baked) chromeI18N = JSON.parse(baked.textContent);
} catch (error) {
  console.error("Failed to parse #chrome-i18n payload:", error);
}
function t(key, params) {
  let value = (document.documentElement.lang === "zh-CN" ? chromeI18N?.[key] : null) ?? key;
  if (params) {
    for (const [name, replacement] of Object.entries(params)) {
      value = value.replaceAll(`{${name}}`, String(replacement));
    }
  }
  return value;
}

// The #chrome-i18n payload is page text, so its strings are never handed to an
// HTML parser and never supply a URL. Only <strong>, <em> and <code> become
// elements; the nth <a> relabels a copy of the nth link already in the English
// markup, keeping its href. Every other "<...>" stays literal text.
const TRANSLATION_TAG = /<(\/?)(a|strong|em|code)\b[^>]*>/gi;
function inlineElement(tag, englishLinks, linkIndex) {
  if (tag === "strong") return document.createElement("strong");
  if (tag === "em") return document.createElement("em");
  if (tag === "code") return document.createElement("code");
  return englishLinks[linkIndex]?.cloneNode(false) ?? document.createElement("span");
}
function appendTranslation(node, text, englishLinks) {
  const open = [node];
  const names = [""];
  let links = 0;
  let last = 0;
  for (const match of text.matchAll(TRANSLATION_TAG)) {
    if (match.index > last) open.at(-1).append(text.slice(last, match.index));
    last = match.index + match[0].length;
    const tag = match[2].toLowerCase();
    if (match[1]) {
      if (open.length > 1 && names.at(-1) === tag) {
        open.pop();
        names.pop();
      }
      continue;
    }
    const element = inlineElement(tag, englishLinks, links);
    if (tag === "a") links += 1;
    open.at(-1).append(element);
    open.push(element);
    names.push(tag);
  }
  if (last < text.length) open.at(-1).append(text.slice(last));
}

// The same three passes app.js applies, including the repo-badge tooltip
// contract: a data-i18n-title on a badge becomes the CSS-rendered
// data-tooltip instead of the browser's delayed native title.
const chromeI18nMarkup = new WeakMap();
function applyChromeI18n() {
  if (!chromeI18N) return;
  const zh = document.documentElement.lang === "zh-CN";
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    if (node.dataset.i18nEn === undefined) {
      node.dataset.i18nEn = node.textContent;
      if (node.querySelector("a,strong,em,code")) {
        chromeI18nMarkup.set(node, node.cloneNode(true));
      }
    }
    const text = zh ? chromeI18N[node.dataset.i18n] : undefined;
    if (text !== undefined) {
      if (text.includes("<")) {
        const englishLinks = [...(chromeI18nMarkup.get(node)?.querySelectorAll("a") ?? [])];
        node.replaceChildren();
        appendTranslation(node, text, englishLinks);
      } else {
        node.textContent = text;
      }
    } else if (chromeI18nMarkup.has(node)) {
      node.replaceChildren(chromeI18nMarkup.get(node).cloneNode(true));
    } else {
      node.textContent = node.dataset.i18nEn;
    }
  });
  document.querySelectorAll("[data-i18n-title]").forEach((node) => {
    if (node.dataset.i18nTitleEn === undefined) {
      node.dataset.i18nTitleEn = node.getAttribute("title") || "";
    }
    const resolved = zh ? (chromeI18N[node.dataset.i18nTitle] ?? node.dataset.i18nTitleEn) : node.dataset.i18nTitleEn;
    if (node.classList.contains("repo-badge")) {
      if (zh) {
        node.setAttribute("data-tooltip", resolved);
        node.removeAttribute("title");
        if (!node.hasAttribute("aria-label")) node.setAttribute("aria-label", resolved);
      } else {
        node.removeAttribute("data-tooltip");
        node.setAttribute("title", resolved);
      }
    } else {
      node.setAttribute("title", resolved);
    }
  });
  document.querySelectorAll("[data-i18n-aria]").forEach((node) => {
    if (node.dataset.i18nAriaEn === undefined) {
      node.dataset.i18nAriaEn = node.getAttribute("aria-label") || "";
    }
    const resolved = zh ? (chromeI18N[node.dataset.i18nAria] ?? node.dataset.i18nAriaEn) : node.dataset.i18nAriaEn;
    node.setAttribute("aria-label", resolved);
  });
}

// One h1 per page (#1066): the title of the language on screen holds it.
function retagTitle(node, tag) {
  if (!node?.tagName || node.tagName === tag.toUpperCase() || typeof node.replaceWith !== "function") {
    return;
  }
  const copy = document.createElement(tag);
  for (const { name, value } of Array.from(node.attributes)) copy.setAttribute(name, value);
  copy.append(...node.childNodes);
  node.replaceWith(copy);
}

function syncTitleHeading() {
  document.querySelectorAll("[data-lang-content]").forEach((block) => {
    retagTitle(block.querySelector(".blog-title"), block.hidden ? "h2" : "h1");
  });
}

function showLanguage(language, { remember = false } = {}) {
  const hasZh = Boolean(document.querySelector('[data-lang-content="zh"]'));
  document.querySelectorAll("[data-lang-content]").forEach((node) => {
    if (node.dataset.langContent === "zh") {
      node.hidden = language !== "zh";
    } else if (node.dataset.langContent === "en") {
      node.hidden = language === "zh" && hasZh;
    }
  });
  document.documentElement.lang = language === "zh" ? "zh-CN" : "en";
  syncTitleHeading();
  applyChromeI18n();
  const toggle = document.getElementById("lang-toggle");
  if (toggle) {
    const zh = language === "zh";
    const titleKey = zh ? "Switch to English" : "Switch to Chinese (中文)";
    toggle.setAttribute("aria-pressed", String(zh));
    toggle.setAttribute("aria-label", t(titleKey));
    toggle.setAttribute("data-tooltip", t(titleKey));
    toggle.setAttribute("title", "");
    const label = document.getElementById("lang-toggle-label");
    if (label) label.textContent = zh ? "EN" : "中";
  }
  if (!remember) return;
  try {
    localStorage.setItem(LANG_STORAGE_KEY, language);
  } catch (_) {
    // The page still switches even when preference storage is unavailable.
  }
}

// A related post opens in the language of the list it was picked from (#1590).
// Its page would otherwise follow a saved choice of Chinese, so only for those
// readers the English links name their language. Everyone else, search engines
// included, gets the plain address.
function keepRelatedLanguage() {
  let saved = null;
  try {
    saved = localStorage.getItem(LANG_STORAGE_KEY);
  } catch (_) {
    // Without storage no page has a saved choice to follow.
  }
  document
    .querySelectorAll('[data-lang-content="en"] [data-related-posts] a')
    .forEach((link) => {
      const path = link.getAttribute("href").split("?")[0];
      link.setAttribute("href", saved === "zh" ? `${path}?lang=en` : path);
    });
}

function flipLanguage() {
  const current = document.documentElement.lang === "zh-CN" ? "zh" : "en";
  const next = current === "zh" ? "en" : "zh";
  const alternate = LANGS.includes(PAGE_LANG)
    ? document.querySelector(`link[rel="alternate"][hreflang="${HREFLANG[next]}"]`)
    : null;
  if (alternate?.href) {
    try {
      localStorage.setItem(LANG_STORAGE_KEY, next);
    } catch (_) {
      // Navigation still happens when preference storage is unavailable.
    }
    // The hreflang link is the absolute production URL; its path keeps a
    // preview or mirror host on its own copy.
    const target = new URL(alternate.href, window.location.href);
    window.location.assign(target.pathname + target.search + target.hash);
    return;
  }
  showLanguage(next, { remember: true });
  keepRelatedLanguage();
}

const langToggle = document.getElementById("lang-toggle");
if (langToggle) langToggle.addEventListener("click", flipLanguage);
// The footer switch is a second door to the same language state.
document.querySelectorAll("[data-lang-switch]").forEach((control) => {
  control.addEventListener("click", flipLanguage);
});
document.addEventListener("analytics-consent-shown", applyChromeI18n);
showLanguage(savedLanguage());
keepRelatedLanguage();
// The choice can also change in another tab, or before a reader comes back here.
window.addEventListener("storage", keepRelatedLanguage);
window.addEventListener("pageshow", keepRelatedLanguage);

// Repository star count. Mirrors app.js's renderStarCount: a rate-limited API
// must never surface as an error because the GitHub link still works blank.
const REPO_SLUG = "ktwu01/benchmark-radar";

function setStarCount(value) {
  const badge = document.getElementById("badge-stars");
  const node = badge?.querySelector("[data-count]");
  if (!node) return;
  const count = Number(value || 0).toLocaleString();
  node.textContent = count;
  badge.setAttribute("aria-label", t("Star this repository on GitHub. {count} stars", { count }));
}

async function renderStarCount() {
  try {
    const response = await fetch(`https://api.github.com/repos/${REPO_SLUG}`, {
      headers: { Accept: "application/vnd.github+json" },
    });
    if (!response.ok) return;
    const repo = await response.json();
    setStarCount(repo.stargazers_count);
  } catch (error) {
    console.debug("Repository star count unavailable", error);
  }
}
renderStarCount();

// The footer's share control, same behavior as the dashboard's.
const shareButton = document.getElementById("share-radar");
if (shareButton) {
  shareButton.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const shareData = {
      title: document.title,
      text: "Share Benchmark Radar",
      url: window.location.href,
    };
    try {
      if (navigator.share) await navigator.share(shareData);
      else await navigator.clipboard.writeText(shareData.url);
      button.textContent = "Copied";
      setTimeout(() => {
        button.textContent = "Share";
      }, 1600);
    } catch (error) {
      if (error?.name !== "AbortError") console.error(error);
    }
  });
}

// The section nav scrolls horizontally on narrow screens, and Blog is its last
// item, so on a phone the reader lands on a brief with the active tab parked
// off the right edge. Nudging it into view keeps the "you are here" state
// visible; the dashboard needs no equivalent because its default view is the
// leftmost item.
const activeNav = document.querySelector('.view-nav [aria-current="page"]');
if (activeNav?.scrollIntoView) {
  activeNav.scrollIntoView({ block: "nearest", inline: "nearest" });
}

// Cite boxes (#1548) under guide titles and on record pages. The copy text is
// the #radar-citation block citation.py writes; each button ships hidden and
// is shown only when this script can serve it, so a reader without JavaScript
// or clipboard access sees the sentence and the /publications/ link, never a dead button.
function initCiteBoxes() {
  const boxes = document.querySelectorAll(".cite-box");
  if (!boxes.length || !navigator.clipboard?.writeText) return;
  let citation = {};
  try {
    citation = JSON.parse(document.getElementById("radar-citation")?.textContent || "{}");
  } catch (_) {
    citation = {};
  }
  boxes.forEach((box) => {
    const status = box.querySelector(".cite-box-status");
    box.querySelectorAll("[data-cite-copy]").forEach((button) => {
      const kind = button.dataset.citeCopy;
      const text = kind === "sentence" ? button.dataset.citeSentence : citation[kind];
      if (!text) return;
      const label = button.textContent;
      button.hidden = false;
      button.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(text);
          if (status) status.textContent = `${label.replace(/^Copy /, "")} copied`;
        } catch (_) {
          if (status) status.textContent = "Copy failed. Every format is on the Publications page.";
        }
      });
    });
  });
}
initCiteBoxes();

// One-click BibTeX / APA copy buttons on /publications/ (#1928). Each button
// reads verbatim from the collapsible <pre> block on the same card and stays
// hidden when the browser offers no clipboard API.
function initPublicationCopy() {
  const buttons = document.querySelectorAll("[data-pub-copy]");
  if (!buttons.length || !navigator.clipboard?.writeText) return;
  buttons.forEach((button) => {
    const target = document.getElementById(button.dataset.pubCopy);
    const text = target?.textContent?.trim();
    if (!text) return;
    const status = button.closest(".pub-cite")?.querySelector(".pub-copy-status");
    const label = button.textContent;
    button.hidden = false;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(text);
        button.classList.add("is-copied");
        if (status) status.textContent = `${label.replace(/^Copy /, "")} copied`;
        setTimeout(() => {
          button.classList.remove("is-copied");
        }, 1600);
      } catch (_) {
        const details = button.closest(".pub-cite")?.querySelector(".pub-formats");
        if (details) details.open = true;
        if (status) status.textContent = "Copy failed. Select the text below.";
      }
    });
  });
}
initPublicationCopy();

// Click-to-play video thumbnails (site_video.py). The page ships only a local
// thumbnail and a link; the player loads from youtube-nocookie.com on the
// reader's click, so a visit makes no request to YouTube until then. A
// modified click (new tab, new window) keeps the plain link behavior.
function initVideoEmbeds() {
  document.querySelectorAll(".video-embed a[data-youtube-id]").forEach((link) => {
    link.addEventListener("click", (event) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      const frame = document.createElement("iframe");
      const id = encodeURIComponent(link.dataset.youtubeId);
      // Captions follow the language block the reader is in: English under /faq/ English.
      const zh = link.closest("[data-lang-content]")?.dataset.langContent === "zh";
      const captions = zh ? "zh-Hans" : "en";
      frame.src = `https://www.youtube-nocookie.com/embed/${id}?autoplay=1&cc_load_policy=1&cc_lang_pref=${captions}&rel=0`;
      frame.title = link.getAttribute("aria-label") || "Video";
      frame.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
      frame.allowFullscreen = true;
      frame.referrerPolicy = "strict-origin-when-cross-origin";
      link.replaceWith(frame);
    });
  });
}
initVideoEmbeds();
