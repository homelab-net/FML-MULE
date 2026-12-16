// Exercise the source overlay without downloading the upstream build toolchain.
import assert from "node:assert/strict";
import { test } from "node:test";
import { patchMap } from "../../os/ftx-2027-iec/patch-ots-map.mjs";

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
  assert.match(result, /No local map sources available/);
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


test("participant mode is explicit and preserves a standard map exit", () => {
  const result = patchMap(source);
  assert.match(result, /<ParticipantTools \/>/);
  assert.match(result, /get\('participant'\) === '1'/);
  assert.match(result, /ftx-participant\.css/);
  assert.match(result, /className="ftx-map-paper"/);
  assert.match(result, /exit.href = '\/map'/);
  assert.match(result, /socket.connected \? 'TAK socket connected'/);
  assert.match(result, /classList.remove\('ftx-participant-map'\)/);
  assert.match(result, /wrapper.open = !participantMode\(\)/);
  const local = result.slice(result.indexOf("function ParticipantTools()"),
    result.indexOf("function BrowserCheckIn()"));
  assert.match(local, /getCurrentPosition\(/);
  assert.match(local, /Fix not published to TAK/);
  assert.doesNotMatch(local, /axios\.post|socket\.emit|watchPosition\(/);
});


test("participant kiosk uses explicit document fullscreen with graceful fallback", () => {
  const result = patchMap(source);
  assert.match(result, /document\.documentElement\.requestFullscreen\(\)/);
  assert.match(result, /document\.exitFullscreen\(\)/);
  assert.match(result, /document\.fullscreenEnabled/);
  assert.match(result, /addEventListener\('fullscreenchange'/);
  assert.match(result, /removeEventListener\('fullscreenchange'/);
  assert.match(result, /Browser fullscreen unavailable/);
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
