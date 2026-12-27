// Shows a joining person one step at a time, and whether their TAK app has
// connected (ftx_go.py, /phone.json). Without JavaScript the pages show every step.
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

  function stepper(list) {
    var steps = Array.prototype.slice.call(list.children), at = 0;
    if (steps.length < 2) return;
    list.className = "one";
    var bar = document.createElement("p");
    bar.className = "pager";
    list.parentNode.insertBefore(bar, list.nextSibling);
    var back = add(bar, "button", "Back"), next = add(bar, "button", "Next");
    var where = add(bar, "span");
    back.type = next.type = "button";
    next.className = "on";
    function show(to) {
      at = to;
      steps.forEach(function (s, i) { s.hidden = i !== at; });
      back.hidden = at === 0;
      next.hidden = at === steps.length - 1;
      where.textContent = "Step " + (at + 1) + " of " + steps.length;
    }
    back.onclick = function () { show(at - 1); };
    next.onclick = function () { show(at + 1); };
    show(0);
  }
  document.querySelectorAll("ol[data-steps]").forEach(stepper);

  var box = document.getElementById("phone-check");
  if (!box) return;

  function rows(phone) {
    if (!phone) return [[false, "This page cannot reach the MULE",
      "Check that this phone is still on the exercise Wi-Fi. If it is, the server " +
      "may be starting: wait a few minutes."]];
    var on = phone.tak === "on", recent = phone.tak === "recent";
    var out = [[true, "This phone is on the exercise Wi-Fi", ""]];
    if (!phone.server) out.push([false, "The TAK server is not answering",
      "It may be starting. Wait a few minutes. This page tries again by itself."]);
    else if (recent) out.push([null, "Your TAK app was connected a moment ago",
      "It can pause while this page is in front. Open it to check."]);
    // Someone still on the steps has done nothing wrong: say what is next, calmly.
    else out.push([on || (phone.tak === "never" ? null : false),
      on ? "Your TAK app is connected" : "Your TAK app is not connected yet",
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

  // The line of stops above the steps: done, next, broken or not yet.
  function trail(phone) {
    var stops = document.querySelectorAll("#trail li");
    if (stops.length !== 3) return;
    var app = phone && phone.server, on = app && ["on", "recent"].includes(phone.tak);
    [phone ? "done" : "stop",
      !phone ? "" : !app ? "stop" : on ? "done" : "now",
      !on ? "" : phone.position ? "done" : "now"].forEach(function (state, i) {
      stops[i].className = state;
      stops[i].querySelector("b").textContent = ": " +
        { done: "done", now: "next", stop: "not working", "": "not yet" }[state];
    });
  }

  function show(phone) {
    trail(phone);
    box.textContent = "";
    var list = add(box, "ul"), all = rows(phone);
    list.className = "checks";
    all.forEach(function (r) {
      var item = add(list, "li");
      item.className = r[0] ? "ok" : r[0] === null ? "" : "bad";
      add(item, "b", (r[0] ? "\u2713 " : r[0] === null ? "" : "\u2717 ") + r[1]);
      if (r[2]) add(item, "br"), add(item, "span", r[2]);
    });
    var arrived = document.querySelector(".arrived"), line = document.getElementById("trail");
    var isIn = Boolean(phone) && all.every(function (r) { return r[0]; });
    document.body.classList.toggle("in", isIn);
    if (!isIn) return arrived && arrived.remove();
    if (arrived) return;
    arrived = add(box, "p",
      "You are in. Send a message to All Chat Rooms and ask someone to answer.");
    arrived.className = "arrived";
    arrived.setAttribute("role", "status");
    if (line) line.after(arrived);
  }

  function ask() {
    if (document.hidden) return;
    fetch("/phone.json", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw r.status; return r.json(); })
      .then(show, function () { show(null); });
  }
  // Coming back from the TAK app asks at once.
  document.addEventListener("visibilitychange", ask);
  setInterval(ask, EVERY_MS);
  ask();
})();
