// Apply the FTX map and iTAK sizing overlay to the pinned upstream OTS UI source.
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

export const upstreamCommit = "e2a9976b0494acadc777a2f94923c84348ff48a1";

const localLayers = `                    <LocalBasemaps />\n                    <BrowserCheckIn />
                    <BrowserGroupChat />
                    <ParticipantTools />
                    <LiveVideo />
                    <PushToTalk />`;
const mapTools = readFileSync(new URL("./ftx-map-tools.ts", import.meta.url), "utf8");
const liveVideo = readFileSync(new URL("./ftx-live-video.ts", import.meta.url), "utf8");

const component = `
type LocalMap = {
    id: string;
    title: string;
    min_zoom?: number;
    max_zoom?: number;
    attribution: string;
    pull?: { bounds?: number[] };
    request_min_zoom?: number;
    request_max_zoom?: number;
};

function localMapValid(value: unknown): value is LocalMap {
    if (!value || typeof value !== 'object') return false;
    const m = value as LocalMap;
    return typeof m.id === 'string' && /^[a-z0-9][a-z0-9-]{0,40}$/.test(m.id)
        && typeof m.title === 'string' && typeof m.attribution === 'string';
}

function requestZooms(m: LocalMap): [number, number] {
    // Installed coverage is not the limit of a logical source. The service
    // decides whether a requested tile is a local hit, peer hit, WAN hit or miss.
    const min = m.request_min_zoom ?? 0;
    const max = m.request_max_zoom ?? 20;
    return Number.isInteger(min) && Number.isInteger(max) && min >= 0
        && max <= 20 && min <= max ? [min, max] : [0, 20];
}

function mapOrigin(config: unknown): string {
    if (!config || typeof config !== 'object') throw new Error('Invalid map configuration');
    const c = config as { origin?: unknown; local_origin?: unknown };
    if (c.origin === '') return '';
    if (typeof c.origin !== 'string' || c.origin !== c.local_origin)
        throw new Error('Invalid map origin');
    const local = new URL(c.origin);
    if (local.protocol !== 'https:' || !local.hostname.startsWith('maps.')
        || local.origin !== c.origin || local.username || local.password)
        throw new Error('Invalid local map origin');
    return local.origin;
}

// Installed levels, as the manifest gives them. Outside them there is only gray.
function installedZooms(m: LocalMap): [number, number] | null {
    const min = m.min_zoom, max = m.max_zoom;
    return Number.isInteger(min) && Number.isInteger(max) && min! >= 0 && max! <= 20
        && min! <= max! ? [min!, max!] : null;
}

// The title alone, unless two maps share one.
function layerName(m: LocalMap, maps: LocalMap[]): string {
    return maps.filter(other => other.title === m.title).length > 1
        ? m.title + ' (' + m.id + ')' : m.title;
}

function escapeAttribution(value: string): string {
    return value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;').replaceAll("'", '&#39;');
}

function LocalBasemaps() {
    const map = useMap();
    const [maps, setMaps] = useState<LocalMap[]>([]);
    const [status, setStatus] = useState('Loading the map');
    const [origin, setOrigin] = useState('');
    const [selected, setSelected] = useState('');
    useEffect(() => {
        const controller = new AbortController();
        let fitted = false;
        let loading = false;
        async function refresh() {
            if (loading || controller.signal.aborted) return;
            loading = true;
            try {
                const options = {cache: 'no-store' as const, signal: controller.signal};
                const config = await fetch('/ftx-map-config.json', options);
                if (!config.ok) throw new Error('Map configuration unavailable');
                const base = mapOrigin(await config.json());
                const response = await fetch(base + '/map-manifest.json',
                    {...options, credentials: 'omit'});
                if (!response.ok) throw new Error('Map manifest unavailable');
                const data = await response.json();
                if (controller.signal.aborted) return;
                // A future logical source catalog may include sources with no
                // installed tiles. Existing FTX manifests list installed maps.
                const catalog = Array.isArray(data.sources) ? data.sources : data.maps;
                const entries: LocalMap[] = Array.isArray(catalog)
                    ? catalog.filter(localMapValid) : [];
                setOrigin(base);
                setMaps(previous => JSON.stringify(previous) === JSON.stringify(entries)
                    ? previous : entries);
                setSelected(previous => entries.some(m => m.id === previous)
                    ? previous : (entries[0]?.id ?? ''));
                setStatus(entries.length ? '' : 'No map is loaded on this node. People still show.');
                const b = entries[0]?.pull?.bounds;
                if (!fitted && Array.isArray(b) && b.length === 4 && b.every(Number.isFinite)
                    && b[0] >= -180 && b[2] <= 180 && b[1] >= -85 && b[3] <= 85
                    && b[0] < b[2] && b[1] < b[3]) {
                    map.fitBounds([[b[1], b[0]], [b[3], b[2]]]);
                    // A small screen fits the area only by zooming out past the
                    // map's first level, where nothing is drawn.
                    const first = installedZooms(entries[0])?.[0];
                    if (first !== undefined && map.getZoom() < first)
                        map.setView(map.getCenter(), first, {animate: false});
                }
                if (entries.length) fitted = true;
            } catch {
                if (!controller.signal.aborted) setStatus('The map did not load. Trying again.');
            } finally {
                loading = false;
            }
        }
        void refresh();
        const timer = window.setInterval(refresh, 30000);
        return () => { window.clearInterval(timer); controller.abort(); };
    }, [map]);
    useEffect(() => {
        if (!status) return;
        const control = new L.Control({position: 'bottomleft'});
        control.onAdd = () => {
            const el = L.DomUtil.create('div', 'leaflet-bar');
            el.style.background = 'white';
            el.style.color = 'black';
            el.style.padding = '0.5rem';
            el.setAttribute('role', 'status');
            el.textContent = status;
            return el;
        };
        control.addTo(map);
        return () => { control.remove(); };
    }, [map, status]);
    useEffect(() => {
        function changed(event: L.LayersControlEvent) {
            const source = maps.find(m => event.name === escapeAttribution(layerName(m, maps)));
            if (source) setSelected(source.id);
        }
        map.on('baselayerchange', changed);
        return () => { map.off('baselayerchange', changed); };
    }, [map, maps]);
    useEffect(() => {
        if (!participantMode()) return;
        const source = maps.find(m => m.id === selected);
        const levels = source && installedZooms(source);
        if (!levels) return;
        map.setMinZoom(levels[0]);
        map.setMaxZoom(levels[1]);
        return () => { map.setMinZoom(0); map.setMaxZoom(20); };
    }, [map, maps, selected]);
    return (
        <LayersControl>
            {maps.map(m => {
                const [minZoom, maxZoom] = requestZooms(m);
                return (
                    <LayersControl.BaseLayer key={m.id}
                        name={escapeAttribution(layerName(m, maps))}
                        checked={selected === m.id}>
                        <TileLayer url={origin + '/tiles/' + m.id + '/{z}/{x}/{y}'}
                            attribution={escapeAttribution(m.attribution)}
                            minZoom={minZoom} maxZoom={maxZoom} noWrap />
                    </LayersControl.BaseLayer>
                );
            })}
        </LayersControl>
    );
}

// Keep the upstream administrative map available; participant mode is explicit.
function participantMode(): boolean {
    return new URLSearchParams(window.location.search).get('participant') === '1';
}

// Icons are decorative; visible labels remain the accessible control names.
function toolLabel(element: HTMLElement, label: string, path: string) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    svg.setAttribute('class', 'ftx-tool-icon');
    const outline = document.createElementNS(svg.namespaceURI, 'path');
    outline.setAttribute('d', path);
    svg.append(outline);
    const caption = document.createElement('span');
    caption.textContent = label;
    element.replaceChildren(svg, caption);
}

// One plain line for the person; the exact state stays on the map container.
function plainStatus(connected: boolean, state: string): string {
    if (state === 'Map: access denied') return 'Sign in again to see people';
    if (!connected) return 'Not connected. Showing last known positions';
    if (state === 'Map: snapshot current' || state === 'Map: refreshing snapshot')
        return 'Connected';
    if (state === 'Map: awaiting snapshot') return 'Connected. Finding people';
    return 'Connected. Positions may be old';
}

function toolPanel(label: string, name: string) {
    const wrapper = L.DomUtil.create('details', 'leaflet-bar ftx-tool ftx-' + name) as HTMLDetailsElement;
    const summary = document.createElement('summary');
    if (participantMode()) {
        const icon = name === 'access'
            ? 'M4 6h16 M4 12h16 M4 18h16'
            : name === 'chat'
            ? 'M4 4h16v12H9l-5 4V4z M8 8h8 M8 12h6'
            : name === 'live'
            ? 'M3 6h12v12H3z M15 10l6-3v10l-6-3'
            : name === 'voice'
            ? 'M9 3h6v11H9z M5 11a7 7 0 0 0 14 0 M12 18v3 M8 21h8'
            : 'M12 3v4 M12 17v4 M3 12h4 M17 12h4 M12 7a5 5 0 1 0 0 10a5 5 0 1 0 0-10';
        toolLabel(summary, label, icon);
    } else summary.textContent = label;
    const panel = L.DomUtil.create('div', 'ftx-tool-panel', wrapper);
    wrapper.prepend(summary);
    wrapper.open = !participantMode();
    wrapper.addEventListener('toggle', () => {
        if (!participantMode() || !wrapper.open) return;
        document.querySelectorAll<HTMLDetailsElement>('.ftx-tool[open]').forEach(other => {
            if (other !== wrapper) other.open = false;
        });
    });
    wrapper.addEventListener('keydown', event => {
        if (event.key !== 'Escape' || !participantMode() || !wrapper.open) return;
        event.preventDefault();
        event.stopPropagation();
        wrapper.open = false;
        summary.focus();
    });
    L.DomEvent.disableClickPropagation(wrapper);
    L.DomEvent.disableScrollPropagation(wrapper);
    return {wrapper, panel};
}

const browserTasks = new globalThis.Map<string, string>([
    ['check-in', 'Location · Share one location with consent'],
    ['send', 'Chat · Send to an authorized group'],
    ['receive', 'Chat · Connect to receive live messages'],
    ['history', 'Chat · Refresh recent authorized history']
]);

async function browserActions(signal: AbortSignal): Promise<string[]> {
    const {data} = await axios.get('/api/ftx/browser/access', {
        withCredentials: true, signal, timeout: 10000
    });
    if (!Array.isArray(data?.actions) ||
        !data.actions.every((key: unknown) => typeof key === 'string' && browserTasks.has(key)))
        throw new Error('Unknown actions');
    return data.actions;
}

function accessPanel() {
    const {wrapper, panel} = toolPanel('Access', 'access');
    const note = document.createElement('div');
    note.setAttribute('role', 'status');
    const list = document.createElement('ul');
    const refresh = document.createElement('button');
    refresh.type = 'button';
    refresh.textContent = 'Check again';
    panel.append(note, list, refresh);
    let controller: AbortController | undefined;
    function clear() {
        controller?.abort();
        list.replaceChildren();
        note.textContent = 'Access unknown. Reconnect and check again.';
    }
    async function read() {
        clear();
        if (!wrapper.open || !socket.connected) return;
        controller = new AbortController();
        const {signal} = controller;
        note.textContent = 'Checking account permissions…';
        try {
            const actions = await browserActions(signal);
            if (signal.aborted || !wrapper.open) return;
            for (const [key, label] of browserTasks) {
                if (!actions.includes(key)) continue;
                const row = document.createElement('li');
                row.textContent = label;
                list.append(row);
            }
            const time = new Date().toLocaleTimeString();
            note.textContent = (list.childElementCount
                ? 'Browser permissions checked at ' + time + '. Each request is checked again.'
                : 'Map only at ' + time + '. Use native TAK for other tasks.');
        } catch {
            if (!signal.aborted) note.textContent = 'Access unknown. Sign in again or ask the administrator.';
        }
    }
    refresh.onclick = () => void read();
    wrapper.addEventListener('toggle', () => void read());
    socket.on('disconnect', clear);
    return {wrapper, dispose: () => {
        socket.off('disconnect', clear);
        clear();
    }};
}

function ParticipantTools() {
    const map = useMap();
    useEffect(() => {
        if (!participantMode()) return;
        document.body.classList.add('ftx-participant-map');
        const statusControl = new L.Control({position: 'topleft'});
        let status: HTMLDivElement;
        const update = () => {
            const state = map.getContainer().dataset.ftxMapState || 'Map: awaiting snapshot';
            status.textContent = plainStatus(socket.connected, state);
            status.dataset.connected = String(socket.connected);
        };
        statusControl.onAdd = () => {
            status = L.DomUtil.create('div', 'leaflet-bar ftx-connection') as HTMLDivElement;
            status.setAttribute('role', 'status');
            update();
            return status;
        };
        statusControl.addTo(map);
        map.attributionControl?.setPrefix(false);
        // Chat and check-in appear only when the server says this account may
        // use them. The server still checks every request.
        const asked = new AbortController();
        const offer = async () => {
            let actions: string[] = [];
            try {
                actions = await browserActions(asked.signal);
            } catch {
                // Unknown is treated as not allowed; asked again on reconnect.
            }
            if (asked.signal.aborted) return;
            const chat = ['send', 'receive', 'history'].some(key => actions.includes(key));
            document.body.classList.toggle('ftx-can-check-in', actions.includes('check-in'));
            document.body.classList.toggle('ftx-can-chat', chat);
            if (chat) document.dispatchEvent(new Event('ftx-chat-offered'));
        };
        void offer();
        socket.on('connect', offer);
        socket.on('connect', update);
        socket.on('disconnect', update);
        map.on('ftxmapstate', update);
        const tools = new L.Control({position: 'topright'});
        let disposed = false;
        let localFix: L.Circle | undefined;
        let corner = 0;
        let removeFullscreenListener = () => {};
        let ownsFullscreen = false;
        tools.onAdd = () => {
            const panel = L.DomUtil.create('div', 'leaflet-bar ftx-map-tools');
            L.DomEvent.disableClickPropagation(panel);
            const center = document.createElement('button');
            center.type = 'button';
            toolLabel(center, 'Find me',
                'M12 3v4 M12 17v4 M3 12h4 M17 12h4 M12 7a5 5 0 1 0 0 10a5 5 0 1 0 0-10');
            center.disabled = !window.isSecureContext || !navigator.geolocation;
            const note = document.createElement('div');
            note.setAttribute('role', 'status');
            note.hidden = true;
            center.onclick = () => {
                if (disposed || center.disabled) return;
                center.disabled = true;
                navigator.geolocation.getCurrentPosition(position => {
                    if (disposed) return;
                    const {latitude, longitude, accuracy} = position.coords;
                    const point: L.LatLngExpression = [latitude, longitude];
                    localFix?.remove();
                    localFix = L.circle(point, {radius: accuracy, color: '#1677d2',
                        fillOpacity: 0.15}).addTo(map);
                    map.setView(point, Math.max(map.getZoom(), 14));
                    note.textContent = 'Only you can see this';
                    note.hidden = false;
                    center.disabled = false;
                }, () => {
                    if (disposed) return;
                    note.textContent = 'Your phone did not share its location';
                    note.hidden = false;
                    center.disabled = false;
                }, {maximumAge: 0, timeout: 30000});
            };
            const fullscreen = document.createElement('button');
            fullscreen.type = 'button';
            fullscreen.className = 'ftx-kiosk-toggle';
            const fullscreenStatus = document.createElement('div');
            fullscreenStatus.setAttribute('role', 'status');
            const canFullscreen = document.fullscreenEnabled
                && typeof document.documentElement.requestFullscreen === 'function';
            const updateFullscreen = () => {
                const active = Boolean(document.fullscreenElement);
                toolLabel(fullscreen, active ? 'Exit full screen' : 'Full screen', active
                    ? 'M4 9h5V4 M20 9h-5V4 M4 15h5v5 M20 15h-5v5'
                    : 'M9 4H4v5 M15 4h5v5 M4 15v5h5 M20 15v5h-5');
                fullscreen.setAttribute('aria-pressed', String(active));
                fullscreen.disabled = !canFullscreen && !active;
                fullscreen.hidden = fullscreen.disabled;
                if (!active) ownsFullscreen = false;
                map.invalidateSize();
            };
            updateFullscreen();
            document.addEventListener('fullscreenchange', updateFullscreen);
            removeFullscreenListener = () =>
                document.removeEventListener('fullscreenchange', updateFullscreen);
            fullscreen.onclick = async () => {
                if (disposed || fullscreen.disabled) return;
                fullscreen.disabled = true;
                try {
                    if (document.fullscreenElement) {
                        await document.exitFullscreen();
                        ownsFullscreen = false;
                    } else {
                        // Use the document so tool sheets and dialogs remain visible.
                        await document.documentElement.requestFullscreen();
                        ownsFullscreen = true;
                        if (disposed && document.fullscreenElement)
                            await document.exitFullscreen();
                    }
                    fullscreenStatus.textContent = '';
                } catch {
                    if (!disposed) fullscreenStatus.textContent = 'Full screen did not open';
                } finally {
                    if (!disposed) updateFullscreen();
                }
            };
            panel.append(center, note);
            // Seldom used, so it is in the corner menu with the map layers.
            corner = window.requestAnimationFrame(() => {
                const layers = document.querySelector('.leaflet-control-layers-list');
                if (!disposed) (layers ?? panel).append(fullscreen, fullscreenStatus);
            });
            return panel;
        };
        tools.addTo(map);
        const access = accessPanel();
        const accessControl = new L.Control({position: 'bottomleft'});
        accessControl.onAdd = () => access.wrapper;
        accessControl.addTo(map);
        const frame = window.requestAnimationFrame(() => map.invalidateSize());
        return () => {
            disposed = true;
            asked.abort();
            socket.off('connect', offer);
            window.cancelAnimationFrame(frame);
            window.cancelAnimationFrame(corner);
            socket.off('connect', update);
            socket.off('disconnect', update);
            map.off('ftxmapstate', update);
            removeFullscreenListener();
            if (ownsFullscreen && document.fullscreenElement)
                void document.exitFullscreen().catch(() => {});
            access.dispose();
            accessControl.remove();
            statusControl.remove();
            tools.remove();
            localFix?.remove();
            document.body.classList.remove('ftx-participant-map', 'ftx-can-check-in', 'ftx-can-chat');
        };
    }, [map]);
    return null;
}

`;


