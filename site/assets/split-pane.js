// Resizable two-column split for the Today view (issue #920).
// Desktop uses a 3-track CSS grid: left pane, 2rem divider gutter, right pane.
// Changing --today-split-left / --today-split-right on :root resizes both
// panes without adding a library or altering the stacked mobile layout.

export const SPLIT_STORAGE_KEY = "benchmark-radar:today-split";
export const DEFAULT_SPLIT_PCT = 60;
export const MIN_SPLIT_PCT = 20;
export const MAX_SPLIT_PCT = 80;
export const MIN_LEFT_PX = 360;
export const MIN_RIGHT_PX = 320;
export const STACKED_MEDIA_QUERY = "(max-width: 1050px)";
export const KEYBOARD_STEP_PCT = 2;
export const KEYBOARD_LARGE_STEP_PCT = 5;

function roundTenths(value) {
  return Math.round(value * 10) / 10;
}

export function splitBounds(availableWidth) {
  if (!Number.isFinite(availableWidth) || availableWidth <= 0) {
    return { min: MIN_SPLIT_PCT, max: MAX_SPLIT_PCT };
  }
  if (availableWidth <= MIN_LEFT_PX + MIN_RIGHT_PX) {
    return { min: DEFAULT_SPLIT_PCT, max: DEFAULT_SPLIT_PCT };
  }
  const min = Math.max(MIN_SPLIT_PCT, (MIN_LEFT_PX / availableWidth) * 100);
  const max = Math.min(MAX_SPLIT_PCT, ((availableWidth - MIN_RIGHT_PX) / availableWidth) * 100);
  if (min > max) {
    return { min: DEFAULT_SPLIT_PCT, max: DEFAULT_SPLIT_PCT };
  }
  return { min, max };
}

export function clampSplit(pct, availableWidth) {
  const value = Number(pct);
  if (!Number.isFinite(value)) return DEFAULT_SPLIT_PCT;
  const { min, max } = splitBounds(availableWidth);
  return roundTenths(Math.min(max, Math.max(min, value)));
}

function defaultStorage(win) {
  try {
    return win?.localStorage || null;
  } catch (_) {
    return null;
  }
}

export function readSavedSplit(storage) {
  if (!storage) return null;
  try {
    const raw = storage.getItem(SPLIT_STORAGE_KEY);
    if (raw === null || raw === "") return null;
    const value = Number(raw);
    if (!Number.isFinite(value) || value < MIN_SPLIT_PCT || value > MAX_SPLIT_PCT) {
      return null;
    }
    return roundTenths(value);
  } catch (_) {
    return null;
  }
}

export function writeSavedSplit(pct, storage) {
  if (!storage) return;
  try {
    if (pct === null || pct === DEFAULT_SPLIT_PCT) {
      storage.removeItem(SPLIT_STORAGE_KEY);
    } else {
      storage.setItem(SPLIT_STORAGE_KEY, String(roundTenths(pct)));
    }
  } catch (_) {
    // Private browsing or quota errors must not break dragging.
  }
}

