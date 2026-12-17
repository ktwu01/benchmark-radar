// The /bfe/ chart: BFE level against how many AI model cards report each benchmark.
//
// It redraws the static figure (/assets/bfe-quadrant.png, drawn by the BFE paper's
// tools/social_quadrant.py) from /data/bfe.json, with the same layout: level columns
// L0 to L10 plus a hatched L11-L12 strip, log2 card count up the side, a split between
// 4 and 5 cards and between L2 and L3, and a purple L9-L10 band. Two columns to the
// right hold the benchmarks without a level, so every benchmark in the census has a dot
// (principle.md: a collapsed list does not count as drawing a record).
import { enableNearestTouchTargets } from "./touch-targets.js";

const SVG_NS = "http://www.w3.org/2000/svg";
const RED = "#d9383a";
const GREEN = "#008a17";
const BLUE = "#257de0";
const PURPLE = "#7c3aed";
const INK = "#191919";
const INK2 = "#5a5a5a";
const FAINT = "#8c8c8c";
const GRID = "#d9d9d9";

const SHOWN = Array.from({ length: 11 }, (_, i) => `L${i}`);
const STRIP = 0.95;
const X_SPLIT = 3;
const Y_SPLIT = 4.5;
const GAP = 0.25;
const NOT_PLACED = { unclassified: 1.25, "meta-evaluation": 0.8 };
const NP_START = SHOWN.length + STRIP + GAP;
const XMAX = NP_START + NOT_PLACED.unclassified + NOT_PLACED["meta-evaluation"];
const HERO = new Set([
  "terminal_bench", "hle", "gpqa_diamond", "swe_bench_verified", "swe_bench_pro", "osworld",
  "gdpval", "browsecomp", "aime", "livecodebench", "mmlu_pro", "posttrainbench",
  "forecastbench", "prophet_arena",
]);
// Two-line x-axis names, as on the static figure.
const AXIS_NAMES = {
  L0: ["Retrieval"], L1: ["Quiz"], L2: ["Expert", "quiz"], L3: ["Real", "coding"],
  L4: ["Long agent", "tasks"], L5: ["Whole", "jobs"], L6: ["Testing", "the tests"],
  L7: ["Reproducing", "research"], L8: ["Self-", "improvement"], L9: ["Open", "problems"],
  L10: ["Hidden", "facts"],
};

const W = 1200;
const M = { left: 52, right: 10, top: 64, bottom: 132 };
const PLOT_H = 640;
const H = M.top + PLOT_H + M.bottom;
const PLOT_W = W - M.left - M.right;

let i18n = null;
try {
  const baked = document.getElementById("chrome-i18n");
  if (baked) i18n = JSON.parse(baked.textContent);
} catch (error) {
  console.error("Failed to parse #chrome-i18n payload:", error);
}
const zh = () => document.documentElement.lang === "zh-CN";
function t(key, params) {
  let value = (zh() ? i18n?.[key] : null) ?? key;
  for (const [name, replacement] of Object.entries(params || {})) {
    value = value.replaceAll(`{${name}}`, String(replacement));
  }
  return value;
}

function levelName(level) {
  const names = {
    L0: t("Retrieval"), L1: t("Quiz"), L2: t("Expert quiz"), L3: t("Real coding"),
    L4: t("Long agent tasks"), L5: t("Whole jobs"), L6: t("Testing the tests"),
    L7: t("Reproducing research"), L8: t("Self-improvement"), L9: t("Open problems"),
    L10: t("Hidden facts"), L11: t("Chaotic systems"), L12: t("Laplace's demon"),
  };
  return names[level] ?? level;
}

const levelIndex = (level) => (/^L\d+$/.test(level) ? Number(level.slice(1)) : null);
const isExam = (level) => levelIndex(level) !== null && levelIndex(level) <= 2;
const isUnknown = (level) => levelIndex(level) !== null && levelIndex(level) >= 9;
const isPlaced = (level) => levelIndex(level) !== null;

function svg(tag, attrs = {}, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (value !== undefined && value !== null) node.setAttribute(name, String(value));
  }
  if (text !== undefined) node.textContent = text;
  return node;
}
function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs)) {
    if (name === "text") node.textContent = value;
    else if (value !== undefined && value !== null) node.setAttribute(name, String(value));
  }
  for (const child of [].concat(children)) if (child) node.append(child);
  return node;
}

