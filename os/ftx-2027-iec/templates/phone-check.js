// Shows a joining person which tap is next, and whether their TAK app has connected
// (ftx_go.py, /phone.json). Without JavaScript the pages still show every step.
(function () {
  "use strict";
  var EVERY_MS = 5000;
  var iphone = /iPhone|iPad/.test(navigator.userAgent);

  function add(parent, tag, text) {
    var made = document.createElement(tag);
    if (text) made.textContent = text;
    parent.appendChild(made);
    return made;
  }

  // Two taps in turn: the one to do now stands out, also after coming back from ATAK.
  document.querySelectorAll(".taps").forEach(function (list) {
    var taps = Array.prototype.slice.call(list.children), key = "at" + location.pathname;
    function at(now) {
      taps.forEach(function (tap, i) { tap.className = i === now ? "next" : ""; });
    }
    function kept() { try { return Number(sessionStorage.getItem(key)); } catch (e) { return 0; } }
    taps.forEach(function (tap, i) {
      tap.querySelector("a").addEventListener("click", function () {
        var now = Math.min(i + 1, taps.length - 1);
        try { sessionStorage.setItem(key, now); } catch (e) { /* private browsing */ }
        at(now);
      });
    });
    at(kept());
  });

  var box = document.getElementById("phone-check");
  if (!box) return;

  // answered: the MULE replied, but not with how far this phone is.
  function rows(phone, answered) {
    if (!phone && answered) return [[true, "You are on the exercise Wi-Fi", ""],
      [null, "The MULE cannot say if your app is connected",
        "It may be starting. This page tries again by itself."]];
    if (!phone) return [[false, "This page cannot reach the MULE",
      "Check that this phone is still on the exercise Wi-Fi. If it is, the server " +
      "may be starting: wait a few minutes."]];
    var on = phone.tak === "on", recent = phone.tak === "recent";
    var out = [[true, "You are on the exercise Wi-Fi", ""]];
    if (!phone.server) out.push([false, "The TAK server is not answering",
      "It may be starting. Wait a few minutes. This page tries again by itself."]);
    else if (recent) out.push([null, "Your TAK app was connected a moment ago",
      "It can pause while this page is in front. Open it to check."]);
    // Someone still on the steps has done nothing wrong: say what is next, calmly.
    else out.push([on || (phone.tak === "never" ? null : false),
      on ? "Your TAK app is connected" : phone.tak === "before" ?
        "Your TAK app is no longer connected" : "Your TAK app is not connected yet",
      on ? "" : phone.tak === "before" ?
        "It was connected earlier. Open it and wait a minute." :
        "Do the steps above, then open " + (iphone ? "iTAK" : "your TAK app") +
        ". If it still does not connect" +
        (iphone ? ", allow Local Network for iTAK in the phone's Settings." :
          ", turn off any VPN and ask the administrator.")]);
    if (on || (recent && phone.server)) out.push([phone.position,
      phone.position ? "Your position has arrived" : "No position from you yet",
      phone.position ? "" :
        "Allow Location for the app in the phone's Settings, and go near a window or " +
        "outside. It can take three minutes."]);
    return out;
  }

  // The line of stops above the steps: done, next, broken or not yet. A stop the MULE
  // said nothing about is not known: the phone may be fine and the MULE restarting.
  function trail(phone, answered) {
    var stops = document.querySelectorAll("#trail li");
    if (stops.length !== 3) return;
    var app = phone && phone.server, on = app && ["on", "recent"].includes(phone.tak);
    [phone || answered ? "done" : "",
      !phone ? "" : !app ? "stop" : on ? "done" : "now",
      !on ? "" : phone.position ? "done" : "now"].forEach(function (state, i) {
      stops[i].className = state;
      stops[i].querySelector("b").textContent = ": " + (state ?
        { done: "done", now: "next", stop: "not working" }[state] :
        phone ? "not yet" : "not known");
    });
  }

  // On the steps page after joining (ftx_person.py), what else the MULE served this
  // phone. Only what it can see: on another MULE's Wi-Fi the person says instead.
  function more(phone) {
    if (!box.hasAttribute("data-path") || !phone || !("map" in phone)) return [];
    return [[phone.map || null, phone.map ? "Your app has the MULE's map" :
      "The MULE has not seen your app ask for its map yet",
      phone.map ? "" : "Look at the map in your app. On another MULE's Wi-Fi this " +
        "one cannot see it: then say so in step 2."],
    [phone.layers || null, phone.layers ? "You took the layers" :
      "The MULE has not seen you take the layers yet", ""]];
  }

  function show(phone, answered) {
    trail(phone, answered);
    path(phone);
    box.textContent = "";
    var list = add(box, "ul"), all = rows(phone, answered), extra = more(phone);
    list.className = "checks";
    list.setAttribute("role", "list");
    all.concat(extra).forEach(function (r) {
      var item = add(list, "li");
      item.className = r[0] ? "ok" : r[0] === null ? "" : "bad";
      add(item, "b", (r[0] ? "\u2713 " : r[0] === null ? "" : "\u2717 ") + r[1]);
      if (r[2]) add(item, "br"), add(item, "span", r[2]);
    });
    // This place is on the page from the start, so a screen reader says what lands in it.
    var news = document.getElementById("arrived");
    var isIn = Boolean(phone) && all.every(function (r) { return r[0]; });
    document.body.classList.toggle("in", isIn);
    if (!news || Boolean(news.firstChild) === isIn) return;
    news.textContent = "";
    if (isIn) add(news, "p",
      "You are in. Send a message to All Chat Rooms and ask someone to answer.")
      .className = "arrived";
  }

  // The four steps after joining: each is done when the MULE sees it or the person
  // says so, and the path is finished only when all are done or skipped on purpose.
  var KEY = "ftx-path " + box.getAttribute("data-path"), steps = document.querySelectorAll(".step[data-step]");
  function marks() {
    try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; }
  }
  function keep(step, how) {
    var all = marks();
    all[step] = how;
    try { localStorage.setItem(KEY, JSON.stringify(all)); } catch (e) { /* private */ }
  }
  var SAID = { done: "Done.", skip: "Skipped. You can come back to it.",
    seen: "Done. The MULE saw it.", none: "Nothing to do here." };
  function path(phone) {
    if (!steps.length) return;
    var kept = marks(), left = 0;
    steps.forEach(function (step) {
      var key = step.dataset.step, seen = step.dataset.seen, how = kept[key];
      var on = seen === "tak" ? phone && ["on", "recent"].includes(phone.tak) :
        seen && phone && phone[seen];
      if (step.hasAttribute("data-none")) how = "none";
      else if (on && how !== "done") keep(key, how = "seen");
      step.classList.toggle("done", Boolean(how));
      var confirm = step.querySelector(".confirm");
      if (confirm) {
        confirm.hidden = false;
        confirm.querySelector("[data-said]").textContent = how ? SAID[how] : "";
        confirm.querySelectorAll("button").forEach(function (b) {
          b.hidden = Boolean(how) && how !== "skip";
        });
      }
      if (!how) left += 1;
    });
    var done = document.getElementById("path-done");
    if (!done || Boolean(done.firstChild) === (left === 0)) return;
    done.textContent = "";
    if (left === 0) add(done, "p", "All four steps are done or skipped. You are " +
      "ready. Keep this Wi-Fi on until you leave.").className = "arrived";
  }
  steps.forEach(function (step) {
    step.querySelectorAll("[data-mark]").forEach(function (button) {
      button.addEventListener("click", function () {
        keep(step.dataset.step, button.dataset.mark);
        path(last);
      });
    });
  });
  var last = null;

  function ask() {
    if (document.hidden) return;
    fetch("/phone.json", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw r.status; return r.json(); })
      .then(function (phone) { last = phone; show(phone, true); },
        function (why) { show(null, typeof why === "number"); });
  }
  // Coming back from the TAK app asks at once.
  document.addEventListener("visibilitychange", ask);
  setInterval(ask, EVERY_MS);
  ask();
})();
