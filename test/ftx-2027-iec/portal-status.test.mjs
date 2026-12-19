// Exercise the actual status view with a controlled clock and browser.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const template = name => readFileSync(new URL(
  "../../os/ftx-2027-iec/templates/" + name, import.meta.url
), "utf8");
const script = template("portal-index.html").match(/<script>([\s\S]*?)<\/script>/)[1];
const timer = template("units/ftx-status.timer");
const interval = Number(timer.match(/OnUnitActiveSec=(\d+)s/)[1]) * 1000;
const accuracy = Number(timer.match(/AccuracySec=(\d+)s/)[1]) * 1000;
const now = Date.UTC(2027, 0, 7);
const snapshot = {
  node: "example", checked_at: new Date(now).toISOString(),
  checks: [{label: "Example service", state: "ok"}]
};

async function view(at = now) {
  let clock = at, result = snapshot, nodeClock = null;
  const timers = new Map();
  function schedule(fn, ms) {
    timers.set(fn, ms);
    return fn;
  }
  function timer(name) {
    return [...timers].find(([fn]) => fn.name === name);
  }
  const el = {
    children: [], textContent: "",
    replaceChildren(...children) { this.children = children; this.textContent = ""; },
    set innerHTML(_) { throw new Error("Do not parse status text as markup"); }
  };
  vm.runInNewContext(script, {
    document: { getElementById: () => el, createElement: () => ({}) },
    Date: class extends Date { static now() { return clock; } },
    setInterval: schedule, setTimeout: schedule,
    clearTimeout(id) { timers.delete(id); },
    fetch: async () => ({
      ok: true, json: async () => result,
      headers: { get: () => nodeClock === null ? null : new Date(nodeClock).toUTCString() }
    })
  });
  await new Promise(resolve => setImmediate(resolve));
  return {
    el,
    async update(value, at = now, nodeAt = null) {
      clock = at; result = value; nodeClock = nodeAt; await timer("load")[0]();
    },
    nextDelay() { return timer("load")[1]; },
    expire() {
      const [expire, delay] = timer("stale");
      assert.equal(delay, interval + accuracy);
      expire();
    }
  };
}

test("a fresh check is text and expires even without another response", async () => {
  const v = await view();
  assert.equal(v.el.children[0].className, "ok");
  const label = "<b>example</b>";
  await v.update({...snapshot, checks: [{label, state: "bad"}]});
  assert.ok(v.el.children[0].textContent.includes(label));
  assert.equal(v.el.children[0].className, "bad");
  v.expire();
  assert.equal(v.el.children.length, 0);
  assert.match(v.el.textContent, /stale/i);
});

test("re-reading a frozen file cannot refresh it, a new check recovers", async () => {
  const v = await view();
  await v.update(snapshot, now + interval + accuracy);
  assert.equal(v.el.children.length, 0);
  assert.match(v.el.textContent, /stale/i);
  const next = now + 2 * interval;
  await v.update({...snapshot, checked_at: new Date(next).toISOString()}, next);
  assert.equal(v.el.children[0].className, "ok");
});

test("missing, invalid and future times or malformed checks clear prior results", async () => {
  const v = await view();
  for (const change of [
    {checked_at: "0Z"}, {checked_at: null}, {checked_at: "yesterday"},
    {checked_at: new Date(now + interval).toISOString()},
    {checks: []}, {checks: [{label: "x", state: "ok bad"}]}
  ]) {
    await v.update(snapshot);
    assert.equal(v.el.children[0].className, "ok");
    await v.update({...snapshot, ...change});
    assert.equal(v.el.children.length, 0);
    assert.match(v.el.textContent, /unknown/i);
  }
});

test("a mid-cycle visit fetches the next healthy sample before expiry", async () => {
  const offset = interval * 2 / 3;
  const v = await view(now + offset);
  let at = now + offset;
  for (let cycle = 1; cycle <= 3; cycle++) {
    const produced = now + cycle * interval;
    at += v.nextDelay();
    assert.ok(at >= produced && at < produced + accuracy);
    await v.update({...snapshot, checked_at: new Date(produced).toISOString()}, at);
    assert.equal(v.el.children[0].className, "ok");
  }
});

test("a phone with a wrong clock still sees the checks and is told", async () => {
  const v = await view();
  for (const [wrong, way] of [[90000, "90 s ahead"], [-44000, "44 s behind"]]) {
    await v.update(snapshot, now + wrong, now);
    assert.match(v.el.children[0].textContent, new RegExp(way));
    assert.equal(v.el.children[1].className, "ok");
  }
  await v.update(snapshot, now + 2000, now);
  assert.equal(v.el.children[0].className, "ok");
  // The node's own clock still decides when the checks are old.
  await v.update(snapshot, now, now + interval + accuracy);
  assert.match(v.el.textContent, /stale/i);
});