const state = { data: null, lab: "", selected: null, highlight: null };

function scales(maxCards) {
  const ymax = Math.log2(maxCards) + 0.42;
  const ymin = 1 - 0.35;
  return {
    ymin,
    ymax,
    x: (v) => M.left + (v / XMAX) * PLOT_W,
    y: (cards) => M.top + ((ymax - Math.log2(cards)) / (ymax - ymin)) * PLOT_H,
    yv: (v) => M.top + ((ymax - v) / (ymax - ymin)) * PLOT_H,
  };
}

function columnOf(level) {
  if (isPlaced(level)) return { start: levelIndex(level), width: 1 };
  if (level === "unclassified") return { start: NP_START, width: NOT_PLACED.unclassified };
  return { start: NP_START + NOT_PLACED.unclassified, width: NOT_PLACED["meta-evaluation"] };
}

// Spread dots that share a level and a count sideways inside their column; y stays exact.
function dotX(rows) {
  const groups = new Map();
  for (const row of rows) {
    const key = `${row.level}|${row.cards}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  for (const group of groups.values()) {
    group.sort((a, b) => a.name.localeCompare(b.name));
    const { start, width } = columnOf(group[0].level);
    const n = group.length;
    const step = Math.min(0.12, (0.78 * width) / Math.max(n, 1));
    group.forEach((row, k) => {
      row.x = start + width / 2 + (k - (n - 1) / 2) * step;
    });
  }
}

function dotColor(row) {
  if (!isPlaced(row.level)) return FAINT;
  if (isUnknown(row.level)) return PURPLE;
  const top = row.cards > Y_SPLIT;
  if (isExam(row.level)) return top ? RED : INK2;
  return top ? GREEN : BLUE;
}

// Measured with the chart's own font, so labels neither collide nor leave wide gaps.
const measure = document.createElement("canvas").getContext("2d");
function textWidth(text, size, bold) {
  if (!measure) return text.length * size * (bold ? 0.6 : 0.54);
  measure.font = `${bold ? 700 : 400} ${size}px Helvetica, Arial, sans-serif`;
  return measure.measureText(text).width;
}

function overlaps(a, b, pad = 1.5) {
  return !(a.x1 + pad < b.x0 || b.x1 + pad < a.x0 || a.y1 + pad < b.y0 || b.y1 + pad < a.y0);
}

// Greedy label placement in the order of the static figure: bold names first, then rare
// L5+ names, then the rest by card count. A label that finds no free spot is left off;
// its dot stays on the chart, clickable, with the name in its accessible label.
function placeLabels(rows, s, avoid) {
  const placed = [...avoid];
  for (const row of rows) {
    const cx = s.x(row.x);
    const cy = s.y(row.cards);
    placed.push({ x0: cx - 5, y0: cy - 5, x1: cx + 5, y1: cy + 5 });
  }
  const unit = PLOT_H / (s.ymax - s.ymin);
  const ySplit = s.y(Y_SPLIT);
  const offsets = [0, 0.06, -0.06, 0.12, -0.12, 0.18, -0.18, 0.25, -0.25, 0.32, -0.32];
  const candidates = [];
  for (const dy of offsets) {
    for (const [anchor, dx] of [["start", 0.09], ["end", -0.09], ["middle", 0]]) {
      if (anchor !== "middle" || dy) candidates.push([anchor, dx, dy]);
    }
  }
  const order = rows
    .filter((row) => isPlaced(row.level))
    .sort((a, b) =>
      (HERO.has(b.id) - HERO.has(a.id)) || (b.rare - a.rare) || (b.cards - a.cards) ||
      a.name.localeCompare(b.name));
  const labels = [];
  for (const row of order) {
    const hero = HERO.has(row.id);
    let size = hero ? 12.5 + 4 * Math.min(1, (row.cards - 4) / 55) : row.rare ? 10.5 : 10;
    const exam = isExam(row.level);
    const lo = s.x(exam ? 0 : X_SPLIT) + 2;
    const hi = s.x(exam ? X_SPLIT : SHOWN.length) - 2;
    const above = row.cards > Y_SPLIT;
    const cy = s.y(row.cards);
    let found = null;
    while (!found && size >= 8.5) {
      const width = textWidth(row.name, size, hero);
      for (const [anchor, dx, dy] of candidates) {
        const ax = s.x(row.x + dx);
        const ay = cy - dy * unit;
        const x0 = anchor === "start" ? ax : anchor === "end" ? ax - width : ax - width / 2;
        const box = { x0, x1: x0 + width, y0: ay - size * 0.55, y1: ay + size * 0.45 };
        const inside = box.x0 >= lo && box.x1 <= hi &&
          // SVG y grows downward: "above the split" means a smaller y.
          (above ? box.y1 < ySplit - 2 : box.y0 > ySplit + 2) && box.y0 > M.top &&
          box.y1 < M.top + PLOT_H;
        if (inside && !placed.some((p) => overlaps(box, p))) {
          found = { anchor, x: ax, y: ay, box, size };
          break;
        }
      }
      if (!found) size *= 0.9;
    }
    if (found) {
      placed.push(found.box);
      labels.push({ row, hero, ...found });
    }
  }
  return labels;
}

function callout(group, lines, at, anchorPoint, color, s, center = false) {
  const size = 12.5;
  const width = Math.max(...lines.map((line) => textWidth(line, size, false))) + 14;
  const height = lines.length * size * 1.2 + 10;
  const x0 = center ? at.x - width / 2 : at.x;
  const y0 = at.y - height / 2;
  const nearX = Math.min(Math.max(anchorPoint.x, x0), x0 + width);
  const nearY = Math.min(Math.max(anchorPoint.y, y0), y0 + height);
  group.append(svg("line", {
    x1: anchorPoint.x, y1: anchorPoint.y, x2: nearX, y2: nearY,
    stroke: color, "stroke-width": 0.9,
  }));
  group.append(svg("rect", {
    x: x0, y: y0, width, height, rx: 5, fill: "#fff", stroke: color, "stroke-width": 0.9,
  }));
  lines.forEach((line, i) => {
    group.append(svg("text", {
      x: center ? at.x : x0 + 7, y: y0 + 5 + size * (i + 0.85) * 1.2 - size * 0.2,
      "font-size": size, fill: INK, "text-anchor": center ? "middle" : "start",
    }, line));
  });
  return { x0: x0 - 4, y0: y0 - 4, x1: x0 + width + 4, y1: y0 + height + 4 };
}

function render() {
  const host = document.getElementById("bfe-chart");
  const data = state.data;
  if (!host || !data) return;
  const rows = data.benchmarks.map((row) => ({
    ...row,
    rare: isPlaced(row.level) && levelIndex(row.level) >= 5 && !HERO.has(row.id),
  }));
  const total = data.summary.model_cards;
  const s = scales(Math.max(...rows.map((row) => row.cards)));
  dotX(rows);

  const root = svg("svg", {
    viewBox: `0 0 ${W} ${H}`, class: "bfe-svg", role: "group",
    "aria-label": t("BFE level against model cards reporting each benchmark"),
  });
  const ys = s.y(Y_SPLIT);
  const top = M.top;
  const bottom = M.top + PLOT_H;
  const defs = svg("defs");
  const hatch = svg("pattern", {
    id: "bfe-hatch", width: 8, height: 8, patternUnits: "userSpaceOnUse",
    patternTransform: "rotate(45)",
  });
  hatch.append(svg("line", { x1: 0, y1: 0, x2: 0, y2: 8, stroke: GRID, "stroke-width": 1.4 }));
  defs.append(hatch);
  root.append(defs);

  const back = svg("g", { "aria-hidden": "true" });
  const rect = (x0, x1, y0, y1, fill, opacity) => back.append(svg("rect", {
    x: s.x(x0), y: y0, width: s.x(x1) - s.x(x0), height: y1 - y0, fill, "fill-opacity": opacity,
  }));
  rect(0, X_SPLIT, top, ys, RED, 0.065);
  rect(X_SPLIT, SHOWN.length, top, ys, GREEN, 0.065);
  rect(X_SPLIT, SHOWN.length, ys, bottom, BLUE, 0.045);
  rect(0, X_SPLIT, ys, bottom, INK2, 0.032);
  rect(9, 11, top, bottom, PURPLE, 0.045);
  rect(NP_START, XMAX, top, bottom, INK2, 0.03);
  back.append(svg("rect", {
    x: s.x(SHOWN.length), y: top, width: s.x(SHOWN.length + STRIP) - s.x(SHOWN.length),
    height: PLOT_H, fill: "url(#bfe-hatch)",
  }));
  for (let e = 1; e <= SHOWN.length; e += 1) {
    if (e === X_SPLIT || e === 9) continue;
    back.append(svg("line", {
      x1: s.x(e), x2: s.x(e), y1: top, y2: bottom, stroke: GRID, "stroke-dasharray": "2 3",
    }));
  }
  back.append(svg("line", {
    x1: s.x(NP_START + NOT_PLACED.unclassified), x2: s.x(NP_START + NOT_PLACED.unclassified),
    y1: top, y2: bottom, stroke: GRID, "stroke-dasharray": "2 3",
  }));
  back.append(svg("line", { x1: s.x(X_SPLIT), x2: s.x(X_SPLIT), y1: top, y2: bottom, stroke: INK, "stroke-width": 1.3 }));
  back.append(svg("line", { x1: s.x(0), x2: s.x(SHOWN.length + STRIP), y1: ys, y2: ys, stroke: INK, "stroke-width": 1.2 }));
  back.append(svg("line", {
    x1: s.x(9), x2: s.x(9), y1: top, y2: bottom, stroke: PURPLE, "stroke-opacity": 0.65,
    "stroke-dasharray": "4 3",
  }));
  root.append(back);

  // Axes and words.
  const words = svg("g", { "aria-hidden": "true" });
  const word = (x, y, text, attrs = {}) => words.append(svg("text", { x, y, ...attrs }, text));
  for (const c of [2, 3, 5, 10, 20, 40, 80]) {
    if (Math.log2(c) > s.ymax) continue;
    word(M.left - 9, s.y(c) + 4, String(c), { "font-size": 12, fill: INK2, "text-anchor": "end" });
    words.append(svg("line", { x1: M.left - 6, x2: M.left, y1: s.y(c), y2: s.y(c), stroke: INK2 }));
  }
  word(M.left - 40, top - 16, t("Model cards reporting benchmark (of {total}, log scale)", { total }), {
    "font-size": 13.5, "font-weight": 700, fill: INK,
  });
  SHOWN.forEach((level, i) => {
    const cx = s.x(i + 0.5);
    const color = i >= 9 ? PURPLE : INK;
    word(cx, bottom + 22, level, { "font-size": 15, "font-weight": 700, fill: color, "text-anchor": "middle" });
    const name = zh() ? [levelName(level)] : AXIS_NAMES[level];
    name.forEach((line, k) => word(cx, bottom + 42 + k * 13, line, {
      "font-size": 11, fill: INK2, "text-anchor": "middle",
    }));
  });
  const stripX = s.x(SHOWN.length + STRIP / 2);
  // "|" breaks lines inside one translatable string.
  const stripLines = t("L11–L12|chaotic /|Laplace||none").split("|");
  words.append(svg("rect", {
    x: stripX - 34, y: (top + bottom) / 2 - 46, width: 68, height: 86, fill: "#fff",
  }));
  stripLines.forEach((line, k) => word(stripX, (top + bottom) / 2 - 30 + k * 15, line, {
    "font-size": 11.5, fill: INK2, "text-anchor": "middle",
  }));
  const npUncl = rows.filter((row) => row.level === "unclassified").length;
  const npMeta = rows.filter((row) => row.level === "meta-evaluation").length;
  [[NP_START, NOT_PLACED.unclassified, [...t("No level:|not enough|evidence").split("|"), `(${npUncl})`]],
   [NP_START + NOT_PLACED.unclassified, NOT_PLACED["meta-evaluation"], [...t("Composite|index").split("|"), `(${npMeta})`]]]
    .forEach(([start, width, lines]) => {
      lines.forEach((line, k) => word(s.x(start + width / 2), bottom + 20 + k * 13, line, {
        "font-size": 11, fill: INK2, "text-anchor": "middle",
      }));
    });
  const band = bottom + 104;
  word(s.x(X_SPLIT / 2), band, t("← EXAM: single known answer (L0–L2)"), {
    "font-size": 13.5, "font-weight": 700, fill: INK, "text-anchor": "middle",
  });
  word(s.x(X_SPLIT + 3), band, t("WORK & RESEARCH (L3–L8) →"), {
    "font-size": 13.5, "font-weight": 700, fill: INK, "text-anchor": "middle",
  });
  word(s.x(10), band, t("UNKNOWN (L9–L10)"), {
    "font-size": 12.5, "font-weight": 700, fill: PURPLE, "text-anchor": "middle",
  });
  const corners = [];
  const corner = (x, y, lines, color, anchor) => {
    lines.forEach((line, k) => word(x, y + k * 16, line, {
      "font-size": 14, "font-weight": 700, fill: color, "text-anchor": anchor,
    }));
    const width = Math.max(...lines.map((line) => textWidth(line, 14, true)));
    const x0 = anchor === "end" ? x - width : x;
    corners.push({ x0: x0 - 4, x1: x0 + width + 4, y0: y - 14, y1: y + lines.length * 16 });
  };
  corner(s.x(0.09), top + 22, [t("EXAMS"), t("IN 5+ CARDS")], RED, "start");
  corner(s.x(8.92), top + 22, [t("WORK & RESEARCH"), t("IN 5+ CARDS")], GREEN, "end");
  corner(s.x(8.92), ys + 24, [t("WORK & RESEARCH"), t("IN 2–4 CARDS")], BLUE, "end");
  corner(s.x(0.09), ys + 24, [t("EXAMS"), t("IN 2–4 CARDS")], INK2, "start");
  root.append(words);

  // Callouts, computed from the data rather than typed in.
  const notes = svg("g", { "aria-hidden": "true" });
  const avoid = [...corners];
  const byId = Object.fromEntries(rows.map((row) => [row.id, row]));
  const tb = byId.terminal_bench;
  const placedRows = rows.filter((row) => isPlaced(row.level));
  const mostReported = placedRows.reduce((a, b) => (b.cards > a.cards ? b : a), placedRows[0]);
  if (mostReported && tb === mostReported) {
    avoid.push(callout(notes, [t("Most reported overall:"),
      t("{name} ({level}), {count}/{total} cards", { name: tb.name, level: tb.level, count: tb.cards, total })],
    { x: s.x(5.55), y: s.yv(Math.log2(tb.cards) - 0.35) }, { x: s.x(tb.x), y: s.y(tb.cards) }, INK2, s));
  }
  const gdp = byId.gdpval;
  const l5 = rows.filter((row) => row.level === "L5").length;
  if (gdp && gdp.level === "L5") {
    avoid.push(callout(notes, [t("{count} L5 whole-job benchmarks", { count: l5 }),
      t("(led by {name}, {count}/{total} cards)", { name: gdp.name, count: gdp.cards, total })],
    { x: s.x(6.2), y: s.yv(Math.log2(gdp.cards) - 0.18) }, { x: s.x(gdp.x), y: s.y(gdp.cards) }, INK2, s));
  }
  const l10 = rows.filter((row) => row.level === "L10");
  const fb = byId.forecastbench;
  if (fb && fb.level === "L10" && l10.every((row) => row.cards === fb.cards)) {
    avoid.push(callout(notes, [t("Only {count} test", { count: l10.length }), t("unknown answers"),
      t("(L10, {count} cards each)", { count: fb.cards })],
    { x: s.x(10), y: s.y(3.3) }, { x: s.x(fb.x), y: s.y(fb.cards) - 6 }, PURPLE, s, true));
  }
  root.append(notes);

  // Labels, then dots on top so a label never hides a mark.
  const labelLayer = svg("g", { class: "bfe-labels", "aria-hidden": "true" });
  for (const label of placeLabels(rows, s, avoid)) {
    const node = svg("text", {
      x: label.x, y: label.y + label.size * 0.35, "font-size": label.size.toFixed(1),
      "font-weight": label.hero ? 700 : 400, fill: label.hero || label.row.rare ? INK : FAINT,
      "text-anchor": label.anchor, "data-bfe-label": label.row.id,
    }, label.row.name);
    labelLayer.append(node);
  }
  root.append(labelLayer);

  const dots = svg("g", { class: "bfe-dots" });
  const ordered = [...rows].sort((a, b) => HERO.has(a.id) - HERO.has(b.id));
  for (const row of ordered) {
    const hero = HERO.has(row.id);
    const placed = isPlaced(row.level);
    const levelText = placed ? `${row.level} ${levelName(row.level)}` :
      row.level === "unclassified" ? t("not enough evidence to level") : t("composite index");
    const group = svg("g", {
      class: "bfe-dot", tabindex: 0, role: "button", "data-bfe-point": row.id,
      "aria-label": t("{name}, {level}, {count} of {total} cards", {
        name: row.name, level: levelText, count: row.cards, total,
      }),
      "aria-pressed": "false",
    });
    const cx = s.x(row.x);
    const cy = s.y(row.cards);
    group.append(svg("circle", {
      cx, cy, r: 12, fill: "transparent", class: "bfe-hit",
    }));
    group.append(svg("circle", {
      cx, cy, r: placed ? (hero ? 6.3 : 4.6) : 3.8, "data-bfe-anchor": "",
      fill: placed ? dotColor(row) : "#fff", stroke: placed ? "#fff" : FAINT,
      "stroke-width": placed ? 1.1 : 1.3, "fill-opacity": placed ? (hero ? 0.95 : 0.7) : 1,
      class: "bfe-mark",
    }));
    group.addEventListener("click", (event) => {
      event.stopPropagation();
      select(state.selected === row.id ? null : row.id, { focusPanel: event.detail === 0 });
    });
    // Mouse and keyboard readers see the name at once; touch readers tap for the panel instead.
    group.addEventListener("pointerenter", (event) => {
      if (event.pointerType !== "touch") showTip(row, levelText, total, group);
    });
    group.addEventListener("pointerleave", hideTip);
    group.addEventListener("focus", () => showTip(row, levelText, total, group));
    group.addEventListener("blur", hideTip);
    group.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        group.dispatchEvent(new MouseEvent("click", { bubbles: true }));
      } else if (event.key === "Escape") {
        select(null);
      }
    });
    dots.append(group);
  }
  root.append(dots);
  enableNearestTouchTargets(root, "[data-bfe-point]", "[data-bfe-anchor]");
  const tip = el("div", { class: "bfe-tip", id: "bfe-tip", role: "tooltip", hidden: "" });
  host.replaceChildren(root, tip);
  applyState();
}

function showTip(row, levelText, total, group) {
  const host = document.getElementById("bfe-chart");
  const tip = document.getElementById("bfe-tip");
  const mark = group.querySelector(".bfe-mark");
  if (!host || !tip || !mark) return;
  const labs = [...row.organizations];
  const shown = labs.slice(0, 3).join(", ") + (labs.length > 3 ? ` +${labs.length - 3}` : "");
  tip.replaceChildren(
    el("strong", {}, [row.name]),
    el("span", {}, [levelText]),
    el("span", {}, [t("{count} of {total} cards", { count: row.cards, total })]),
    el("span", { class: "bfe-tip-labs" }, [shown]),
  );
  tip.hidden = false;
  const hb = host.getBoundingClientRect();
  const mb = mark.getBoundingClientRect();
  const half = tip.offsetWidth / 2;
  const x = Math.min(Math.max(mb.left + mb.width / 2 - hb.left, half + 4), host.clientWidth - half - 4);
  const below = mb.top - hb.top < tip.offsetHeight + 16;
  tip.style.left = `${x}px`;
  tip.style.top = `${below ? mb.bottom - hb.top + 8 : mb.top - hb.top - 8}px`;
  tip.classList.toggle("is-below", below);
}

function hideTip() {
  const tip = document.getElementById("bfe-tip");
  if (tip) tip.hidden = true;
}

function labsOf(row) {
  return new Set(row.organizations);
}

function applyState() {
  const data = state.data;
  if (!data) return;
  const rows = Object.fromEntries(data.benchmarks.map((row) => [row.id, row]));
  document.querySelectorAll("[data-bfe-point]").forEach((node) => {
    const row = rows[node.dataset.bfePoint];
    const dim = state.lab && !labsOf(row).has(state.lab);
    node.classList.toggle("is-dim", Boolean(dim));
    node.classList.toggle("is-selected", state.selected === row.id);
    node.classList.toggle("is-highlight", state.highlight === row.id);
    node.setAttribute("aria-pressed", String(state.selected === row.id));
  });
  document.querySelectorAll("[data-bfe-label]").forEach((node) => {
    const row = rows[node.dataset.bfeLabel];
    node.classList.toggle("is-dim", Boolean(state.lab && !labsOf(row).has(state.lab)));
  });
  renderLabShare();
  renderPanel();
}

function renderLabShare() {
  const host = document.getElementById("bfe-lab-share");
  const data = state.data;
  if (!host || !data) return;
  if (!state.lab) {
    host.hidden = true;
    host.replaceChildren();
    return;
  }
  const mine = data.benchmarks.filter((row) => row.organizations.includes(state.lab));
  const placed = mine.filter((row) => isPlaced(row.level));
  const exam = placed.filter((row) => isExam(row.level));
  const percent = placed.length ? Math.round((100 * exam.length) / placed.length) : 0;
  const cards = data.cards_by_organization[state.lab] ?? 0;
  host.hidden = false;
  host.replaceChildren(
    el("strong", { text: state.lab }),
    document.createTextNode(" "),
    document.createTextNode(t(
      "{cards} cards, reporting {count} of these benchmarks. Of the {placed} with a level, {exam} ({percent}%) only score a known answer; across all labs it is {overall}%.",
      {
        cards, count: mine.length, placed: placed.length, exam: exam.length, percent,
        overall: data.summary.exam_percent,
      },
    )),
  );
}

function panelLevel(row) {
  if (isPlaced(row.level)) return t("BFE {level} · {name}", { level: row.level, name: levelName(row.level) });
  if (row.level === "unclassified") return t("BFE: not enough evidence to level");
  return t("BFE: composite index");
}

function renderPanel() {
  const panel = document.getElementById("bfe-panel");
  const data = state.data;
  if (!panel || !data) return;
  const row = data.benchmarks.find((item) => item.id === state.selected);
  if (!row) {
    panel.hidden = true;
    panel.replaceChildren();
    return;
  }
  const total = data.summary.model_cards;
  const close = el("button", {
    type: "button", class: "secondary-link bfe-panel-close", "aria-label": t("Close"),
  }, [document.createTextNode("×")]);
  close.addEventListener("click", () => select(null, { restoreFocus: true }));
  const facts = el("dl", { class: "bfe-panel-facts" }, [
    el("dt", { text: t("Cards reporting it") }),
    el("dd", {}, [el("strong", { text: String(row.cards) }), document.createTextNode(` ${t("of {total}", { total })}`)]),
    el("dt", { text: t("Labs") }),
    el("dd", { text: row.organizations.join(", ") }),
    el("dt", { text: t("Why this level") }),
    el("dd", { text: row.rationale }),
    el("dt", { text: t("Source the labeller read") }),
    // Label data is model output: only http(s) sources become links, so a javascript: URL cannot run.
    el("dd", {}, [/^https?:\/\//i.test(row.evidence_url || "")
      ? el("a", { href: row.evidence_url, rel: "noopener", text: row.evidence_title || row.evidence_url })
      : document.createTextNode(row.evidence_title || row.evidence_url || "")]),
  ]);
  const actions = el("p", { class: "bfe-panel-actions" });
  if (row.page) actions.append(el("a", { href: row.page, text: t("Benchmark page →") }));
  panel.hidden = false;
  panel.replaceChildren(
    el("div", { class: "bfe-panel-head" }, [
      el("div", {}, [
        el("h2", { class: "bfe-panel-title", id: "bfe-panel-title", tabindex: -1, text: row.name }),
        el("p", { class: `bfe-badge bfe-badge-${isPlaced(row.level) ? "level" : "none"}`, text: panelLevel(row) }),
      ]),
      close,
    ]),
    facts,
    el("p", { class: "bfe-muted", text: t("Labelled by {labeller} from the benchmark's own source; not human-audited.", { labeller: data.labeller }) }),
    actions,
  );
}

function select(id, { focusPanel = false, restoreFocus = false } = {}) {
  const previous = state.selected;
  state.selected = id;
  applyState();
  if (id) {
    const panel = document.getElementById("bfe-panel");
    const rect = panel?.getBoundingClientRect();
    // The page reserves this strip for the consent bar on a phone (#1475).
    const reserved = parseFloat(getComputedStyle(document.documentElement).scrollPaddingBottom) || 0;
    if (rect && (rect.top > window.innerHeight - reserved - 80 || rect.bottom < 0)) {
      panel.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
    if (focusPanel) document.getElementById("bfe-panel-title")?.focus();
  } else if (restoreFocus && previous) {
    document.querySelector(`[data-bfe-point="${CSS.escape(previous)}"]`)?.focus();
  }
}

function writeUrl() {
  const url = new URL(window.location.href);
  if (state.lab) url.searchParams.set("lab", state.lab);
  else url.searchParams.delete("lab");
  window.history.replaceState(null, "", url);
}

function renderHeadline() {
  const data = state.data;
  if (!data) return;
  const sm = data.summary;
  const k = sm.unknown_labs.length;
  const join = (items) => items.join(zh() ? "、" : " and ");
  const title = document.getElementById("bfe-title");
  const counts = document.getElementById("bfe-subtitle-counts");
  const unknown = document.getElementById("bfe-subtitle-unknown");
  if (title) {
    title.textContent = t(
      k === 1
        ? "AI labs grade their models on exams. Only {k} of {n} labs tests answers nobody knows yet."
        : "AI labs grade their models on exams. Only {k} of {n} labs test answers nobody knows yet.",
      { k, n: sm.organizations },
    );
  }
  if (counts) {
    counts.textContent = t(
      "{benchmarks} benchmarks across {cards} AI model cards from {labs} labs. Of the {placed} we could place, {exam} ({percent}%) only score a known answer.",
      { benchmarks: sm.benchmarks, cards: sm.model_cards, labs: sm.organizations, placed: sm.placed, exam: sm.exam, percent: sm.exam_percent },
    );
  }
  if (unknown && sm.unknown_names.length <= 2 && sm.unknown_labs.length <= 2) {
    unknown.textContent = t(
      "The {count} that test unknown answers, {names}, appear only in {labs}'s cards.",
      { count: sm.unknown, names: join(sm.unknown_names), labs: join(sm.unknown_labs) },
    );
  }
}

function matchSearch(query) {
  const q = query.trim().toLowerCase();
  if (!q) return null;
  const rows = state.data.benchmarks;
  const exact = rows.find((row) => row.name.toLowerCase() === q || row.id === q);
  if (exact) return exact;
  const prefix = rows.filter((row) => row.name.toLowerCase().startsWith(q));
  if (prefix.length === 1) return prefix[0];
  const inside = rows.filter((row) => row.name.toLowerCase().includes(q));
  return inside.length === 1 ? inside[0] : null;
}

function bindControls() {
  const lab = document.getElementById("bfe-lab");
  const search = document.getElementById("bfe-search");
  const status = document.getElementById("bfe-status");
  const param = new URLSearchParams(window.location.search).get("lab") || "";
  if (lab) {
    const known = Object.hasOwn(state.data.cards_by_organization, param);
    state.lab = known ? param : "";
    lab.value = state.lab;
    if (param && !known && status) status.textContent = t("No lab named “{lab}” in these cards.", { lab: param });
    lab.addEventListener("change", () => {
      state.lab = lab.value;
      writeUrl();
      applyState();
    });
  }
  if (search) {
    // Typing only highlights; Enter or leaving the field opens the panel, so on a phone the
    // page does not scroll the search box away mid-word.
    const onSearch = (event) => {
      const row = matchSearch(search.value);
      state.highlight = row ? row.id : null;
      if (status) {
        status.textContent = search.value.trim() && !row
          ? t("No single benchmark matches “{query}”.", { query: search.value.trim() })
          : "";
      }
      if (row && event.type === "change") select(row.id);
      else applyState();
    };
    search.addEventListener("input", onSearch);
    search.addEventListener("change", onSearch);
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.selected) select(null, { restoreFocus: true });
  });
}

async function start() {
  const article = document.querySelector("[data-bfe-data]");
  const status = document.getElementById("bfe-status");
  if (!article) return;
  try {
    const response = await fetch(article.dataset.bfeData);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.data = await response.json();
  } catch (error) {
    console.error("BFE data failed to load", error);
    if (status) status.textContent = t("The chart data did not load. The static figure is below.");
    const host = document.getElementById("bfe-chart");
    if (host) {
      host.replaceChildren(el("img", {
        src: "/assets/bfe-quadrant.png", alt: t("BFE chart"), width: 2500, height: 2480,
      }));
    }
    return;
  }
  bindControls();
  render();
  renderHeadline();
  // blog.js switches the language by setting <html lang>; redraw in the new language.
  new MutationObserver(() => {
    render();
    renderHeadline();
  }).observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
}

start();