// Position age is a display heuristic, not a native CoT stale-time guarantee.
export function positionStamp(value) {
    if (typeof value !== "string" || !/(Z|[+-]\d\d:\d\d)$/.test(value)) return null;
    const stamp = Date.parse(value);
    return Number.isFinite(stamp) ? stamp : null;
}

export function positionAge(stamp, now, connected) {
    if (stamp === null || stamp > now + 30000) return "Unknown age";
    if (now - stamp >= 120000) return "Stale";
    return connected ? "Recent position" : "Last known";
}

// What a searcher needs beside a name: how long ago they were there.
export function positionLabel(name, age, stamp, now) {
    if (age === "Recent position") return name;
    if (age === "Unknown age" || stamp === null) return name + ", time unknown";
    const minutes = Math.max(0, Math.floor((now - stamp) / 60000));
    if (minutes < 1) return name + ", last seen just now";
    if (minutes < 60) return name + ", " + minutes + " min ago";
    const hours = Math.floor(minutes / 60);
    return name + ", " + (hours < 48 ? hours + " h ago" : Math.floor(hours / 24) + " days ago");
}

export function acceptPosition(previous, incoming) {
    return previous === null || (incoming !== null && incoming >= previous);
}

// A place a TAK app really reported. 0, 0 is what a phone that never knew where it
// was sends, and a chat without a place carries; drawn, it puts the person in the
// sea off Africa, and the map goes there (the iPhone session of 2026-12-30).
export function knownFix(fix) {
    return Boolean(fix) && typeof fix.latitude === "number"
        && typeof fix.longitude === "number" && Number.isFinite(fix.latitude)
        && Number.isFinite(fix.longitude) && Math.abs(fix.latitude) <= 90
        && Math.abs(fix.longitude) <= 180 && !(fix.latitude === 0 && fix.longitude === 0);
}

