// The same menu as on every other page (ftx_look.MENU), on the browser map, which is
// OpenTAKServer's web UI and has none (nginx-ots.conf adds this file to /map only).
// Also opens the live video panel for /map?participant=1#live.
// Rendered by os/ftx-2027-iec/ftx_render.py; do not edit on the node.
(function () {
  "use strict";
  if (!/[?&]participant=1(&|$$)/.test(location.search)) return;
  var places = ${menu_places};
  var wanted = location.hash === "#live";

  function add(corner) {
    var menu = document.createElement("details");
    var summary = document.createElement("summary");
    var nav = document.createElement("nav");
    menu.id = "ftx-menu";
    menu.className = "leaflet-control leaflet-bar";
    nav.setAttribute("aria-label", "Menu");
    summary.textContent = "Menu";
    places.forEach(function (place) {
      var a = document.createElement("a");
      a.href = place[0];
      a.textContent = place[1];
      // Already on this page: only its panel is asked for.
      if (place[0].indexOf("#live") > 0)
        a.addEventListener("click", function () { menu.open = false; wanted = true; look(); });
      nav.appendChild(a);
    });
    menu.append(summary, nav);
    menu.addEventListener("keydown", function (event) {
      if (event.key !== "Escape" || !menu.open) return;
      menu.open = false;
      summary.focus();
    });
    // The map must not take a tap, a double tap or a scroll meant for the menu.
    ["click", "dblclick", "mousedown", "touchstart", "pointerdown", "wheel"].forEach(
      function (kind) {
        menu.addEventListener(kind, function (event) { event.stopPropagation(); });
      });
    corner.prepend(menu);
  }

  function look() {
    var corner = document.querySelector(".leaflet-top.leaflet-right");
    if (corner && !document.getElementById("ftx-menu")) add(corner);
    var live = wanted && document.querySelector("details.ftx-live");
    if (live && live.offsetParent) {
      live.open = true;
      wanted = false;
    }
  }

  var style = document.createElement("style");
  style.textContent =
    "#ftx-menu{background:var(--card,#fff);color:var(--ink,#14211b);" +
    "border:1.5px solid var(--line,#cbd6cf);border-radius:12px;" +
    "font:600 16px/1.35 system-ui,sans-serif}" +
    "#ftx-menu summary{display:flex;align-items:center;gap:8px;min-height:44px;" +
    "padding:0 12px;cursor:pointer;list-style:none}" +
    "#ftx-menu summary::-webkit-details-marker{display:none}" +
    "#ftx-menu summary::before{content:'';width:18px;height:12px;" +
    "border:solid currentColor;border-width:2px 0;background:linear-gradient(" +
    "currentColor,currentColor) center/100% 2px no-repeat}" +
    "#ftx-menu nav{max-height:60vh;max-height:60dvh;overflow-y:auto;padding:0 14px}" +
    "#ftx-menu nav a{display:flex;align-items:center;width:auto;height:auto;" +
    "min-height:48px;background:none;color:inherit;font:inherit;text-align:left;" +
    "text-decoration:none;border:0;border-top:1px solid var(--line,#cbd6cf)}";
  document.head.appendChild(style);
  // The map is drawn after this script runs, and again after a sign-in.
  new MutationObserver(look).observe(document.body, { childList: true, subtree: true });
  look();
})();
