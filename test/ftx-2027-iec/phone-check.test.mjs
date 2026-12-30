// Exercise templates/phone-check.js on the steps page after joining (ftx_person.py,
// FINAL-SPRINT.md part 2), with a small stand-in for the page: the four steps, what
// the MULE says it saw, and the person's own Done and Skip.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const script = readFileSync(new URL(
  "../../os/ftx-2027-iec/templates/phone-check.js", import.meta.url
), "utf8");

// Just enough of an element: tag, attributes, classes, children, events.
class El {
  constructor(tag, attrs = {}, children = []) {
    this.tagName = tag.toUpperCase();
    this.attrs = { ...attrs };
    this.children = [];
    this.text = "";
    this.listeners = {};
    this.hidden = "hidden" in attrs;
    this.parent = null;
    const classes = new Set((attrs.class || "").split(" ").filter(Boolean));
    this.classList = {
      toggle: (name, on) => { if (on) classes.add(name); else classes.delete(name); },
      contains: name => classes.has(name),
      has: classes,
    };
    children.forEach(c => this.appendChild(c));
  }
  get className() { return [...this.classList.has].join(" "); }
  set className(v) {
    this.classList.has.clear();
    v.split(" ").filter(Boolean).forEach(c => this.classList.has.add(c));
  }
  get dataset() {
    return Object.fromEntries(Object.entries(this.attrs)
      .filter(([k]) => k.startsWith("data-")).map(([k, v]) => [k.slice(5), v]));
  }
  get firstChild() { return this.children[0] || (this.text ? this.text : null); }
  get textContent() { return this.text + this.children.map(c => c.textContent).join(""); }
  set textContent(v) { this.children = []; this.text = v; }
  appendChild(c) { c.parent = this; this.children.push(c); return c; }
  hasAttribute(k) { return k in this.attrs; }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener(kind, fn) { (this.listeners[kind] ||= []).push(fn); }
  click() { (this.listeners.click || []).forEach(fn => fn()); }
  matches(one) {
    const m = one.match(/^([a-z]*)((?:[.#][\w-]+|\[[\w-]+\])*)$/);
    if (!m) throw new Error("selector not supported here: " + one);
    if (m[1] && this.tagName !== m[1].toUpperCase()) return false;
    return (m[2].match(/[.#][\w-]+|\[[\w-]+\]/g) || []).every(part =>
      part[0] === "." ? this.classList.contains(part.slice(1)) :
        part[0] === "#" ? this.attrs.id === part.slice(1) :
          this.hasAttribute(part.slice(1, -1)));
  }
  all() { return this.children.flatMap(c => [c, ...c.all()]); }
  querySelectorAll(sel) {
    const parts = sel.split(" ");
    let found = this.all().filter(e => e.matches(parts[0]));
    for (const part of parts.slice(1)) {
      found = found.flatMap(e => e.all().filter(d => d.matches(part)));
    }
    return found;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}

function step(key, { seen, none } = {}) {
  const attrs = { class: "card step", id: "step-" + key, "data-step": key };
  if (seen) attrs["data-seen"] = seen;
  if (none) attrs["data-none"] = "";
  return new El("section", attrs, none ? [] : [new El("div", { class: "confirm", hidden: "" }, [
    new El("p", { "data-said": "" }),
    new El("button", { "data-mark": "done" }),
    new El("button", { "data-mark": "skip" }),
  ])]);
}

// The page as ftx_person.steps makes it, and a browser that remembers nothing yet.
async function page({ noMap = false, noLayers = false, store = {} } = {}) {
  const body = new El("body", {}, [
    step("connect", { seen: "tak" }), step("map", { seen: "map", none: noMap }),
    step("layers", { seen: "layers", none: noLayers }), step("check"),
    new El("div", { id: "phone-check", "data-path": "alpha" }),
    new El("div", { id: "path-done" }),
  ]);
  let phone = { server: true, tak: "never", position: false, map: false, layers: false };
  const document = {
    hidden: false,
    body,
    getElementById: id => body.all().find(e => e.attrs.id === id) || null,
    querySelectorAll: sel => body.querySelectorAll(sel),
    createElement: tag => new El(tag),
    addEventListener() {},
  };
  const timers = [];
  vm.runInNewContext(script, {
    document, navigator: { userAgent: "Mozilla/5.0 (iPhone)" },
    localStorage: {
      getItem: k => (k in store ? store[k] : null),
      setItem: (k, v) => { store[k] = String(v); },
    },
    sessionStorage: { getItem: () => null, setItem() {} },
    location: { pathname: "/setup/file/tok" },
    setInterval: fn => timers.push(fn),
    fetch: async () => ({ ok: true, json: async () => phone }),
  });
  const settle = () => new Promise(resolve => setImmediate(resolve));
  await settle();
  const by = key => body.querySelector("#step-" + key);
  return {
    body, store, by,
    said: key => by(key).querySelector("[data-said]")?.textContent ?? "",
    finished: () => document.getElementById("path-done").textContent,
    async poll(update) { phone = { ...phone, ...update }; timers[0](); await settle(); },
    async mark(key, how) {
      by(key).querySelector(`[data-mark]`) && by(key).querySelectorAll("button")
        .find(b => b.attrs["data-mark"] === how).click();
      await settle();
    },
  };
}

test("the MULE marks what it sees and the person the rest", async () => {
  const p = await page();
  assert.equal(p.finished(), "");
  // The buttons show only with the script: without it they would do nothing.
  assert.equal(p.by("check").querySelector(".confirm").hidden, false);
  await p.poll({ tak: "on" });
  assert.equal(p.said("connect"), "Done. The MULE saw it.");
  assert.ok(p.by("connect").classList.contains("done"));
  await p.poll({ map: true });
  assert.equal(p.said("map"), "Done. The MULE saw it.");
  assert.equal(p.said("layers"), "");
  await p.mark("layers", "done");
  assert.equal(p.said("layers"), "Done.");
  assert.equal(p.finished(), "", "the test message is the person's to confirm");
  await p.mark("check", "done");
  assert.match(p.finished(), /All four steps are done or skipped/);
});

test("a step skipped on purpose counts, and can still be done later", async () => {
  const p = await page({ noMap: true, noLayers: true });
  assert.equal(p.said("map"), "");
  await p.mark("connect", "skip");
  assert.match(p.said("connect"), /^Skipped/);
  // Skip leaves the buttons, so it can be changed to Done.
  assert.ok(p.by("connect").querySelectorAll("button").every(b => !b.hidden));
  await p.mark("check", "skip");
  assert.match(p.finished(), /All four steps/);
});

test("what was seen once stays done, also when the app pauses", async () => {
  const store = {};
  const p = await page({ store });
  await p.poll({ tak: "on", map: true });
  await p.poll({ tak: "before", map: false });
  assert.equal(p.said("connect"), "Done. The MULE saw it.");
  assert.equal(p.said("map"), "Done. The MULE saw it.");
  // Kept for this person only, so a shared browser does not mark someone else's.
  assert.deepEqual(Object.keys(store), ["ftx-path alpha"]);
  const again = await page({ store });
  assert.equal(again.said("map"), "Done. The MULE saw it.");
});
