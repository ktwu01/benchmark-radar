// Record pages are written only at lowercase paths, and GitHub Pages paths are
// case-sensitive, so a repository address typed as it is written on GitHub
// (/records/github/Owner/Repo/) lands here. Retry it once in lowercase; a
// lowercase path that is still missing stays a 404, so this cannot loop.
// A missing generated Models page cannot run app.js. Enter through the root
// document instead; its router restores the clean path without another request.
// replace keeps Back from revisiting the failed entry. Unknown paths stay 404s.
(() => {
  const { pathname } = window.location;
  if (pathname.startsWith("/records/") && pathname !== pathname.toLowerCase()) {
    const target = new URL(pathname.toLowerCase(), window.location.origin);
    target.search = window.location.search;
    target.hash = window.location.hash;
    window.location.replace(target.href);
    return;
  }
  if (!["/models", "/models/"].includes(pathname)) return;
  const target = new URL("/", window.location.origin);
  target.search = window.location.search;
  target.searchParams.set("view", "models");
  target.hash = window.location.hash;
  window.location.replace(target.href);
})();
