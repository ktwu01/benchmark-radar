// /showcase/: refresh Benchmark Radar's headline numbers from the files the
// site publishes. The page ships true build-time values in every slot, so a
// fetch that fails leaves a slightly older figure, never "n/a" or a dash.
(() => {
  const slots = (name) => document.querySelectorAll(`[data-live="${name}"]`);
  const number = new Intl.NumberFormat("en-US");
  const fill = (name, value) => slots(name).forEach((el) => (el.textContent = value));
  const day = (when) =>
    when.toLocaleDateString("en-US", {
      year: "numeric",
      month: "short",
      day: "numeric",
      timeZone: "UTC",
    });
  const json = (path, init) =>
    fetch(path, { cache: "no-cache", ...init }).then((response) => {
      if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
      return response.json();
    });
  const quiet = (error) => console.debug("Showcase figure kept at its build-time value", error);

  // The README badge's endpoint: "65838 records · 134 days".
  json("/data/records-badge.json")
    .then((badge) => {
      const records = Number(String(badge.message || "").match(/^\d+/)?.[0]);
      if (!Number.isFinite(records) || records <= 0) return;
      // Big and loose, rounded down so it never claims more than the corpus holds.
      fill("records-round", `${number.format(Math.floor(records / 1000) * 1000)}+`);
    })
    .catch(quiet);

  json("/data/cli/manifest.json")
    .then((manifest) => {
      const when = new Date(manifest.generated_at);
      if (Number.isNaN(when.getTime())) return;
      fill("asof-date", day(when));
    })
    .catch(quiet);

  // The same unauthenticated call the masthead star badge makes.
  json("https://api.github.com/repos/ktwu01/benchmark-radar", {
    headers: { Accept: "application/vnd.github+json" },
  })
    .then((repo) => {
      if (Number.isFinite(repo.stargazers_count)) {
        fill("stars", number.format(repo.stargazers_count));
      }
    })
    .catch(quiet);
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

// The buy bar: visible once the hero has scrolled away, hidden again while the
// closing CTA (which has the same two buttons) is on screen.
(() => {
  const bar = document.querySelector("[data-buybar]");
  const hero = document.querySelector("[data-hero]");
  const cta = document.querySelector("[data-cta]");
  if (!bar || !hero || !("IntersectionObserver" in window)) return;
  const seen = new Map([[hero, true], [cta, false]]);
  const update = () => {
    bar.hidden = seen.get(hero) || Boolean(seen.get(cta));
  };
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => seen.set(entry.target, entry.isIntersecting));
    update();
  });
  observer.observe(hero);
  if (cta) observer.observe(cta);
})();
