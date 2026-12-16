// Exercise the actual inline diagnostic script with a fake browser API.
// This is not a handset or TLS test.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const html = readFileSync(new URL(
  "../../os/ftx-2027-iec/templates/browser-check.html", import.meta.url
), "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function browser({ secure = true, available = true, permission = "prompt" } = {}) {
  const fields = Object.fromEntries(
    ["protocol", "secure", "available", "permission", "result", "test"]
      .map(id => [id, { textContent: "", disabled: true }])
  );
  let requests = 0;
  let callbacks;
  let click;
  fields.test.addEventListener = (event, callback) => {
    assert.equal(event, "click");
    click = callback;
  };
  const navigator = {
    permissions: { query: async () => ({ state: permission }) }
  };
  if (available) {
    navigator.geolocation = {
      getCurrentPosition(success, error, options) {
        requests++;
        callbacks = { success, error, options };
      }
    };
  }
  // Deliberately provide no fetch, storage or other network interface.
  vm.runInNewContext(script, {
    window: { isSecureContext: secure, location: { protocol: "https:" } },
    navigator,
    document: { getElementById: id => fields[id] }
  });
  return {
    fields, click: () => click(),
    requests: () => requests, callbacks: () => callbacks
  };
}

test("warning bypass does not imply a secure context", () => {
  const b = browser({ secure: false });
  assert.equal(b.fields.protocol.textContent, "https:");
  assert.equal(b.fields.secure.textContent, "No");
  assert.equal(b.fields.test.disabled, true);
  b.click();
  assert.equal(b.requests(), 0);
});

test("missing geolocation is distinct from permission failure", () => {
  const b = browser({ available: false });
  assert.equal(b.fields.result.textContent, "Not tested: location API unavailable");
  b.click();
  assert.equal(b.requests(), 0);
});

test("request is opt-in and position contents are not read", () => {
  const b = browser();
  assert.equal(b.requests(), 0);
  b.click();
  b.click();
  assert.equal(b.requests(), 1);
  const position = { get coords() { throw new Error("coordinates accessed"); } };
  b.callbacks().success(position);
  assert.equal(b.fields.result.textContent, "Position received");
  assert.equal(b.fields.test.disabled, false);
});

for (const [code, expected] of [
  [1, "Permission denied or location blocked"],
  [2, "Position unavailable"],
  [3, "Position timed out"]
]) {
  test("location error " + code, () => {
    const b = browser();
    b.click();
    b.callbacks().error({ code });
    assert.equal(b.fields.result.textContent, expected);
    assert.equal(b.fields.test.disabled, false);
  });
}
