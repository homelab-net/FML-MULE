import { stripTypeScriptTypes } from "node:module";
import vm from "node:vm";
import { readFileSync } from "node:fs";
// Exercise the source overlay without downloading the upstream build toolchain.
import assert from "node:assert/strict";
import { test } from "node:test";
import { patchItak, patchMap, patchRecovery, positionStamp, positionAge, positionLabel, acceptPosition,
  chatRetryDelay, overlayPlan } from "../../os/ftx-2027-iec/patch-ots-map.mjs";

const source = [
  "import { TileLayer, useMap, WMSTileLayer } from 'react-leaflet';",
  "import 'leaflet/dist/leaflet.css';",
  "export default function Map() {",
  "    return (",
  '            <Paper shadow="xl" radius="md" p="md" withBorder>',
  "                    <LayersControl>",
  '                        <LayersControl.BaseLayer name="OSM" checked>',
  '                            <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />',
  "                        </LayersControl.BaseLayer>",
  "                    </LayersControl>",
  '                    <LayersControl.Overlay name="Google Terrain Overlay" />',
  "                    <FullscreenControl />",
  "            </Paper>",
  "    );",
  "}"
].join("\n");

test("overlay replaces external layer controls, not the existing map", () => {
  const result = patchMap(source);
  assert.match(result, /<LocalBasemaps \/>/);
  assert.match(result, /\/map-manifest\.json/);
  assert.match(result, /\/tiles\//);
  assert.match(result, /<FullscreenControl \/>/);
  assert.doesNotMatch(result, /openstreetmap\.org|WMSTileLayer|Google Terrain Overlay/);
  assert.match(result, /No map is loaded on this node/);
});

test("source drift and residual external tiles are rejected", () => {
  assert.throws(() => patchMap(source.replace('name="OSM"', 'name="Changed"')));
  assert.throws(() => patchMap(source + '\n// http://mt0.google.com/'));
});


test("map origin and catalog remain runtime-selectable", () => {
  const result = patchMap(source);
  assert.match(result, /\/ftx-map-config\.json/);
  assert.match(result, /data\.sources/);
  assert.match(result, /request_min_zoom/);
  assert.match(result, /request_max_zoom/);
  assert.doesNotMatch(result, /minNativeZoom|maxNativeZoom/);
  assert.match(result, /setInterval\(refresh, 30000\)/);
  assert.match(result, /credentials: 'omit'/);
});


test("browser check-in requires explicit consent and uses one fix", () => {
  const result = patchMap(source);
  assert.match(result, /<BrowserCheckIn \/>/);
  assert.match(result, /window\.confirm\(/);
  assert.match(result, /getCurrentPosition\(/);
  assert.doesNotMatch(result, /watchPosition\(/);
  assert.match(result, /\/api\/ftx\/browser\/position/);
  assert.match(result, /delivery not confirmed/);
});


test("experimental group chat submits text only and does not claim receipt", () => {
  const result = patchMap(source);
  assert.match(result, /<BrowserGroupChat \/>/);
  assert.match(result, /\/api\/ftx\/browser\/group-chat/);
  assert.match(result, /Sending requires an enabled native send group/);
  assert.match(result, /Accepted; delivery not confirmed/);
  assert.match(result, /new TextEncoder\(\).encode\(text\).length > 255/);
});


test("participant mode is explicit and leaves the standard map alone", () => {
  const result = patchMap(source);
  assert.match(result, /<ParticipantTools \/>/);
  assert.match(result, /get\('participant'\) === '1'/);
  assert.match(result, /ftx-participant\.css/);
  assert.match(result, /className="ftx-map-paper"/);
  assert.doesNotMatch(result, /Standard view|TAK socket|No TAK publication/);
  assert.match(result, /classList.remove\('ftx-participant-map', 'ftx-can-check-in', 'ftx-can-chat'\)/);
  assert.match(result, /wrapper.open = !participantMode\(\)/);
  const local = result.slice(result.indexOf("function ParticipantTools()"),
    result.indexOf("function BrowserCheckIn()"));
  assert.match(local, /getCurrentPosition\(/);
  assert.match(local, /Only you can see this/);
  assert.doesNotMatch(local, /axios\.post|socket\.emit|watchPosition\(/);
});


test("participant kiosk uses explicit document fullscreen with graceful fallback", () => {
  const result = patchMap(source);
  assert.match(result, /document\.documentElement\.requestFullscreen\(\)/);
  assert.match(result, /document\.exitFullscreen\(\)/);
  assert.match(result, /document\.fullscreenEnabled/);
  assert.match(result, /addEventListener\('fullscreenchange'/);
  assert.match(result, /removeEventListener\('fullscreenchange'/);
  assert.match(result, /fullscreen.hidden = fullscreen.disabled/);
  assert.match(result, /!participantMode\(\) && <FullscreenControl \/>/);
  assert.match(result, /aria-pressed/);
});


test("unified chat uses native group and direct endpoints with explicit recipient", () => {
  const result = patchMap(source);
  assert.match(result, /\/api\/ftx\/browser\/chat\/connect/);
  assert.match(result, /\/api\/ftx\/browser\/chat\/contacts/);
  assert.match(result, /\/api\/ftx\/browser\/direct-chat/);
  assert.match(result, /recipient_uid: uid/);
  assert.match(result, /Choose a recipient before sending/);
  assert.match(result, /recipient.value = '__choose__'/);
  assert.match(result, /new EventSource\('\/api\/ftx\/browser\/group-chat\/stream'\)/);
  assert.match(result, /source.addEventListener\('revoked'/);
  assert.match(result, /list.childElementCount > 64/);
  assert.match(result, /row.textContent = \(item.kind/);
  assert.match(result, /seen.has\(item.id\)/);
  assert.match(result, /Missed messages are not replayed/);
  assert.match(result, /signal.addEventListener\('abort'/);
  assert.match(result, /toolPanel\('Chat \(lab\)', 'chat'\)/);
});


test("position freshness uses event timestamp, not fetch or connection time", () => {
  const now = Date.parse("2026-01-01T00:02:00Z");
  assert.equal(positionStamp("2026-01-01T00:00:00.1234Z"), now - 119877);
  assert.equal(positionStamp("2026-01-01T00:00:00"), null);
  assert.equal(positionStamp("invalid"), null);
  assert.equal(positionAge(null, now, true), "Unknown age");
  assert.equal(positionAge(now + 31000, now, true), "Unknown age");
  assert.equal(positionAge(now - 120000, now, true), "Stale");
  assert.equal(positionAge(now - 119999, now, true), "Recent position");
  assert.equal(positionAge(now - 1000, now, false), "Last known");
  assert.equal(acceptPosition(now, now - 1), false);
  assert.equal(acceptPosition(now, null), false);
  assert.equal(acceptPosition(null, now), true);
  assert.equal(acceptPosition(now, now + 1), true);
});

test("an old position says how old it is", () => {
  const now = Date.parse("2026-01-03T00:00:00Z");
  const at = (minutes) => now - minutes * 60000;
  assert.equal(positionLabel("ann", "Recent position", at(1), now), "ann");
  assert.equal(positionLabel("ann", "Last known", at(0), now), "ann, last seen just now");
  assert.equal(positionLabel("ann", "Stale", at(10), now), "ann, 10 min ago");
  assert.equal(positionLabel("ann", "Stale", at(185), now), "ann, 3 h ago");
  assert.equal(positionLabel("ann", "Stale", at(60 * 50), now), "ann, 2 days ago");
  assert.equal(positionLabel("ann", "Unknown age", null, now), "ann, time unknown");
});

test("chat recovery has bounded backoff and no automatic publication", () => {
  assert.deepEqual([0, 1, 2, 3, 4, 5, 6].map(chatRetryDelay),
    [1000, 2000, 4000, 8000, 16000, null, null]);
  const result = patchMap(source);
  const chat = result.slice(result.indexOf("function attachGroupReception"),
    result.indexOf("function BrowserGroupChat"));
  assert.match(chat, /source.addEventListener\('heartbeat'/);
  assert.match(chat, /source.addEventListener\('renew'/);
  assert.match(chat, /performance.now\(\) - lastActivity >= 15000/);
  assert.match(chat, /chatRetryDelay\(attempt\+\+\)/);
  assert.match(chat, /Chat recovery exhausted/);
  assert.match(chat, /401, 403, 409, 503/);
  assert.match(chat, /window.clearInterval\(timer\)/);
  assert.match(chat, /window.clearTimeout\(retryTimer\)/);
  assert.match(chat, /generation/);
  assert.doesNotMatch(chat, /\/api\/ftx\/browser\/position|\/api\/ftx\/browser\/direct-chat/);
  assert.equal((chat.match(/axios\.post\(/g) || []).length, 1);
  assert.match(chat, /\/api\/ftx\/browser\/chat\/connect/);
});

const recoveryFixture = [
  "export default function Map() {",
  "    const [haveMapState, setHaveMapState] = useState(false);",
  "    const eudsLayer = new L.LayerGroup();",
  "    const rbLinesLayer = new L.LayerGroup();",
  "    const markersLayer = new L.LayerGroup();",
  "    const fovsLayer = new L.LayerGroup();",
  "    function addEud(eud:any) {}",
  "    function MapContext() {",
  "        useEffect(() => {",
  "            function onPointEvent(point: any) {}",
  "            function onCaseEvac(value: any) {",
  "                const { uid } = value;",
  "            }",
  "            function onRBLine(value: any) {",
  "                const { uid } = value;",
  "            }",
  "            function onMarker(value: any) {",
  "                const { uid } = value;",
  "            }",
  "            circle.addTo(map);",
  "            function onEud(value: any) {}",
  "            socket.on('point', onPointEvent);",
  "            return () => {",
  "                socket.off('point', onPointEvent);",
  "            };",
  "        }, []);",
  "    }",
  "}"
].join("\n");

test("recovery refreshes and reconciles participant state; rejects source drift", () => {
  const result = patchRecovery(recoveryFixture);
  assert.match(result, /point\?\.device_uid/);
  assert.match(result, /acceptPosition\(participantTimes/);
  assert.match(result, /marker.setOpacity/);
  assert.match(result, /tooltip.textContent/);
  assert.match(result, /socket.on\('connect', connected\)/);
  assert.match(result, /socket.off\('connect', connected\)/);
  assert.match(result, /window.setInterval\(refreshSnapshot, 30000\)/);
  assert.match(result, /window.clearInterval\(refreshTimer\)/);
  assert.match(result, /pending\?\.abort\(\)/);
  assert.match(result, /touched.get\(eud.uid\)/);
  assert.match(result, /last_point: eud.last_point \?\? positions.get\(eud.uid\)/);
  assert.match(result, /Map: access denied/);
  assert.match(result, /participantMarkers.clear\(\)/);
  assert.match(result, /Map: snapshot unavailable; last known only/);
  assert.doesNotMatch(result, /haveMapState|\[999, 999\]/);
  assert.throws(() => patchRecovery(recoveryFixture.replace("function addEud", "function changed")));
});

test("participant tool icons retain labels and native keyboard dismissal", () => {
  const result = patchMap(source);
  assert.match(result, /function toolLabel\(/);
  assert.match(result, /svg.setAttribute\('aria-hidden', 'true'\)/);
  assert.match(result, /caption.textContent = label/);
  assert.match(result, /element.replaceChildren\(svg, caption\)/);
  assert.match(result, /event.key !== 'Escape'/);
  assert.match(result, /wrapper.open = false;\s*summary.focus\(\)/);
  assert.match(result, /else summary.textContent = label/);
  assert.match(result, /toolLabel\(fullscreen, active \? 'Exit full screen' : 'Full screen'/);
});

test("overlay refresh preserves concurrent updates and removes absent objects", () => {
  const known = new Set(["marker:a", "line:a", "casevac:b", "marker:c"]);
  const touched = new Map([["marker:a", 8], ["casevac:b", 9]]);
  assert.deepEqual(overlayPlan(known, touched, ["marker:a", "line:a", "marker:d"], 7),
    {update: ["line:a", "marker:d"], remove: ["marker:c"]});
  assert.deepEqual(overlayPlan(known, touched, ["marker:a", "line:a"], 9),
    {update: ["marker:a", "line:a"], remove: ["casevac:b", "marker:c"]});
  const result = patchRecovery(recoveryFixture);
  assert.match(result, /overlayPlan\(overlayKnown, overlayTouched/);
  assert.match(result, /removeOverlay\(key\)/);
  assert.match(result, /if \(!snapshot\) overlayTouched.set\(uid, \+\+serial\)/);
  assert.match(result, /overlayKey\('casevac', value\)/);
  assert.match(result, /circle.addTo\(markersLayer\)/);
  assert.doesNotMatch(result, /overlaysLoaded/);
});

test("recent history is bounded, read-only and cleared on disconnect", () => {
  const result = patchMap(source);
  assert.match(result, /axios.get\('\/api\/ftx\/browser\/chat\/history'/);
  assert.match(result, /response.data.messages.slice\(0, 64\)/);
  assert.match(result, /history.replaceChildren\(\)/);
  assert.match(result, /current !== generation/);
  assert.match(result, /Recent authorized history; not a complete archive/);
  assert.match(result, /void loadHistory\(\)/);
});

test("access refresh removes old permissions and ignores a delayed reply after disconnect", async () => {
  const result = patchMap(source);
  const start = result.indexOf("const browserTasks =");
  assert.ok(start >= 0);
  const access = result.slice(start, result.indexOf("function ParticipantTools()", start));
  const events = {};
  const calls = [];
  const wrapper = {open: true, addEventListener(name, fn) { events[name] = fn; }};
  const panel = {append(...nodes) { this.nodes = nodes; }};
  const env = {
    AbortController,
    toolPanel: () => ({wrapper, panel}),
    socket: {
      connected: true,
      on(name, fn) { events[name] = fn; },
      off(name) { delete events[name]; }
    },
    document: {createElement: () => ({
      children: [], setAttribute() {}, append(item) { this.children.push(item); },
      replaceChildren() { this.children = []; },
      get childElementCount() { return this.children.length; }
    })},
    axios: {get(path, {signal}) {
      assert.equal(path, "/api/ftx/browser/access");
      return new Promise(resolve => calls.push({signal, resolve}));
    }}
  };
  const control = vm.runInNewContext(stripTypeScriptTypes(access) + "\naccessPanel()", env);
  const [note, list, refresh] = panel.nodes;
  const settle = () => new Promise(resolve => setImmediate(resolve));
  assert.equal(calls.length, 0);
  events.toggle();
  calls[0].resolve({data: {actions: ["receive"]}});
  await settle();
  assert.equal(list.children.length, 1);
  assert.match(list.children[0].textContent, /receive/);
  refresh.onclick();
  assert.equal(list.children.length, 0);
  calls[1].resolve({data: {actions: ["send", "unexpected"]}});
  await settle();
  assert.match(note.textContent, /unknown/i);
  assert.equal(list.children.length, 0);
  refresh.onclick();
  events.disconnect();
  assert.equal(calls[2].signal.aborted, true);
  calls[2].resolve({data: {actions: ["send"]}});
  await settle();
  assert.equal(list.children.length, 0);
  control.dispose();
  assert.equal(events.disconnect, undefined);
});

test("location requires current access before consent, then at most one fix", async () => {
  const result = patchMap(source);
  const src = result.slice(result.indexOf("const browserTasks ="), result.indexOf("function accessPanel(")) +
    result.slice(result.indexOf("function BrowserCheckIn()"),
    result.indexOf("// Browser fallback with optional bounded"));
  let calls = 0, dialogs = 0, allowed = true, reply = [], button, message, cleanup;
  const wrapper = { open: true };
  const context = {
    AbortController, socket: { connected: true },
    useMap: () => ({}),
    useEffect: effect => { cleanup = effect(); },
    L: { Control: class { addTo() { this.onAdd(); } remove() {} } },
    toolPanel: () => ({ wrapper, panel: {append(b, s) { button = b; message = s; }} }),
    document: { createElement: () => ({setAttribute() {}}) },
    window: { isSecureContext: true, confirm() { dialogs++; return allowed; } },
    navigator: { geolocation: { getCurrentPosition(ok, deny) { calls++; deny(); } } },
    axios: { get: async path => {
      assert.equal(path, "/api/ftx/browser/access");
      if (reply === null) throw new Error("offline");
      return {data: {actions: reply}};
    } }
  };
  vm.runInNewContext(stripTypeScriptTypes(src) + "\nBrowserCheckIn()", context);
  for (reply of [[], null, ["send"], "check-in", ["check-in", 1]]) {
    await button.onclick();
    assert.equal(dialogs, 0);
    assert.equal(calls, 0);
    assert.equal(button.disabled, false);
  }
  reply = ["check-in"];
  allowed = false;
  await button.onclick();
  assert.equal(dialogs, 1);
  assert.equal(calls, 0);
  allowed = true;
  await button.onclick();
  assert.equal(calls, 1);
  assert.match(message.textContent, /permission denied/);
  const pending = button.onclick();
  cleanup();
  await pending;
  assert.equal(calls, 1);
});

test("fit only the iTAK settings code and stop on upstream drift", () => {
  const paper = '<Paper p="md" shadow="xl" withBorder bg="white">';
  const settings = paper + '\n    <QRCode size={350} value={itakQrString} quietZone={10} />';
  const token = settings.replace("itakQrString", "atakQR.qr_string");
  const result = patchItak(settings + token);
  assert.ok(result.endsWith(token));
  assert.ok(result.includes('maw="100%"'));
  assert.match(result, /maxWidth:.*dvh/);
  assert.match(result, /height: "auto"/);
  assert.ok(result.includes('value={itakQrString} quietZone={10}'));
  assert.throws(() => patchItak(token));
  assert.throws(() => patchItak(settings + settings));
});

// Pull one plain function out of the overlay and run it.
function overlayFunctions(...names) {
  const result = patchMap(source);
  const parts = names.map((name) => {
    const start = result.indexOf("function " + name + "(");
    assert.ok(start >= 0, name);
    return result.slice(start, result.indexOf("\n}\n", start) + 3);
  });
  const code = stripTypeScriptTypes(parts.join("\n"));
  return vm.runInNewContext(code + "\n({" + names.join(",") + "})");
}

test("the map never opens or zooms where nothing is installed", () => {
  const { installedZooms } = overlayFunctions("installedZooms");
  assert.deepEqual([...installedZooms({ min_zoom: 10, max_zoom: 16 })], [10, 16]);
  assert.equal(installedZooms({}), null);
  assert.equal(installedZooms({ min_zoom: 16, max_zoom: 10 }), null);
  const result = patchMap(source);
  assert.match(result, /map.getZoom\(\) < first/);
  assert.match(result, /map.setMinZoom\(levels\[0\]\)/);
});

test("a map shows its title, and its id only when two share a title", () => {
  const { layerName } = overlayFunctions("layerName");
  const maps = [{ id: "a", title: "Topo" }, { id: "b", title: "Topo" }, { id: "c", title: "Photo" }];
  assert.deepEqual(maps.map((m) => layerName(m, maps)), ["Topo (a)", "Topo (b)", "Photo"]);
});

test("the status line is plain and never hides a lost connection", () => {
  const { plainStatus } = overlayFunctions("plainStatus");
  assert.equal(plainStatus(true, "Map: snapshot current"), "Connected");
  assert.match(plainStatus(false, "Map: snapshot current"), /^Not connected/);
  assert.match(plainStatus(true, "Map: snapshot stale"), /may be old/);
  assert.match(plainStatus(true, "Map: snapshot unavailable; last known only"), /may be old/);
  assert.match(plainStatus(false, "Map: access denied"), /Sign in again/);
});

test("chat and check-in stay hidden until the server allows them", () => {
  const result = patchMap(source);
  assert.match(result, /toggle\('ftx-can-chat', chat\)/);
  const css = readFileSync(new URL("../../os/ftx-2027-iec/ftx-participant.css", import.meta.url), "utf8");
  assert.match(css, /\.ftx-participant-map \.ftx-tool \{\s*display: none;/);
  assert.match(css, /\.ftx-can-chat \.ftx-chat/);
});
