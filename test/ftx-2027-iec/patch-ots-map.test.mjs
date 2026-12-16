// Exercise the source overlay without downloading the upstream build toolchain.
import assert from "node:assert/strict";
import { test } from "node:test";
import { patchMap } from "../../os/ftx-2027-iec/patch-ots-map.mjs";

const source = [
  "import { TileLayer, useMap, WMSTileLayer } from 'react-leaflet';",
  "export default function Map() {",
  "    return (",
  "                    <LayersControl>",
  '                        <LayersControl.BaseLayer name="OSM" checked>',
  '                            <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />',
  "                        </LayersControl.BaseLayer>",
  "                    </LayersControl>",
  '                    <LayersControl.Overlay name="Google Terrain Overlay" />',
  "                    <FullscreenControl />",
  "    );",
  "}"
].join("\n");

test("overlay replaces external layer controls, not the existing map", () => {
  const result = patchMap(source);
  assert.match(result, /<LocalBasemaps \/>/);
  assert.match(result, /\/ftx-map-manifest\.json/);
  assert.match(result, /\/ftx-tiles\//);
  assert.match(result, /<FullscreenControl \/>/);
  assert.doesNotMatch(result, /openstreetmap\.org|WMSTileLayer|Google Terrain Overlay/);
  assert.match(result, /No local maps installed/);
});

test("source drift and residual external tiles are rejected", () => {
  assert.throws(() => patchMap(source.replace('name="OSM"', 'name="Changed"')));
  assert.throws(() => patchMap(source + '\n// http://mt0.google.com/'));
});
