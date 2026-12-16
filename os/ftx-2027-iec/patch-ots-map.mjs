// Apply the FTX map-only overlay to the pinned upstream OTS UI source.
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

export const upstreamCommit = "e2a9976b0494acadc777a2f94923c84348ff48a1";

const localLayers = `                    <LocalBasemaps />`;

const component = `
type LocalMap = {
    id: string;
    title: string;
    min_zoom: number;
    max_zoom: number;
    attribution: string;
    pull?: { bounds?: number[] };
};

function localMapValid(value: unknown): value is LocalMap {
    if (!value || typeof value !== 'object') return false;
    const m = value as LocalMap;
    return typeof m.id === 'string' && /^[a-z0-9][a-z0-9-]{0,40}$/.test(m.id)
        && typeof m.title === 'string' && typeof m.attribution === 'string'
        && Number.isInteger(m.min_zoom) && Number.isInteger(m.max_zoom)
        && m.min_zoom >= 0 && m.max_zoom <= 20 && m.min_zoom <= m.max_zoom;
}

function escapeAttribution(value: string): string {
    return value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;').replaceAll("'", '&#39;');
}

function LocalBasemaps() {
    const map = useMap();
    const [maps, setMaps] = useState<LocalMap[]>([]);
    const [status, setStatus] = useState('Loading local maps');
    useEffect(() => {
        const controller = new AbortController();
        fetch('/ftx-map-manifest.json', {cache: 'no-store', signal: controller.signal})
            .then(r => {
                if (!r.ok) throw new Error('Map manifest unavailable');
                return r.json();
            }).then(data => {
                if (controller.signal.aborted) return;
                const entries: LocalMap[] = Array.isArray(data.maps)
                    ? data.maps.filter(localMapValid) : [];
                setMaps(entries);
                setStatus(entries.length ? '' : 'No local maps installed');
                const b = entries[0]?.pull?.bounds;
                if (Array.isArray(b) && b.length === 4 && b.every(Number.isFinite)
                    && b[0] >= -180 && b[2] <= 180 && b[1] >= -85 && b[3] <= 85
                    && b[0] < b[2] && b[1] < b[3]) {
                    map.fitBounds([[b[1], b[0]], [b[3], b[2]]]);
                }
            }).catch(() => {
                if (!controller.signal.aborted) setStatus('Local maps unavailable');
            });
        return () => controller.abort();
    }, [map]);
    useEffect(() => {
        if (!status) return;
        const control = new L.Control({position: 'bottomleft'});
        control.onAdd = () => {
            const el = L.DomUtil.create('div', 'leaflet-bar');
            el.style.background = 'white';
            el.style.color = 'black';
            el.style.padding = '0.5rem';
            el.textContent = status;
            return el;
        };
        control.addTo(map);
        return () => { control.remove(); };
    }, [map, status]);
    return (
        <LayersControl>
            {maps.map((m, index) => (
                <LayersControl.BaseLayer key={m.id} name={escapeAttribution(m.title)}
                    checked={index === 0}>
                    <TileLayer url={'/ftx-tiles/' + m.id + '/{z}/{x}/{y}'}
                        attribution={escapeAttribution(m.attribution)}
                        minZoom={0} maxZoom={20} minNativeZoom={m.min_zoom}
                        maxNativeZoom={m.max_zoom} noWrap />
                </LayersControl.BaseLayer>
            ))}
        </LayersControl>
    );
}

`;

export function patchMap(source) {
    const first = '                    <LayersControl>\n                        <LayersControl.BaseLayer name="OSM" checked>';
    const last = '                    <FullscreenControl />';
    const start = source.indexOf(first);
    const end = source.indexOf(last, start);
    const entry = "export default function Map() {";
    const imported = "TileLayer, useMap, WMSTileLayer";
    if (start < 0 || end < 0 || !source.includes(entry) || !source.includes(imported)
        || !source.slice(start, end).includes("Google Terrain Overlay")) {
        throw new Error("Pinned OTS map source differs; review overlay before upgrading");
    }
    const patched = (source.slice(0, start) + localLayers + "\n" + source.slice(end))
        .replace(imported, "TileLayer, useMap")
        .replace(entry, component + entry);
    if (/tile\.openstreetmap\.org|mt[01]\.google\.com|maptiles\.arcgis\.com|server\.arcgisonline\.com|mesonet\.agron\.iastate\.edu|www\.google\.com\/maps\/vt/.test(patched)) {
        throw new Error("External basemap survived patch");
    }
    return patched;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
    if (process.argv.length !== 3) throw new Error("usage: node patch-ots-map.mjs UPSTREAM_CHECKOUT");
    const file = resolve(process.argv[2], "src/pages/Map/Map.tsx");
    writeFileSync(file, patchMap(readFileSync(file, "utf8")));
}
