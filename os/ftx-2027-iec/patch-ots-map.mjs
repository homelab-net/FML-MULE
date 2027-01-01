// Apply the FTX map and iTAK sizing overlay to the pinned upstream OTS UI source.
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

export const upstreamCommit = "e2a9976b0494acadc777a2f94923c84348ff48a1";

const localLayers = `                    <LocalBasemaps />\n                    <BrowserCheckIn />
                    <BrowserGroupChat />
                    <ParticipantTools />
                    <LiveVideo />
                    <PushToTalk />
                    <TakMap />`;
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
            : name === 'people'
            ? 'M12 12a4 4 0 1 0 0-8a4 4 0 1 0 0 8 M4 21a8 8 0 0 1 16 0'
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

// The caller's own permissions, and the whole answer (it carries the TAK-style map).
async function browserAccess(signal: AbortSignal): Promise<{actions: string[]; data: unknown}> {
    const {data} = await axios.get('/api/ftx/browser/access', {
        withCredentials: true, signal, timeout: 10000
    });
    if (!Array.isArray(data?.actions) ||
        !data.actions.every((key: unknown) => typeof key === 'string' && browserTasks.has(key)))
        throw new Error('Unknown actions');
    return {actions: data.actions, data};
}

async function browserActions(signal: AbortSignal): Promise<string[]> {
    return (await browserAccess(signal)).actions;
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
            let answer: unknown = null;
            try {
                ({actions, data: answer} = await browserAccess(asked.signal));
            } catch {
                // Unknown is treated as not allowed; asked again on reconnect.
            }
            if (asked.signal.aborted) return;
            // The TAK-style map stays as it was when the MULE did not answer.
            if (answer !== null) takHeard(answer);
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
                    // For the TAK-style map's own box and marker; nothing is sent.
                    document.dispatchEvent(new CustomEvent('ftx-own-fix', {detail: position.coords}));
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

// --- The TAK-style map (B-111 to B-114) ----------------------------------------
// Only while the setup page's "TAK-style map" switch is on, which the access answer
// carries (ftx_browser_position.access_reply). Only the browser map changes: ATAK,
// iTAK, WinTAK, TAK Aware and TAKX are untouched. Nothing here sends anything.

// The switch and this browser's own name, from /api/ftx/browser/access. Anything
// else is off.
export function takAccess(data) {
    const on = Boolean(data) && data.tak_map === true;
    const name = on && typeof data.callsign === "string" && data.callsign.length <= 255
        ? data.callsign : "";
    return {on, callsign: name};
}

// ATAK's role letters on a person's circle (ATAK 4.5 user manual, p. 8: "TL, HQ, S,
// +, FO, R, K9"). A team member, or a role the map does not know, has none.
export function takRole(role) {
    const letters = new globalThis.Map([["Team Lead", "TL"], ["HQ", "HQ"], ["Sniper", "S"],
        ["Medic", "+"], ["Forward Observer", "FO"], ["RTO", "R"], ["K9", "K9"]]);
    return typeof role === "string" ? letters.get(role) ?? "" : "";
}

// A team's colour by its name, as ATAK draws it. OpenTAKServer 1.8.4 gives White as
// #000000 (models/Team.py), which drew a white team black (BB-188).
export function takColour(team, given) {
    const colours = new globalThis.Map([["Cyan", "#00FFFF"], ["White", "#FFFFFF"],
        ["Yellow", "#FFFF00"], ["Orange", "#FFA500"], ["Magenta", "#FF00FF"], ["Red", "#FF0000"],
        ["Maroon", "#800000"], ["Purple", "#800080"], ["Dark Blue", "#00008B"],
        ["Blue", "#0000FF"], ["Teal", "#008080"], ["Green", "#00FF00"],
        ["Dark Green", "#228B22"], ["Brown", "#964B00"], ["Gray", "#808080"]]);
    const known = typeof team === "string" ? colours.get(team) : undefined;
    if (known) return known;
    return typeof given === "string" && /^#[0-9a-fA-F]{6}$/.test(given) ? given : "#9AA5A0";
}

// Black or white, whichever stands out more on a colour (WCAG 2.2 relative luminance).
export function takInk(colour) {
    const [r, g, b] = [1, 3, 5].map(at => {
        const v = parseInt(colour.slice(at, at + 2), 16) / 255;
        return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    });
    const light = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    return (light + 0.05) / 0.05 >= 1.05 / (light + 0.05) ? "#000000" : "#FFFFFF";
}

// A person as TAK draws one: a circle in the team colour, with the role letter.
export function takIcon(colour, letter) {
    const fill = /^#[0-9a-fA-F]{6}$/.test(colour) ? colour : "#9AA5A0";
    const text = /^(TL|HQ|S|\+|FO|R|K9)$/.test(letter) ? letter : "";
    const size = text.length > 1 ? 9 : 12;
    return '<svg viewBox="0 0 24 24" width="28" height="28" aria-hidden="true">'
        + '<circle cx="12" cy="12" r="10" fill="' + fill + '" stroke="#000000" stroke-width="1.5"/>'
        + (text ? '<text x="12" y="' + (12 + size * 0.36).toFixed(1) + '" text-anchor="middle" font-size="'
            + size + '" font-weight="700" font-family="system-ui, sans-serif" fill="'
            + takInk(fill) + '">' + text + "</text>" : "") + "</svg>";
}

// This browser's own place: a blue arrowhead with a white outline, as ATAK's self
// marker, turned to the heading when the phone gives one.
export function takSelfIcon(heading) {
    const turn = typeof heading === "number" && Number.isFinite(heading)
        ? ' transform="rotate(' + Math.round(heading) + ' 12 12)"' : "";
    return '<svg viewBox="0 0 24 24" width="32" height="32" aria-hidden="true"><path' + turn
        + ' d="M12 2 L20 21 L12 16.5 L4 21 Z" fill="#1677D2" stroke="#FFFFFF"'
        + ' stroke-width="2" stroke-linejoin="round"/></svg>';
}

// Decimal degrees, five places (about a metre). No MGRS in this version.
export function takLatLon(lat, lon) {
    return typeof lat === "number" && typeof lon === "number" && Number.isFinite(lat)
        && Number.isFinite(lon) ? lat.toFixed(5) + ", " + lon.toFixed(5) : "";
}

// How long ago a person was last heard, in words.
export function takAgo(stamp, now) {
    if (typeof stamp !== "number" || !Number.isFinite(stamp) || stamp > now + 30000)
        return "time unknown";
    const minutes = Math.max(0, Math.floor((now - stamp) / 60000));
    if (minutes < 1) return "just now";
    if (minutes < 60) return minutes + " min ago";
    const hours = Math.floor(minutes / 60);
    return hours < 48 ? hours + " h ago" : Math.floor(hours / 24) + " days ago";
}

// The own box: name, connection and, once the person pressed Find me, where this
// phone says it is. Only this screen shows it.
export function takOwnBox(box, callsign, connected, fix) {
    const top = document.createElement("p");
    const name = document.createElement("b");
    name.textContent = callsign || "You";
    const link = document.createElement("span");
    link.className = connected ? "ftx-on" : "ftx-off";
    link.textContent = connected ? "Connected" : "Not connected";
    top.append(name, " ", link);
    const lines = [top];
    const place = fix ? takLatLon(fix.latitude, fix.longitude) : "";
    const more = document.createElement("p");
    if (place) {
        const where = document.createElement("p");
        where.textContent = place;
        lines.push(where);
        const bits = [];
        if (typeof fix.accuracy === "number" && Number.isFinite(fix.accuracy))
            bits.push("\u00b1 " + Math.round(fix.accuracy) + " m");
        if (typeof fix.speed === "number" && Number.isFinite(fix.speed))
            bits.push(Math.round(fix.speed * 3.6) + " km/h");
        if (typeof fix.heading === "number" && Number.isFinite(fix.heading))
            bits.push("heading " + String(Math.round(fix.heading) % 360).padStart(3, "0") + "\u00b0");
        more.textContent = bits.join(", ");
    } else more.textContent = "Tap Find me to see where you are.";
    if (more.textContent) lines.push(more);
    box.replaceChildren(...lines);
}

// The short card for a person: name, team, when last heard, then Chat and Centre.
export function takCard(card, person, now, canChat) {
    const name = document.createElement("b");
    name.className = "ftx-card-name";
    name.textContent = person.callsign;
    const team = document.createElement("p");
    team.textContent = (person.team ? person.team + " team" : "No team")
        + (person.role ? ", " + person.role : "");
    const heard = document.createElement("p");
    heard.textContent = "Last heard " + takAgo(person.stamp, now)
        + (person.connected ? "" : ", not connected now");
    const chat = document.createElement("button");
    chat.type = "button";
    chat.className = "ftx-main";
    chat.textContent = "Chat";
    chat.hidden = !canChat;
    const centre = document.createElement("button");
    centre.type = "button";
    centre.className = canChat ? "" : "ftx-main";
    centre.textContent = "Centre";
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "Close";
    const buttons = document.createElement("div");
    buttons.className = "ftx-card-buttons";
    buttons.append(chat, centre, close);
    card.setAttribute("role", "dialog");
    card.setAttribute("aria-label", person.callsign);
    card.replaceChildren(name, team, heard, buttons);
    return {chat, centre, close};
}

// The people on the map, by name. A tap opens the person's card.
export function takPeople(list, people, now) {
    const sorted = [...people].sort((a, b) => a.callsign.localeCompare(b.callsign));
    const rows = sorted.map(person => {
        const row = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.uid = person.uid;
        const swatch = document.createElement("span");
        swatch.className = "ftx-swatch";
        swatch.style.background = person.colour;
        const name = document.createElement("b");
        name.textContent = person.callsign;
        const about = document.createElement("small");
        about.textContent = (person.team || "No team") + ", " + takAgo(person.stamp, now);
        button.append(swatch, name, about);
        row.append(button);
        return row;
    });
    if (!rows.length) {
        const empty = document.createElement("li");
        empty.className = "ftx-empty";
        empty.textContent = "Nobody is on the map yet.";
        rows.push(empty);
    }
    list.replaceChildren(...rows);
    return rows.map(row => row.querySelector("button")).filter(button => button !== null);
}

// Switches for what the map already draws: people (with their cameras' view),
// points and circles, and range and bearing lines. Only this screen changes.
export function takSwitches(box, shown) {
    const legend = document.createElement("legend");
    legend.textContent = "Show on the map";
    const inputs = Object.create(null);
    const rows = [["people", "People"], ["points", "Points and circles"], ["lines", "Lines"]]
        .map(([key, words]) => {
            const label = document.createElement("label");
            const input = document.createElement("input");
            input.type = "checkbox";
            input.checked = shown[key] !== false;
            input.dataset.layer = key;
            inputs[key] = input;
            label.append(input, " " + words);
            return label;
        });
    box.replaceChildren(legend, ...rows);
    return inputs;
}

// The TAK-style map's functions with the types Map.tsx is checked with (tsc --strict).
const takTyped = [
    [takAccess, "takAccess(data)", "takAccess(data: any): {on: boolean; callsign: string}"],
    [takRole, "takRole(role)", "takRole(role: unknown): string"],
    [takColour, "takColour(team, given)", "takColour(team: unknown, given: unknown): string"],
    [takInk, "takInk(colour)", "takInk(colour: string): string"],
    [takIcon, "takIcon(colour, letter)", "takIcon(colour: string, letter: string): string"],
    [takSelfIcon, "takSelfIcon(heading)", "takSelfIcon(heading: number | null): string"],
    [takLatLon, "takLatLon(lat, lon)", "takLatLon(lat: unknown, lon: unknown): string"],
    [takAgo, "takAgo(stamp, now)", "takAgo(stamp: number | null, now: number): string"],
    [takOwnBox, "takOwnBox(box, callsign, connected, fix)",
        "takOwnBox(box: HTMLElement, callsign: string, connected: boolean, fix: any): void"],
    [takCard, "takCard(card, person, now, canChat)",
        "takCard(card: HTMLElement, person: any, now: number, canChat: boolean)"],
    [takPeople, "takPeople(list, people, now)", "takPeople(list: HTMLElement, people: any[], now: number)"],
    [takSwitches, "takSwitches(box, shown)", "takSwitches(box: HTMLElement, shown: any)"],
];

// The same functions as plain JavaScript, for the page check (participant_layout.py).
export const takBrowserSource = takTyped.map(([f]) => f.toString()).join("\n");

function takHelpers() {
    return takTyped.map(([f, plain, typed]) => {
        const text = f.toString();
        if (!text.includes(plain)) throw new Error("TAK-style map helper changed: " + plain);
        return text.replace(plain, typed);
    }).join("\n");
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
        .replace("chatRetryDelay(attempt)", "chatRetryDelay(attempt: number): number | null")
        + "\n" + takHelpers();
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
        takSeen(uid, eud, participantTimes.get(uid) ?? null,
            socket.connected && eud.last_status !== 'Disconnected', marker);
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
        const circle = takPersonIcon(data, className);
        if (circle) icon = circle;
        let marker = participantMarkers.get(uid);
        if (!marker) {
            marker = L.marker([data.last_point.latitude, data.last_point.longitude],
                {icon, rotationOrigin: 'center center'});
            marker.bindTooltip(document.createElement('span'), {
                opacity: 0.9, permanent: true, direction: 'bottom', offset: [12, 35],
            });
            marker.on('click', () => {
                const current = participantInfo.get(uid);
                if (!current || takMap.open(uid)) return;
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
            if (circle) marker.setRotationAngle(0);
            else if (Number.isFinite(fix.azimuth)) marker.setRotationAngle(fix.azimuth - 90);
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
                        takForget(uid);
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
                        takForget(null);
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
            // The TAK-style map's switches and circles (B-113, B-114).
            takMap.layers = {people: [eudsLayer, fovsLayer], points: [markersLayer],
                lines: [rbLinesLayer]};
            const restyle = () => participantInfo.forEach(eud => addEud(eud));
            document.addEventListener('ftx-tak-map', restyle);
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
                document.removeEventListener('ftx-tak-map', restyle);
                takMap.layers = undefined;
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
