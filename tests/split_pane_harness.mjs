// Behavioral checks for the homepage Today split-pane divider (issue #920):
// mouse drag, touch drag, keyboard controls, minimum widths, persistence,
// zero load-time mutation when pre-applied, and no-op behavior on narrow screens.
import assert from "node:assert/strict";

import {
  DEFAULT_SPLIT_PCT,
  MAX_SPLIT_PCT,
  MIN_LEFT_PX,
  MIN_RIGHT_PX,
  MIN_SPLIT_PCT,
  SPLIT_STORAGE_KEY,
  clampSplit,
  initSplitPane,
  readSavedSplit,
  splitBounds,
} from "../site/assets/split-pane.js";

function makeEventTarget() {
  const listeners = new Map();
  return {
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      listeners.get(type)?.delete(fn);
    },
    dispatch(type, event = {}) {
      let prevented = false;
      const payload = {
        type,
        preventDefault() {
          prevented = true;
        },
        ...event,
      };
      for (const fn of listeners.get(type) || []) fn(payload);
      return prevented;
    },
  };
}

function makeStyle() {
  const props = new Map();
  const writes = [];
  return {
    props,
    writes,
    setProperty(name, value) {
      props.set(name, String(value));
      writes.push([name, String(value)]);
    },
    getPropertyValue(name) {
      return props.get(name) || "";
    },
    removeProperty(name) {
      props.delete(name);
      writes.push([name, null]);
    },
  };
}

function makeStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
    dump: () => Object.fromEntries(map.entries()),
  };
}

function makeHarness({
  gridLeft = 24,
  gridWidth = 1232,
  dividerWidth = 32,
  stacked = false,
  storage = makeStorage(),
  preappliedLeft = null,
} = {}) {
  const win = makeEventTarget();
  const mq = makeEventTarget();
  mq.matches = stacked;
  win.matchMedia = () => mq;
  win.getComputedStyle = () => ({ display: mq.matches ? "none" : "flex" });

  const rootStyle = makeStyle();
  if (preappliedLeft !== null) {
    rootStyle.props.set("--today-split-left", `${preappliedLeft}fr`);
    rootStyle.props.set("--today-split-right", `${100 - preappliedLeft}fr`);
  }
  const classes = new Set();
  const root = {
    style: rootStyle,
    classList: {
      add: (c) => classes.add(c),
      remove: (c) => classes.delete(c),
      has: (c) => classes.has(c),
    },
  };

  const attrs = new Map();
  const captured = new Set();
  const divider = {
    ...makeEventTarget(),
    dataset: {},
    setAttribute: (k, v) => attrs.set(k, String(v)),
    getAttribute: (k) => attrs.get(k) ?? null,
    getBoundingClientRect: () => ({ width: dividerWidth }),
    setPointerCapture: (id) => captured.add(id),
    hasPointerCapture: (id) => captured.has(id),
    releasePointerCapture: (id) => captured.delete(id),
  };

  const grid = {
    getBoundingClientRect: () => ({ left: gridLeft, width: gridWidth }),
  };

  const api = initSplitPane({ grid, divider, root, win, storage });
  return { api, win, mq, root, rootStyle, divider, attrs, storage, classes };
}

// 1. Bounds math enforces both pixel minimums and percentage clamps.
{
  const available = 1200;
  const bounds = splitBounds(available);
  assert.equal(bounds.min, (MIN_LEFT_PX / available) * 100);
  assert.equal(bounds.max, ((available - MIN_RIGHT_PX) / available) * 100);
  assert.equal(clampSplit(5, available), 30);
  assert.equal(clampSplit(95, available), 73.3);
  assert.equal(clampSplit(NaN, available), DEFAULT_SPLIT_PCT);

  // Very wide screen still stays inside percentage limits.
  const wideBounds = splitBounds(3000);
  assert.equal(wideBounds.min, MIN_SPLIT_PCT);
  assert.equal(wideBounds.max, MAX_SPLIT_PCT);
}

// 2. Fresh load does not mutate layout CSS properties (no layout shift).
{
  const h = makeHarness();
  assert.equal(h.rootStyle.writes.length, 0);
  assert.equal(h.attrs.get("aria-valuenow"), "60");
  assert.equal(h.attrs.get("aria-valuemin"), "30");
  assert.equal(h.attrs.get("aria-valuemax"), "73");
}

