// Theme and collapsed sidebar, set before the first paint so nothing flashes. This is Design Uniformity's
// theme_head.html as a file (its partials are Jinja and this app has no templates). Loaded in <head>, not deferred.
(function () {
  var root = document.documentElement, pref = "system";
  try { pref = localStorage.getItem("theme") || pref; } catch (e) {}
  root.dataset.themePref = pref;
  try { if (localStorage.getItem("sidebar") === "collapsed") root.dataset.sidebar = "collapsed"; } catch (e) {}
  var mq = window.matchMedia("(prefers-color-scheme: light)");
  function apply() {
    root.dataset.theme = pref === "system" ? (mq.matches ? "light" : "dark") : pref;
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = root.dataset.theme === "light" ? "#f5f6fa" : "#090b11";
    document.querySelectorAll("[data-theme-set]").forEach(function (b) {
      b.setAttribute("aria-checked", String(b.dataset.themeSet === pref));
    });
  }
  apply();
  mq.addEventListener("change", apply);
  document.addEventListener("DOMContentLoaded", apply);
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-theme-set]");
    if (!b) return;
    pref = root.dataset.themePref = b.dataset.themeSet;
    try { localStorage.setItem("theme", pref); } catch (err) {}
    apply();
  });
})();
