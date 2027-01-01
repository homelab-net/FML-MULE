import { stripTypeScriptTypes } from "node:module";
import vm from "node:vm";
import { readFileSync } from "node:fs";
// Exercise the source overlay without downloading the upstream build toolchain.
import assert from "node:assert/strict";
import { test } from "node:test";
import { knownFix, patchItak, patchLayout, patchLogin, patchMap, patchPrivateRoute, patchRecovery, positionStamp, positionAge, positionLabel, acceptPosition,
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


test("a location is shared once, by a button that says who will see it", () => {
  const result = patchMap(source);
  assert.match(result, /<BrowserCheckIn \/>/);
  assert.match(result, /Everyone will see where you are now\. It is sent once, not followed\./);
  assert.doesNotMatch(result, /watchPosition\(/);
  assert.match(result, /\/api\/ftx\/browser\/position/);
});


test("the screens use plain words", () => {
  const tools = readFileSync(new URL("../../os/ftx-2027-iec/ftx-map-tools.ts", import.meta.url), "utf8");
  assert.doesNotMatch(tools, /\(lab\)|authoriz|native|'[^']*\b(stream|server|history|contacts)\b[^'/]*\.'/i);
  const result = patchMap(source);
  assert.match(result, /<BrowserGroupChat \/>/);
  assert.match(result, /toolPanel\('Chat', 'chat'\)/);
  assert.match(result, /toolPanel\('Share location', 'location'\)/);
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


const settle = async () => { for (let i = 0; i < 6; i++) await new Promise(resolve => setImmediate(resolve)); };
const mapTools = stripTypeScriptTypes(
  readFileSync(new URL("../../os/ftx-2027-iec/ftx-map-tools.ts", import.meta.url), "utf8"));

// The chat code itself, with a pretend server, clock and page.
function chatWorld(over = {}) {
  const world = {posts: [], sources: [], timers: [], now: 0, ticks: [], page: {}, recent: [], reply: async () => ({data: {}})};
  class Source {
    constructor(path) { this.path = path; this.events = {}; world.sources.push(this); }
    addEventListener(name, act) { this.events[name] = act; }
    close() { this.closed = true; }
    say(name, data = {}) { this.events[name]({data: JSON.stringify(data)}); }
  }
  const env = {
    AbortController, TextEncoder, EventSource: Source, chatRetryDelay, participantMode: () => true,
    performance: {now: () => world.now},
    axios: {
      isAxiosError: error => Boolean(error?.response),
      post: async (path, body) => { world.posts.push([path, body]); return world.reply(path, body); },
      get: async path => ({data: path.endsWith("history") ? {messages: world.recent} : {contacts: world.contacts ?? []}})
    },
    window: {
      isSecureContext: true, EventSource: Source,
      setTimeout: (act, wait) => world.timers.push({act, wait}), clearTimeout() {},
      setInterval: act => { world.ticks.push(act); return 1; }, clearInterval() { world.ticks = []; }
    },
    document: {addEventListener: (name, act) => { world.page[name] = act; }, removeEventListener() {}},
    ...over
  };
  vm.createContext(env);
  vm.runInContext(mapTools, env);
  return {world, env};
}

const line = (id, more = {}) => ({id, sender: "Ann", text: "hi", kind: "group", ...more});

test("chat connects by itself, reads what was missed, and reconnects", async () => {
  const {world, env} = chatWorld();
  const heard = [], said = [];
  const controller = new AbortController();
  const chat = env.chatReception(controller.signal, (list, recent) => heard.push([list.map(m => m.id), recent]),
    words => said.push(words));
  world.recent = [line("old")];
  chat.start();
  chat.start();
  await settle();
  assert.equal(world.sources.length, 1, "starting twice makes one connection");
  assert.equal(world.sources[0].path, "/api/ftx/browser/group-chat/stream");
  world.sources[0].say("ready");
  await settle();
  world.sources[0].say("chat", line("new"));
  world.sources[0].say("chat", {id: "bad"});
  assert.equal(JSON.stringify(heard), JSON.stringify([[["old"], true], [["new"], false]]));
  assert.equal(said.at(-1), "");
  // A phone that slept: silence for 15 seconds is a lost connection.
  world.now = 15000;
  world.page.visibilitychange();
  assert.equal(world.sources[0].closed, true);
  assert.equal(said.at(-1), "Not connected. Trying again.");
  world.timers.at(-1).act();
  await settle();
  assert.equal(world.sources.length, 2);
  // Only connecting is ever posted by itself, never a message.
  assert.deepEqual([...new Set(world.posts.map(post => post[0]))], ["/api/ftx/browser/chat/connect"]);
  controller.abort();
  assert.equal(world.sources[1].closed, true);
  assert.equal(world.ticks.length, 0);
});

test("chat keeps trying while the MULE is away, but not when it is refused", async () => {
  assert.deepEqual([0, 1, 2, 3, 4, 5, 6].map(chatRetryDelay),
    [1000, 2000, 4000, 8000, 16000, null, null]);
  const {world, env} = chatWorld();
  world.reply = async () => { throw {response: {status: 502}}; };
  const said = [];
  const chat = env.chatReception(new AbortController().signal, () => {}, words => said.push(words));
  chat.start();
  await settle();
  for (let i = 0; i < 7; i++) { world.timers.at(-1).act(); await settle(); }
  assert.deepEqual(world.timers.map(timer => timer.wait),
    [1000, 2000, 4000, 8000, 16000, 16000, 16000, 16000]);
  world.reply = async () => { throw {response: {status: 403}}; };
  world.timers.at(-1).act();
  await settle();
  assert.equal(world.timers.length, 8);
  assert.match(said.at(-1), /not open to this account/);
  world.reply = async () => ({data: {}});
  chat.start();
  await settle();
  assert.equal(world.sources.length, 1, "opening chat again tries again");
});

test("messages are kept once, in order, and only the last 64", () => {
  const {env} = chatWorld();
  const ids = list => list.map(m => m.id).join();
  assert.equal(ids(env.chatMerge([line("a"), line("b")], [line("b"), line("mine")])), "a,b,mine");
  const many = Array.from({length: 70}, (_, i) => line(String(i)));
  assert.equal(env.chatMerge(many, []).length, 64);
  assert.equal(env.chatMerge(many, []).at(-1).id, "69");
  assert.equal(env.chatMessage(line("x", {kind: "other"})), null);
  assert.equal(env.chatMessage(line("x", {text: "a".repeat(256)})), null);
  assert.equal(env.chatMessage(null), null);
  assert.equal(env.chatMessage(line("x")).mine, false);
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

test("chat never puts a message in the page as HTML, and says when one was not sent", () => {
  assert.doesNotMatch(mapTools, /innerHTML|insertAdjacentHTML|outerHTML/);
  assert.match(mapTools, /words\.textContent = m\.text/);
  assert.match(mapTools, /encode\(text\)\.length > 255/);
  assert.match(mapTools, /Not sent\. Tap Send to try again\./);
  assert.match(mapTools, /The MULE did not answer\. If your message is not above, tap Send again\./);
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

test("location requires current access before the phone is asked, then at most one fix", async () => {
  const result = patchMap(source);
  const src = result.slice(result.indexOf("const browserTasks ="), result.indexOf("function accessPanel(")) +
    result.slice(result.indexOf("function BrowserCheckIn()"), result.indexOf("type ChatMessage ="));
  let calls = 0, reply = [], button, message, cleanup;
  const wrapper = { open: true };
  const context = {
    AbortController, participantMode: () => true, socket: { connected: true },
    useMap: () => ({}),
    useEffect: effect => { cleanup = effect(); },
    L: { Control: class { addTo() { this.onAdd(); } remove() {} } },
    toolPanel: () => ({ wrapper, panel: {append(s, b) { button = b; message = s; }} }),
    document: { createElement: () => ({setAttribute() {}}) },
    window: { isSecureContext: true },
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
    assert.equal(calls, 0);
    assert.equal(button.disabled, false);
  }
  reply = ["check-in"];
  await button.onclick();
  assert.equal(calls, 1);
  assert.match(message.textContent, /did not give its location/);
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

// The lines as they are in OpenTAKServer-UI at the pinned commit.
const layout = [
  "export function DefaultLayout() {",
  "    const loggedIn = JSON.parse(String(localStorage.getItem('loggedIn'))) === true;",
  "    if (!loggedIn) {",
  '        return <Navigate to="/login" />;',
  "    }",
  "}",
].join("\n");
const privateRoute = [
  "const PrivateRoute = () => {",
  "  const loggedIn = JSON.parse(String(localStorage.getItem('loggedIn'))) === true;",
  '  return loggedIn ? <Outlet /> : <Navigate to="/login" />;',
  "};",
].join("\n");
const login = "        ).then(r => {\n            navigate('/dashboard');\n        });";

// Run the guard as the browser would, with or without the setup page's mark.
function guard(patched, cookie, signedIn) {
  const body = patched.replace(/<[^>]+\/>/g, "'upstream sign-in'")
    .replace("export function", "function");
  const went = [];
  const run = new vm.Script(body + "\n;[" + (patched.includes("DefaultLayout")
    ? "DefaultLayout()" : "PrivateRoute()") + ", went]");
  const [shown] = run.runInNewContext({
    document: { cookie }, went,
    window: { location: { replace: to => went.push(to) } },
    localStorage: { getItem: () => String(signedIn) }, JSON, String,
  });
  return { shown, went };
}

test("a participant is sent to the join page, never OpenTAKServer's sign-in", () => {
  for (const patched of [patchLayout(layout), patchPrivateRoute(privateRoute)]) {
    const typeless = patched.replace("(): boolean", "()");
    assert.deepEqual(guard(typeless, "other=1", false), { shown: null, went: ["/join/"] });
    // The administrator, marked by the setup page, still gets OpenTAKServer's own.
    assert.deepEqual(guard(typeless, "a=b; ftxots=1", false),
      { shown: "upstream sign-in", went: [] });
    // Someone signed in already is not moved.
    assert.equal(guard(typeless, "", true).went.length, 0);
  }
});

test("after OpenTAKServer's sign-in, only the administrator goes to its dashboard", () => {
  const patched = patchLogin(login);
  assert.match(patched, /administrator'\) === 'true' \? '\/dashboard' : '\/map\?participant=1'/);
  assert.throws(() => patchLogin(login + login), /sign-in page/);
  assert.throws(() => patchLayout(layout.replace("/login", "/signin")), /layout/);
  assert.throws(() => patchPrivateRoute(privateRoute + privateRoute), /private route/);
});

test("a contact with no place is not drawn at 0, 0", () => {
  assert.equal(knownFix({ latitude: 39.2, longitude: -98.4 }), true);
  assert.equal(knownFix({ latitude: 0, longitude: 0 }), false);
  assert.equal(knownFix({ latitude: 0, longitude: -98.4 }), true);  // the equator is real
  assert.equal(knownFix(null), false);
  assert.equal(knownFix({ latitude: 91, longitude: 0 }), false);
  assert.match(patchRecovery(recoveryFixture), /const valid = knownFix\(fix\);/);
  assert.match(patchRecovery(recoveryFixture), /function knownFix\(fix: any\): boolean/);
});

test("the live camera says before a person starts whether they will be recorded", () => {
  const live = readFileSync(new URL("../../os/ftx-2027-iec/ftx-live-video.ts", import.meta.url), "utf8");
  const {valid, note} = vm.runInNewContext(
    stripTypeScriptTypes(live) + "\n({valid: liveStateValid, note: liveRecordNote})", {});
  const state = {on: true, live: false, mine: false, slow: "", who: "", ended: "", left: 0, watching: 0};
  assert.equal(valid(state), true);
  assert.equal(valid({...state, recorded: true, unrecorded: ""}), true);
  assert.equal(valid({...state, recorded: "yes"}), false);
  assert.equal(valid({...state, unrecorded: 1}), false);
  assert.match(note(true), /This is recorded\. The MULE keeps it 30 days/);
  assert.match(note(false), /records nothing/);
  // The preview shows the note, and Start says which note was shown.
  assert.match(live, /mode === 'preview'\n\s+\? liveRecordNote\(Boolean\(state\?\.recorded\)\)/);
  assert.match(live, /const told = state\?\.recorded \? 'share\?recorded=1' : 'share';/);
  assert.match(live, /await run\('Starting', 'sharing', told,/);
});

test("voice says who talks, what an old browser lacks, and what an iPhone does", async () => {
  const live = readFileSync(new URL("../../os/ftx-2027-iec/ftx-live-video.ts", import.meta.url), "utf8");
  const run = (extra) => vm.runInNewContext(stripTypeScriptTypes(live)
    + "\n({valid: voiceStateValid, line: voiceLine, resample: voiceResample, supported: voiceSupported,"
    + " note: VOICE_NOTE, old: VOICE_OLD, config: VOICE_CONFIG})", extra);
  const {valid, line, resample, note, old, config} = run({});
  const state = {t: "state", on: true, people: 2, most: 10, who: "", mine: false, left: 0, ended: ""};
  assert.equal(valid(state), true);
  assert.equal(valid({...state, port: 8447, slow: ""}), true);
  assert.equal(valid({...state, who: 1}), false);
  assert.equal(valid({...state, t: "refused"}), false);
  assert.equal(line({...state, who: "ALPHA"}, true), "ALPHA is talking.");
  assert.equal(line({...state, who: "ALPHA", mine: true, left: 12}, true), "You are talking. 12 s left.");
  assert.match(line(state, true), /Nobody is talking/);
  assert.match(line({...state, ended: "Your 30 seconds are over."}, true), /30 seconds/);
  assert.match(note, /On an iPhone, voice may stop when another app is in front or the phone is locked/);
  assert.match(note, /Nothing is recorded/);
  assert.deepEqual({...config}, {codec: "opus", sampleRate: 48000, numberOfChannels: 1, bitrate: 24000});
  assert.equal(resample(new Float32Array(441), 44100).length, 480);
  const same = new Float32Array([0.5, -0.5]);
  assert.equal(resample(same, 48000), same);

  // A browser without WebCodecs' Opus is told that voice does not work there.
  const fake = (supported) => ({
    window: {isSecureContext: true}, navigator: {mediaDevices: {getUserMedia() {}}},
    AudioWorkletNode: function () {},
    AudioEncoder: {isConfigSupported: async (c) => ({supported, config: c})},
    AudioDecoder: {isConfigSupported: async (c) => ({supported: true, config: c})},
  });
  assert.equal(await run(fake(true)).supported(), "");
  assert.equal(await run(fake(false)).supported(), old);
  assert.equal(await run({window: {isSecureContext: true}, navigator: {}}).supported(), old);
  assert.match(old, /iOS 26/);
  // A browser that never connected is sent to accept the certificate of voice's port.
  assert.match(live, /trust\.href = origin \+ '\/';/);
  assert.match(live, /: VOICE_TRUST;/);
  // The map carries the panel.
  assert.match(patchMap(source), /<PushToTalk \/>/);
  assert.match(patchMap(source), /function PushToTalk\(\)/);
});