export function chatRetryDelay(attempt) {
    return Number.isInteger(attempt) && attempt >= 0 && attempt < 5
        ? 1000 * 2 ** attempt : null;
}

// A snapshot can replace or remove only objects untouched since it began.
export function overlayPlan(known, touched, incoming, started) {
    const present = new Set(incoming);
    return {
        update: [...present].filter(key => (touched.get(key) ?? 0) <= started),
        remove: [...known].filter(key => !present.has(key) && (touched.get(key) ?? 0) <= started),
    };
}

export function patchRecovery(source) {
    const replace = (old, next) => {
        if (!source.includes(old)) throw new Error("Pinned OTS recovery anchor differs");
        source = source.replace(old, () => next);
    };
    const section = (start, end, next) => {
        const a = source.indexOf(start);
        const b = source.indexOf(end, a);
        if (a < 0 || b < 0) throw new Error("Pinned OTS recovery section differs");
        source = source.slice(0, a) + next + source.slice(b);
    };
    const helpers = positionStamp.toString().replace("export ", "")
        .replace("positionStamp(value)", "positionStamp(value: unknown): number | null")
        + "\n" + positionAge.toString().replace("export ", "")
        .replace("positionAge(stamp, now, connected)",
            "positionAge(stamp: number | null, now: number, connected: boolean): string")
        + "\n" + positionLabel.toString().replace("export ", "")
        .replace("positionLabel(name, age, stamp, now)",
            "positionLabel(name: string, age: string, stamp: number | null, now: number): string")
        + "\n" + acceptPosition.toString().replace("export ", "")
        .replace("acceptPosition(previous, incoming)",
            "acceptPosition(previous: number | null, incoming: number | null): boolean")
        + "\n" + knownFix.toString().replace("export ", "")
        .replace("knownFix(fix)", "knownFix(fix: any): boolean")
        + "\n" + chatRetryDelay.toString().replace("export ", "")
        .replace("chatRetryDelay(attempt)", "chatRetryDelay(attempt: number): number | null");
    const overlayHelper = overlayPlan.toString().replace("export ", "")
        .replace("overlayPlan(known, touched, incoming, started)",
            "overlayPlan(known: Iterable<string>, touched: globalThis.Map<string, number>, incoming: string[], started: number)");
    replace("export default function Map() {", helpers + "\n" + overlayHelper + "\nexport default function Map() {");
    replace("    const [haveMapState, setHaveMapState] = useState(false);", `
    const [participantMarkers] = useState(() => new globalThis.Map<string, L.Marker>());
    const [participantInfo] = useState(() => new globalThis.Map<string, any>());
    const [participantTimes] = useState(() => new globalThis.Map<string, number | null>());
    const [snapshotState] = useState(() => ({denied: false}));
`);
    for (const name of ["eudsLayer", "rbLinesLayer", "markersLayer", "fovsLayer"])
        replace("    const " + name + " = new L.LayerGroup();",
            "    const [" + name + "] = useState(() => new L.LayerGroup());");
    section("    function addEud(eud:any) {", "    function MapContext() {", `
    function renderParticipant(uid: string) {
        const marker = participantMarkers.get(uid);
        const eud = participantInfo.get(uid);
        if (!marker || !eud) return;
        const age = positionAge(participantTimes.get(uid) ?? null, Date.now(),
            socket.connected && eud.last_status !== 'Disconnected');
        marker.setOpacity(age === 'Recent position' ? 1 : 0.7);
        const tooltip = document.createElement('span');
        tooltip.textContent = positionLabel(eud.callsign || uid, age,
            participantTimes.get(uid) ?? null, Date.now());
        marker.setTooltipContent(tooltip);
        if (age !== 'Recent position' && Object.hasOwn(fovs, uid)) {
            fovsLayer.removeLayer(fovs[uid]);
            delete fovs[uid];
        }
    }

    function addEud(eud:any) {
        if (!eud || typeof eud.uid !== 'string' || !eud.uid) return;
        const uid = eud.uid;
        const previous = participantInfo.get(uid);
        const fix = eud.last_point;
        const valid = knownFix(fix);
        const stamp = positionStamp(fix?.timestamp);
        const incoming = stamp !== null && stamp <= Date.now() + 30000 ? stamp : null;
        const useFix = valid && acceptPosition(participantTimes.get(uid) ?? null, incoming);
        const data = {...previous, ...eud, last_point: useFix ? fix : previous?.last_point ?? null};
        participantInfo.set(uid, data);
        if (!data.last_point) return; // No synthetic coordinates for an identity without a fix.
        const className = data.last_status === 'Connected' ? classes.connected : classes.disconnected;
        let icon = L.divIcon({
            html: renderToString(<Arrow fillColor={data.team_color} className={className} />),
            iconSize: [40, 40], iconAnchor: [12, 24], popupAnchor: [7, -20],
            tooltipAnchor: [-4, -20], className,
        });
        if (data.last_point.type === 'b-m-p-s-p-loc') {
            icon = L.divIcon({html: renderToString(<Video />), iconSize: [40, 40],
                iconAnchor: [12, 24], popupAnchor: [7, -20],
                tooltipAnchor: [-4, -20], className});
        }
        let marker = participantMarkers.get(uid);
        if (!marker) {
            marker = L.marker([data.last_point.latitude, data.last_point.longitude],
                {icon, rotationOrigin: 'center center'});
            marker.bindTooltip(document.createElement('span'), {
                opacity: 0.9, permanent: true, direction: 'bottom', offset: [12, 35],
            });
            marker.on('click', () => {
                const current = participantInfo.get(uid);
                if (!current) return;
                setDrawerTitle(current.callsign || uid);
                formatDrawer(current, null);
                open();
            });
            eudsLayer.addLayer(marker);
            participantMarkers.set(uid, marker);
        } else {
            marker.setIcon(icon);
        }
        if (useFix) {
            participantTimes.set(uid, incoming);
            marker.setLatLng([fix.latitude, fix.longitude]);
            if (Number.isFinite(fix.azimuth)) marker.setRotationAngle(fix.azimuth - 90);
            else if (Number.isFinite(fix.course)) marker.setRotationAngle(fix.course);
            if (data.last_status === 'Connected' && fix.fov != null
                && Number.isFinite(fix.azimuth) && Number.isFinite(fix.fov))
                handleFov({...fix, device_uid: uid});
        }
        renderParticipant(uid);
    }

`);
    section("            function onPointEvent(point: any) {", "            function onCaseEvac", `
            let disposed = false;
            let pending: AbortController | undefined;
            let serial = 0;
            const touched = new globalThis.Map<string, number>();
            const overlayTouched = new globalThis.Map<string, number>();
            const overlayKnown = new Set<string>([
                ...Object.keys(markers), ...Object.keys(circles), ...Object.keys(rbLines),
            ]);

            function removeOverlay(key: string) {
                if (Object.hasOwn(markers, key)) {
                    markersLayer.removeLayer(markers[key]);
                    markers[key].remove();
                    delete markers[key];
                }
                if (Object.hasOwn(circles, key)) {
                    markersLayer.removeLayer(circles[key]);
                    circles[key].remove();
                    delete circles[key];
                }
                if (Object.hasOwn(rbLines, key)) {
                    rbLinesLayer.removeLayer(rbLines[key]);
                    rbLines[key].remove();
                    delete rbLines[key];
                }
                overlayKnown.delete(key);
            }

            function overlayKey(kind: string, value: any): string | null {
                if (!value || typeof value.uid !== 'string' || !value.uid) return null;
                return kind + ':' + value.uid;
            }

            function validOverlay(value: any): boolean {
                const p = value?.point;
                return !!p && Number.isFinite(p.latitude) && Number.isFinite(p.longitude)
                    && Math.abs(p.latitude) <= 90 && Math.abs(p.longitude) <= 180;
            }
            let lastSnapshot: number | null = null;
            let denied = snapshotState.denied;
            let snapshotFailed = false;

            function status(value: string) {
                map.getContainer().dataset.ftxMapState = value;
                map.fire('ftxmapstate');
            }
            function ageAll() {
                participantMarkers.forEach((_marker, uid) => renderParticipant(uid));
                if (!socket.connected) status('Map: disconnected; last known only');
                else if (denied) status('Map: access denied');
                else if (pending) status('Map: refreshing snapshot');
                else if (snapshotFailed) status('Map: snapshot unavailable; last known only');
                else if (lastSnapshot === null) status('Map: awaiting snapshot');
                else if (Date.now() - lastSnapshot >= 60000) status('Map: snapshot stale');
            }

            function onPointEvent(point: any) {
                const uid = point?.device_uid;
                if (typeof uid !== 'string') return;
                const current = participantInfo.get(uid);
                if (!current) return; // Next bounded snapshot supplies the identity.
                touched.set(uid, ++serial);
                addEud({...current, last_point: point});
            }

`);
    section("            function onEud(value: any) {", "            socket.on('point', onPointEvent);", `
            function onEud(value: any) {
                if (!value || typeof value.uid !== 'string') return;
                touched.set(value.uid, ++serial);
                addEud(value);
            }

            async function refreshSnapshot() {
                if (disposed || pending || !socket.connected || denied) return;
                const request = new AbortController();
                pending = request;
                const started = serial;
                status('Map: refreshing snapshot');
                try {
                    const options = {signal: request.signal, timeout: 10000,
                        withCredentials: true};
                    // The server's snapshot leaves out where people are. Without
                    // this the map is empty until each phone reports again.
                    const [response, last] = await Promise.all([
                        axios.get(apiRoutes.mapState, options),
                        axios.get('/api/ftx/browser/last-positions', options)
                            .catch(() => null)
                    ]);
                    if (disposed || request.signal.aborted || !socket.connected) return;
                    const data = response.data;
                    if (response.status !== 200 || !Array.isArray(data?.euds)
                        || !Array.isArray(data.markers) || !Array.isArray(data.rb_lines)
                        || !Array.isArray(data.casevacs))
                        throw new Error('Invalid map snapshot');
                    const positions = new globalThis.Map<string, any>();
                    if (Array.isArray(last?.data?.positions))
                        for (const fix of last.data.positions) positions.set(fix?.device_uid, fix);
                    const present = new Set<string>();
                    for (const eud of data.euds) {
                        if (!eud || typeof eud.uid !== 'string') continue;
                        present.add(eud.uid);
                        if ((touched.get(eud.uid) ?? 0) <= started)
                            addEud({...eud, last_point: eud.last_point ?? positions.get(eud.uid) ?? null});
                    }
                    for (const uid of participantInfo.keys()) {
                        if (present.has(uid) || (touched.get(uid) ?? 0) > started) continue;
                        const marker = participantMarkers.get(uid);
                        if (marker) eudsLayer.removeLayer(marker);
                        participantMarkers.delete(uid);
                        participantInfo.delete(uid);
                        participantTimes.delete(uid);
                        touched.delete(uid);
                        if (Object.hasOwn(fovs, uid)) {
                            fovsLayer.removeLayer(fovs[uid]);
                            delete fovs[uid];
                        }
                    }
                    const incoming = new globalThis.Map<string, () => void>();
                    for (const [kind, rows, apply] of [
                        ['marker', data.markers, onMarker],
                        ['line', data.rb_lines, onRBLine],
                        ['casevac', data.casevacs, onCaseEvac],
                    ] as const) {
                        for (const value of rows) {
                            const key = overlayKey(kind, value);
                            if (key) incoming.set(key, () => apply(value, true));
                        }
                    }
                    const plan = overlayPlan(overlayKnown, overlayTouched, [...incoming.keys()], started);
                    for (const key of plan.remove) {
                        removeOverlay(key);
                        overlayTouched.delete(key);
                    }
                    for (const key of plan.update) incoming.get(key)?.();
                    lastSnapshot = Date.now();
                    snapshotFailed = false;
                    status('Map: snapshot current');
                    participantMarkers.forEach((_marker, uid) => renderParticipant(uid));
                } catch (error) {
                    if (disposed || request.signal.aborted) return;
                    if (axios.isAxiosError(error) && [401, 403].includes(error.response?.status ?? 0)) {
                        denied = true;
                        snapshotState.denied = true;
                        participantMarkers.clear();
                        participantInfo.clear();
                        participantTimes.clear();
                        touched.clear();
                        eudsLayer.clearLayers();
                        rbLinesLayer.clearLayers();
                        markersLayer.clearLayers();
                        fovsLayer.clearLayers();
                        for (const store of [markers, circles, rbLines, fovs]) {
                            for (const key of Object.keys(store)) {
                                store[key].remove();
                                delete store[key];
                            }
                        }
                        overlayKnown.clear();
                        overlayTouched.clear();
                        status('Map: access denied');
                        close();
                        setDetailRows([]);
                        setPositionRows([]);
                    } else {
                        snapshotFailed = true;
                        status('Map: snapshot unavailable; last known only');
                    }
                } finally {
                    if (pending === request) pending = undefined;
                }
            }

            function connected() {
                denied = false;
                snapshotState.denied = false;
                snapshotFailed = false;
                lastSnapshot = null;
                void refreshSnapshot();
                ageAll();
            }
            function disconnected() {
                pending?.abort();
                pending = undefined;
                lastSnapshot = null;
                ageAll();
            }
            function visible() {
                if (document.visibilityState === 'visible') {
                    ageAll();
                    void refreshSnapshot();
                }
            }
            socket.on('connect', connected);
            socket.on('disconnect', disconnected);
            document.addEventListener('visibilitychange', visible);
            const refreshTimer = window.setInterval(refreshSnapshot, 30000);
            const ageTimer = window.setInterval(ageAll, 5000);
            if (socket.connected) {
                void refreshSnapshot();
                ageAll();
            } else disconnected();

`);
    replace("                socket.off('point', onPointEvent);", `
                disposed = true;
                pending?.abort();
                window.clearInterval(refreshTimer);
                window.clearInterval(ageTimer);
                socket.off('connect', connected);
                socket.off('disconnect', disconnected);
                document.removeEventListener('visibilitychange', visible);
                for (const layer of [eudsLayer, rbLinesLayer, markersLayer, fovsLayer])
                    map.removeLayer(layer);
                socket.off('point', onPointEvent);
`);
    // Stop the live handlers after explicit authorization denial.
    for (const [name, arg] of [["onPointEvent", "point"], ["onEud", "value"]])
        replace("            function " + name + "(" + arg + ": any) {",
            "            function " + name + "(" + arg + ": any) {\n                if (denied) return;");
    for (const [name, kind] of [["onMarker", "marker"], ["onCaseEvac", "casevac"], ["onRBLine", "line"]]) {
        const anchor = "            function " + name + "(value: any) {\n                const { uid } = value;";
        replace(anchor, "            function " + name + "(value: any, snapshot = false) {\n"
            + "                if (denied) return;\n"
            + "                const uid = overlayKey('" + kind + "', value);\n"
            + "                if (!uid || !validOverlay(value)) return;\n"
            + (kind === "line" ? "                if (!Number.isFinite(value.end_latitude) || !Number.isFinite(value.end_longitude)"
                + " || Math.abs(value.end_latitude) > 90 || Math.abs(value.end_longitude) > 180) return;\n" : "")
            + "                if (!snapshot) overlayTouched.set(uid, ++serial);\n"
            + "                removeOverlay(uid);\n"
            + "                overlayKnown.add(uid);");
    }
    replace("circle.addTo(map);", "circle.addTo(markersLayer);");
    return source;
}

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
        .replace(entry, () => component + mapTools + liveVideo + "\n" + entry)
        .replace(last, '                    {!participantMode() && <FullscreenControl />}')
        .replace("import 'leaflet/dist/leaflet.css';",
            "import 'leaflet/dist/leaflet.css';\nimport './ftx-participant.css';")
        .replace('<Paper shadow="xl" radius="md" p="md" withBorder>',
            '<Paper className="ftx-map-paper" shadow="xl" radius="md" p="md" withBorder>');
    if (/tile\.openstreetmap\.org|mt[01]\.google\.com|maptiles\.arcgis\.com|server\.arcgisonline\.com|mesonet\.agron\.iastate\.edu|www\.google\.com\/maps\/vt/.test(patched)) {
        throw new Error("External basemap survived patch");
    }
    return patched;
}

