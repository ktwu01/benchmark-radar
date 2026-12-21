// /card/: paste a benchmark's link, get its share card (issue #1018).
//
// src/benchmark_radar/card_page.py writes /data/card-lookup.json, which maps
// each catalog benchmark's own paper, repository and dataset links to its
// slug. linkKey() is card_page.lookup_key's rule, so a version suffix, a PDF
// or HTML view, a Hugging Face paper page, or a path inside a repository finds
// the benchmark whichever of these spellings its own link uses. A link a
// benchmark names as its own comes first; one it only lists (a paper its
// README cites, say) follows with a note, so nothing it lists is hidden.
// Each match shows the card that
// already exists at /cards/<slug>.png (#671) and opens the same share dialog
// as a benchmark page.

import { benchmarkCardUrl, openBenchmarkShare } from "./share-card.js";

const LOOKUP_URL = "/data/card-lookup.json";
const ARXIV_ID = /^(\d{4}\.\d{4,5})(?:v\d+)?$/;
// card_page.HF_DATASET_PAGES: after datasets/<name>, one of these means a
// legacy one-part name (squad/viewer), not an owner and a name.
const HF_DATASET_PAGES = new Set([
  "viewer", "tree", "blob", "resolve", "raw", "discussions", "commits", "edit", "settings",
]);

export function linkKey(input) {
  const text = String(input || "").trim();
  const bare = text.replace(/^arxiv:\s*/i, "");
  if (ARXIV_ID.test(bare)) return `arxiv:${bare.match(ARXIV_ID)[1]}`;
  let url;
  try {
    url = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : `https://${text}`);
  } catch {
    return null;
  }
  const host = url.hostname.toLowerCase().replace(/^www\./, "");
  const parts = url.pathname.split("/").filter(Boolean);
  if (host === "arxiv.org" || host === "export.arxiv.org") {
    if (!["abs", "pdf", "html"].includes(parts[0]) || !parts[1]) return null;
    const id = parts[1].replace(/\.pdf$/i, "").match(ARXIV_ID);
    return id ? `arxiv:${id[1]}` : null;
  }
  if (host === "huggingface.co" || host === "hf.co") {  // hf.co: its short domain
    if (parts[0] === "papers" && parts[1]) {
      const id = parts[1].match(ARXIV_ID);
      return id ? `arxiv:${id[1]}` : null;
    }
    if (parts[0] === "datasets" && parts.length >= 2) {
      // Legacy datasets have one-part names (squad, financial_phrasebank).
      if (parts.length === 2 || HF_DATASET_PAGES.has(parts[2])) {
        return `hf:${parts[1]}`.toLowerCase();
      }
      return `hf:${parts[1]}/${parts[2]}`.toLowerCase();
    }
    return null;
  }
  if (host === "github.com" && parts.length >= 2) {
    return `gh:${parts[0]}/${parts[1].replace(/\.git$/i, "")}`.toLowerCase();
  }
  return null;
}

export function findBenchmarks(lookup, input) {
  const key = linkKey(input);
  if (!key) return { key: null, matches: [], linked: [] };
  const entry = (slug) => ({ slug, name: lookup.names?.[slug] || slug });
  const own = lookup?.keys?.[key] || [];
  const linked = (lookup?.linked?.[key] || []).filter((slug) => !own.includes(slug));
  return { key, matches: own.map(entry), linked: linked.map(entry) };
}

function resultItem({ slug, name }, note = "") {
  const item = document.createElement("li");
  const image = document.createElement("img");
  image.src = benchmarkCardUrl(slug);
  image.alt = `Share card for ${name}`;
  image.width = 1200;
  image.height = 630;
  image.loading = "lazy";
  const heading = document.createElement("p");
  const link = document.createElement("a");
  link.href = `/benchmarks/${slug}/`;
  link.textContent = name;
  heading.append(link);
  if (note) {
    const small = document.createElement("small");
    small.textContent = ` ${note}`;
    heading.append(small);
  }
  const share = document.createElement("button");
  share.type = "button";
  share.className = "secondary-link";
  share.textContent = "Download or share";
  share.addEventListener("click", () => openBenchmarkShare({ slug, name }));
  item.append(image, heading, share);
  return item;
}

function start(form) {
  const status = document.querySelector("[data-card-status]");
  const results = document.querySelector("[data-card-results]");
  let lookup = null;
  let latest = 0;
  form.hidden = false;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    // The first submission waits for the lookup download; a later one may
    // finish first. Only the newest submission may write the page.
    const submission = ++latest;
    results.replaceChildren();
    const input = new FormData(form).get("link");
    if (!linkKey(input)) {
      status.textContent =
        "Paste an arXiv, Hugging Face or GitHub link, for example https://arxiv.org/abs/2602.16763.";
      return;
    }
    try {
      lookup ??= await fetch(LOOKUP_URL).then((response) => {
        if (!response.ok) throw new Error(String(response.status));
        return response.json();
      });
    } catch {
      if (submission === latest) {
        status.textContent = "The lookup could not load. Try again in a moment.";
      }
      return;
    }
    if (submission !== latest) return;
    const { matches, linked } = findBenchmarks(lookup, input);
    if (!matches.length && !linked.length) {
      status.textContent =
        "That link is not in the catalog yet. Submit your benchmark below, and its card appears once it is added.";
      return;
    }
    if (matches.length) {
      status.textContent =
        matches.length === 1
          ? `Found ${matches[0].name}.`
          : `This link belongs to ${matches.length} benchmarks.`;
    } else {
      const count =
        linked.length === 1 ? "1 benchmark links" : `${linked.length} benchmarks link`;
      status.textContent = `No benchmark names this link as its own, but ${count} to it.`;
    }
    const note = "links to this, but does not name it as its own";
    results.replaceChildren(
      ...matches.map((match) => resultItem(match)),
      ...linked.map((match) => resultItem(match, note)),
    );
  });
}

if (typeof document !== "undefined") {
  const form = document.querySelector?.("[data-card-lookup]");
  if (form) start(form);
}