export function initSplitPane({
  grid,
  divider,
  root = typeof document !== "undefined" ? document.documentElement : null,
  win = typeof window !== "undefined" ? window : null,
  storage = defaultStorage(win),
} = {}) {
  if (!grid || !divider || !root) return null;

  const mediaQuery = win?.matchMedia?.(STACKED_MEDIA_QUERY) || null;
  const isStacked = () => {
    if (mediaQuery?.matches) return true;
    const computed = win?.getComputedStyle?.(divider);
    return computed?.display === "none";
  };

  const measureAvailable = () => {
    const gridRect = grid.getBoundingClientRect?.();
    const dividerRect = divider.getBoundingClientRect?.();
    if (!gridRect || gridRect.width <= 0) return 0;
    const dividerWidth = dividerRect && dividerRect.width > 0 ? dividerRect.width : 32;
    return Math.max(0, gridRect.width - dividerWidth);
  };

  let storedPct = readSavedSplit(storage);
  let currentPct = storedPct ?? DEFAULT_SPLIT_PCT;

  const setCssVariables = (pct) => {
    const left = roundTenths(pct);
    const right = roundTenths(100 - left);
    root.style.setProperty("--today-split-left", `${left}fr`);
    root.style.setProperty("--today-split-right", `${right}fr`);
  };

  const syncAria = (pct = currentPct) => {
    const available = measureAvailable();
    const { min, max } = splitBounds(available);
    const ariaMin = Math.ceil(min);
    const ariaMax = Math.floor(max);
    const clamped = clampSplit(pct, available);
    const ariaNow = Math.min(ariaMax, Math.max(ariaMin, Math.round(clamped)));
    divider.setAttribute("aria-valuemin", String(ariaMin));
    divider.setAttribute("aria-valuemax", String(ariaMax));
    divider.setAttribute("aria-valuenow", String(ariaNow));
    return clamped;
  };

  const applySplit = (pct, { persist = false } = {}) => {
    const clamped = clampSplit(pct, measureAvailable());
    currentPct = clamped;
    setCssVariables(clamped);
    syncAria(clamped);
    if (persist) {
      storedPct = clamped === DEFAULT_SPLIT_PCT ? null : clamped;
      writeSavedSplit(storedPct, storage);
    }
    return clamped;
  };

  const resetSplit = () => {
    currentPct = DEFAULT_SPLIT_PCT;
    storedPct = null;
    root.style.removeProperty("--today-split-left");
    root.style.removeProperty("--today-split-right");
    syncAria(DEFAULT_SPLIT_PCT);
    writeSavedSplit(null, storage);
    return DEFAULT_SPLIT_PCT;
  };

  // Preserve first-paint layout: only set CSS variables here when a saved
  // split exists and the inline head script did not already apply it.
  if (storedPct !== null && !root.style.getPropertyValue("--today-split-left")) {
    setCssVariables(storedPct);
  }
  syncAria(currentPct);

  let dragging = false;
  let activePointerId = null;
  let dragStartGridRect = null;
  let dragStartDividerWidth = 32;

  const stopDragging = ({ persist = true } = {}) => {
    if (!dragging) return;
    dragging = false;
    const pointerId = activePointerId;
    activePointerId = null;
    dragStartGridRect = null;
    delete divider.dataset.dragging;
    root.classList?.remove("is-resizing-split");
    if (pointerId !== null) {
      try {
        if (divider.hasPointerCapture?.(pointerId)) {
          divider.releasePointerCapture(pointerId);
        }
      } catch (_) {
        // Ignore if capture was already released.
      }
    }
    if (persist) {
      storedPct = currentPct === DEFAULT_SPLIT_PCT ? null : currentPct;
      writeSavedSplit(storedPct, storage);
    }
  };

  const updateFromClientX = (clientX) => {
    if (!dragStartGridRect || dragStartGridRect.width <= 0) return;
    const available = dragStartGridRect.width - dragStartDividerWidth;
    if (available <= 0) return;
    const leftWidth = clientX - dragStartGridRect.left - dragStartDividerWidth / 2;
    const rawPct = (leftWidth / available) * 100;
    applySplit(rawPct, { persist: false });
  };

  const onPointerDown = (event) => {
    if (isStacked()) return;
    if (event.pointerType === "mouse" && event.button !== 0) return;
    event.preventDefault();
    const gridRect = grid.getBoundingClientRect?.();
    if (!gridRect || gridRect.width <= 0) return;
    const dividerRect = divider.getBoundingClientRect?.();
    dragStartGridRect = gridRect;
    dragStartDividerWidth = dividerRect && dividerRect.width > 0 ? dividerRect.width : 32;
    dragging = true;
    activePointerId = event.pointerId ?? null;
    divider.dataset.dragging = "true";
    root.classList?.add("is-resizing-split");
    if (activePointerId !== null) {
      try {
        divider.setPointerCapture?.(activePointerId);
      } catch (_) {
        // Synthetic events or browsers without capture fall back to window listeners.
      }
    }
  };

  const onPointerMove = (event) => {
    if (!dragging) return;
    if (activePointerId !== null && event.pointerId !== undefined && event.pointerId !== activePointerId) {
      return;
    }
    if (isStacked()) {
      stopDragging({ persist: false });
      return;
    }
    updateFromClientX(event.clientX);
  };

  const onPointerUp = (event) => {
    if (!dragging) return;
    if (activePointerId !== null && event.pointerId !== undefined && event.pointerId !== activePointerId) {
      return;
    }
    stopDragging({ persist: true });
  };

  const onKeyDown = (event) => {
    if (isStacked()) return;
    const available = measureAvailable();
    const { min, max } = splitBounds(available);
    const effective = clampSplit(currentPct, available);
    const step = event.shiftKey ? KEYBOARD_LARGE_STEP_PCT : KEYBOARD_STEP_PCT;

    if (event.key === "ArrowLeft") {
      event.preventDefault();
      applySplit(effective - step, { persist: true });
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      applySplit(effective + step, { persist: true });
    } else if (event.key === "Home") {
      event.preventDefault();
      applySplit(min, { persist: true });
    } else if (event.key === "End") {
      event.preventDefault();
      applySplit(max, { persist: true });
    } else if (event.key === "Enter") {
      event.preventDefault();
      resetSplit();
    }
  };

  const onDoubleClick = () => {
    if (isStacked()) return;
    resetSplit();
  };

  const onViewportChange = () => {
    if (isStacked()) {
      stopDragging({ persist: false });
      return;
    }
    syncAria(currentPct);
  };

  divider.addEventListener("pointerdown", onPointerDown);
  divider.addEventListener("lostpointercapture", () => stopDragging({ persist: true }));
  divider.addEventListener("keydown", onKeyDown);
  divider.addEventListener("dblclick", onDoubleClick);
  win?.addEventListener?.("pointermove", onPointerMove);
  win?.addEventListener?.("pointerup", onPointerUp);
  win?.addEventListener?.("pointercancel", onPointerUp);
  win?.addEventListener?.("resize", onViewportChange);
  mediaQuery?.addEventListener?.("change", onViewportChange);

  return {
    applySplit,
    resetSplit,
    syncAria,
    getCurrentPct: () => currentPct,
    destroy: () => {
      stopDragging({ persist: false });
      divider.removeEventListener("pointerdown", onPointerDown);
      divider.removeEventListener("keydown", onKeyDown);
      divider.removeEventListener("dblclick", onDoubleClick);
      win?.removeEventListener?.("pointermove", onPointerMove);
      win?.removeEventListener?.("pointerup", onPointerUp);
      win?.removeEventListener?.("pointercancel", onPointerUp);
      win?.removeEventListener?.("resize", onViewportChange);
      mediaQuery?.removeEventListener?.("change", onViewportChange);
    },
  };
}

if (typeof document !== "undefined" && typeof window !== "undefined") {
  const grid = document.querySelector("#today-view .content-grid");
  const divider = document.getElementById("today-split-divider");
  if (grid && divider) {
    initSplitPane({ grid, divider });
  }
}