// The upstream 370 px canvas was clipped at both 320 and 390 px.
// Cap it at the paper width and the tested short landscape height.
// Keep its square aspect, quiet zone and upstream connection payload.
export function patchItak(source) {
    const block = /<Paper p="md" shadow="xl" withBorder bg="white">(\s*)<QRCode size=\{350\} value=\{itakQrString\}/g;
    if ([...source.matchAll(block)].length !== 1)
        throw new Error("Unexpected upstream iTAK dialog");
    return source.replace(block, (match) => match
        .replace("<Paper ", '<Paper maw="100%" ')
        .replace("<QRCode ", '<QRCode style={{ display: "block", maxWidth: "min(100%, 60dvh)", height: "auto", marginInline: "auto" }} '));
}

// Participants never see OpenTAKServer's own pages (Program Owner, 2026-12-30). Only
// a browser that the setup page marked as the administrator's (ftxots,
// ftx_setup.OTS_MARK) is sent to OpenTAKServer's sign-in; any other goes to the
// join page, which says who this browser joined as and signs it in to the map.
// nginx-ots.conf does the same for an address typed or reloaded; these do it for
// the pages' own links. The mark chooses pages: OpenTAKServer still signs everyone in.
const administrator = `
function ftxAdministrator(): boolean {
    return document.cookie.split('; ').includes('ftxots=1');
}
`;
const toJoin = "if (!ftxAdministrator()) { window.location.replace('/join/'); return null; }";