// 3. Mouse drag resizes left/right, enforces min widths, and persists on release.
{
  const h = makeHarness({ gridLeft: 0, gridWidth: 1232, dividerWidth: 32 });
  // Non-primary mouse button is ignored.
  h.divider.dispatch("pointerdown", { pointerType: "mouse", button: 2, pointerId: 1, clientX: 736 });
  assert.equal(h.divider.dataset.dragging, undefined);

  // Primary drag to 40% (leftWidth = 480 -> clientX = 480 + 16 = 496).
  h.divider.dispatch("pointerdown", { pointerType: "mouse", button: 0, pointerId: 1, clientX: 736 });
  assert.equal(h.divider.dataset.dragging, "true");
  assert.equal(h.classes.has("is-resizing-split"), true);

  h.win.dispatch("pointermove", { pointerType: "mouse", pointerId: 1, clientX: 496 });
  assert.equal(h.rootStyle.getPropertyValue("--today-split-left"), "40fr");
  assert.equal(h.rootStyle.getPropertyValue("--today-split-right"), "60fr");
  assert.equal(h.attrs.get("aria-valuenow"), "40");
  // Not persisted until drag finishes.
  assert.equal(h.storage.getItem(SPLIT_STORAGE_KEY), null);

  // Trying to drag past min-left clamps at 30% (360px / 1200px).
  h.win.dispatch("pointermove", { pointerType: "mouse", pointerId: 1, clientX: 10 });
  assert.equal(h.attrs.get("aria-valuenow"), "30");

  // Drag to 45% (540 + 16 = 556) and release.
  h.win.dispatch("pointermove", { pointerType: "mouse", pointerId: 1, clientX: 556 });
  h.win.dispatch("pointerup", { pointerType: "mouse", pointerId: 1, clientX: 556 });
  assert.equal(h.divider.dataset.dragging, undefined);
  assert.equal(h.classes.has("is-resizing-split"), false);
  assert.equal(h.storage.getItem(SPLIT_STORAGE_KEY), "45");
}

// 4. Touch drag works identically via PointerEvent with pointerType "touch".
{
  const h = makeHarness({ gridLeft: 0, gridWidth: 1232, dividerWidth: 32 });
  h.divider.dispatch("pointerdown", { pointerType: "touch", pointerId: 7, clientX: 736 });
  h.win.dispatch("pointermove", { pointerType: "touch", pointerId: 7, clientX: 856 });
  h.win.dispatch("pointerup", { pointerType: "touch", pointerId: 7, clientX: 856 });
  assert.equal(h.attrs.get("aria-valuenow"), "70");
  assert.equal(h.storage.getItem(SPLIT_STORAGE_KEY), "70");
}

// 5. Keyboard controls (ArrowLeft/Right, Shift, Home, End, Enter) and double-click reset.
{
  const h = makeHarness({ gridLeft: 0, gridWidth: 1232, dividerWidth: 32 });
  assert.equal(h.divider.dispatch("keydown", { key: "ArrowLeft" }), true);
  assert.equal(h.attrs.get("aria-valuenow"), "58");
  assert.equal(h.storage.getItem(SPLIT_STORAGE_KEY), "58");

  h.divider.dispatch("keydown", { key: "ArrowRight", shiftKey: true });
  assert.equal(h.attrs.get("aria-valuenow"), "63");

  h.divider.dispatch("keydown", { key: "Home" });
  assert.equal(h.attrs.get("aria-valuenow"), "30");

  h.divider.dispatch("keydown", { key: "End" });
  assert.equal(h.attrs.get("aria-valuenow"), "73");

  h.divider.dispatch("keydown", { key: "Enter" });
  assert.equal(h.attrs.get("aria-valuenow"), "60");
  assert.equal(h.storage.getItem(SPLIT_STORAGE_KEY), null);
  assert.equal(h.rootStyle.getPropertyValue("--today-split-left"), "");

  h.divider.dispatch("keydown", { key: "ArrowLeft" });
  assert.equal(h.attrs.get("aria-valuenow"), "58");
  h.divider.dispatch("dblclick", {});
  assert.equal(h.attrs.get("aria-valuenow"), "60");
  assert.equal(h.storage.getItem(SPLIT_STORAGE_KEY), null);
}

// 6. Returning visitor with pre-applied inline script gets zero extra CSS writes.
{
  const storage = makeStorage({ [SPLIT_STORAGE_KEY]: "42" });
  const h = makeHarness({ storage, preappliedLeft: 42 });
  assert.equal(h.rootStyle.writes.length, 0);
  assert.equal(h.attrs.get("aria-valuenow"), "42");
}

// 7. Invalid or throwing storage is ignored cleanly.
{
  assert.equal(readSavedSplit(makeStorage({ [SPLIT_STORAGE_KEY]: "999" })), null);
  assert.equal(readSavedSplit(makeStorage({ [SPLIT_STORAGE_KEY]: "abc" })), null);
  const brokenStorage = {
    getItem() {
      throw new Error("denied");
    },
    setItem() {
      throw new Error("denied");
    },
    removeItem() {
      throw new Error("denied");
    },
  };
  const h = makeHarness({ storage: brokenStorage });
  h.divider.dispatch("keydown", { key: "ArrowLeft" });
  assert.equal(h.attrs.get("aria-valuenow"), "58");
}

// 8. Narrow / stacked layout does nothing on drag, keyboard, or double-click.
{
  const h = makeHarness({ stacked: true });
  const preventedDown = h.divider.dispatch("pointerdown", {
    pointerType: "mouse",
    button: 0,
    pointerId: 1,
    clientX: 200,
  });
  assert.equal(preventedDown, false);
  assert.equal(h.divider.dataset.dragging, undefined);

  const preventedKey = h.divider.dispatch("keydown", { key: "ArrowLeft" });
  assert.equal(preventedKey, false);
  assert.equal(h.attrs.get("aria-valuenow"), "60");
  assert.equal(h.rootStyle.writes.length, 0);
}

console.log("split pane harness ok");
