// /showcase/: fill the Benchmark Radar figures from the files the site publishes.
// The numbers are never typed into the page, so they cannot go stale. A figure
// whose file fails to load says so and keeps its source link, rather than
// showing a dash that reads like a real value.
(() => {
  const slot = (name) => document.querySelector(`[data-live="${name}"]`);
  const number = new Intl.NumberFormat("en-US");

  const fill = (name, value) => {
    const el = slot(name);
    if (!el) return;
    el.textContent = value;
    el.classList.remove("sc-live-missing");
  };
  const fail = (name) => {
    const el = slot(name);
    if (!el) return;
    el.textContent = "not loaded";
    el.classList.add("sc-live-missing");
  };
  const asOf = (iso) => {
    const when = new Date(iso);
    if (Number.isNaN(when.getTime())) return null;
    return `${when.toLocaleDateString("en-US", {
      year: "numeric",
      month: "short",
      day: "numeric",
      timeZone: "UTC",
    })}, ${when.toISOString().slice(11, 16)} UTC`;
  };
  const json = (path) =>
    fetch(path, { cache: "no-cache" }).then((response) => {
      if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
      return response.json();
    });

  json("/data/cli/manifest.json")
    .then((manifest) => {
      const count = manifest.benchmark_count;
      const days = manifest.snapshot_count;
      Number.isFinite(count) ? fill("benchmarks", number.format(count)) : fail("benchmarks");
      Number.isFinite(days) ? fill("days", number.format(days)) : fail("days");
      const stamp = asOf(manifest.generated_at);
      stamp ? fill("asof", stamp) : fail("asof");
    })
    .catch(() => ["benchmarks", "days", "asof"].forEach(fail));

  json("/data/radar-bootstrap.json")
    .then((radar) => {
      const artifacts = radar?.corpus?.aggregates?.entity_types?.artifact;
      Number.isFinite(artifacts) ? fill("artifacts", number.format(artifacts)) : fail("artifacts");
    })
    .catch(() => fail("artifacts"));
})();

// The readers marquee: a button pauses and resumes the motion (WCAG 2.2.2).
(() => {
  const strip = document.querySelector("[data-readers]");
  const toggle = strip?.querySelector("[data-readers-toggle]");
  if (!toggle) return;
  toggle.addEventListener("click", () => {
    const paused = strip.classList.toggle("is-paused");
    toggle.setAttribute("aria-pressed", String(paused));
    toggle.textContent = paused ? "Resume" : "Pause";
  });
})();