function once(source, old, next, what) {
    if (source.split(old).length !== 2) throw new Error("Unexpected upstream " + what);
    return source.replace(old, () => next);
}

export function patchLayout(source) {
    const old = '        return <Navigate to="/login" />;';
    return once(source, old, "        " + toJoin + "\n" + old, "layout sign-in")
        + administrator;
}

export function patchPrivateRoute(source) {
    const old = '  return loggedIn ? <Outlet /> : <Navigate to="/login" />;';
    return once(source, old, "  if (!loggedIn) " + toJoin.replace("if (", "{ if (") + " }\n"
        + old, "private route") + administrator;
}

// A participant signed in here, as the administrator did for them, goes to the map.
export function patchLogin(source) {
    return once(source, "            navigate('/dashboard');",
        "            navigate(localStorage.getItem('administrator') === 'true'"
        + " ? '/dashboard' : '/map?participant=1');", "sign-in page");
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
    if (process.argv.length !== 3) throw new Error("usage: node patch-ots-map.mjs UPSTREAM_CHECKOUT");
    const navbar = resolve(process.argv[2], "src/components/Navbar/Navbar.tsx");
    writeFileSync(navbar, patchItak(readFileSync(navbar, "utf8")));
    for (const [name, patch] of [["src/DefaultLayout.tsx", patchLayout],
        ["src/PrivateRoute.tsx", patchPrivateRoute],
        ["src/pages/Login/Login.tsx", patchLogin]]) {
        const at = resolve(process.argv[2], name);
        writeFileSync(at, patch(readFileSync(at, "utf8")));
    }
    const file = resolve(process.argv[2], "src/pages/Map/Map.tsx");
    writeFileSync(file, patchRecovery(patchMap(readFileSync(file, "utf8"))));
    const css = new URL("./ftx-participant.css", import.meta.url);
    writeFileSync(resolve(process.argv[2], "src/pages/Map/ftx-participant.css"),
        readFileSync(css, "utf8"));
}
