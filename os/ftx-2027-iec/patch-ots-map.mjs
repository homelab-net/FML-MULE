// Apply the FTX map-only overlay to the pinned upstream OTS UI source.
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

export const upstreamCommit = "e2a9976b0494acadc777a2f94923c84348ff48a1";

const localLayers = `                    <LocalBasemaps />\n                    <BrowserCheckIn />
                    <BrowserGroupChat />
                    <ParticipantTools />`;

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

function escapeAttribution(value: string): string {
    return value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;').replaceAll("'", '&#39;');
}

function LocalBasemaps() {
    const map = useMap();
    const [maps, setMaps] = useState<LocalMap[]>([]);
    const [status, setStatus] = useState('Loading local maps');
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
                setStatus(entries.length ? '' : 'No local map sources available');
                const b = entries[0]?.pull?.bounds;
                if (!fitted && Array.isArray(b) && b.length === 4 && b.every(Number.isFinite)
                    && b[0] >= -180 && b[2] <= 180 && b[1] >= -85 && b[3] <= 85
                    && b[0] < b[2] && b[1] < b[3]) {
                    map.fitBounds([[b[1], b[0]], [b[3], b[2]]]);
                }
                if (entries.length) fitted = true;
            } catch {
                if (!controller.signal.aborted) setStatus('Local map service unavailable');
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
            el.textContent = status;
            return el;
        };
        control.addTo(map);
        return () => { control.remove(); };
    }, [map, status]);
    useEffect(() => {
        function changed(event: L.LayersControlEvent) {
            const source = maps.find(m => event.name === escapeAttribution(m.title + ' (' + m.id + ')'));
            if (source) setSelected(source.id);
        }
        map.on('baselayerchange', changed);
        return () => { map.off('baselayerchange', changed); };
    }, [map, maps]);
    return (
        <LayersControl>
            {maps.map(m => {
                const [minZoom, maxZoom] = requestZooms(m);
                return (
                    <LayersControl.BaseLayer key={m.id}
                        name={escapeAttribution(m.title + ' (' + m.id + ')')}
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

function toolPanel(label: string, name: string) {
    const wrapper = L.DomUtil.create('details', 'leaflet-bar ftx-tool ftx-' + name) as HTMLDetailsElement;
    const summary = document.createElement('summary');
    summary.textContent = label;
    const panel = L.DomUtil.create('div', 'ftx-tool-panel', wrapper);
    wrapper.prepend(summary);
    wrapper.open = !participantMode();
    wrapper.addEventListener('toggle', () => {
        if (!participantMode() || !wrapper.open) return;
        document.querySelectorAll<HTMLDetailsElement>('.ftx-tool[open]').forEach(other => {
            if (other !== wrapper) other.open = false;
        });
    });
    L.DomEvent.disableClickPropagation(wrapper);
    L.DomEvent.disableScrollPropagation(wrapper);
    return {wrapper, panel};
}

function ParticipantTools() {
    const map = useMap();
    useEffect(() => {
        if (!participantMode()) return;
        document.body.classList.add('ftx-participant-map');
        const statusControl = new L.Control({position: 'topleft'});
        let status: HTMLDivElement;
        const update = () => {
            status.textContent = socket.connected ? 'TAK socket connected' : 'TAK socket disconnected';
            status.dataset.connected = String(socket.connected);
        };
        statusControl.onAdd = () => {
            status = L.DomUtil.create('div', 'leaflet-bar ftx-connection') as HTMLDivElement;
            status.setAttribute('role', 'status');
            update();
            return status;
        };
        statusControl.addTo(map);
        socket.on('connect', update);
        socket.on('disconnect', update);
        const tools = new L.Control({position: 'topright'});
        let disposed = false;
        let localFix: L.Circle | undefined;
        let removeFullscreenListener = () => {};
        let ownsFullscreen = false;
        tools.onAdd = () => {
            const panel = L.DomUtil.create('div', 'leaflet-bar ftx-map-tools');
            L.DomEvent.disableClickPropagation(panel);
            const center = document.createElement('button');
            center.type = 'button';
            center.textContent = 'My location';
            center.disabled = !window.isSecureContext || !navigator.geolocation;
            const note = document.createElement('div');
            note.setAttribute('role', 'status');
            note.textContent = 'No TAK publication; map tiles may be requested.';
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
                    note.textContent = 'Fix not published to TAK';
                    center.disabled = false;
                }, () => {
                    if (disposed) return;
                    note.textContent = 'Location unavailable';
                    center.disabled = false;
                }, {maximumAge: 0, timeout: 30000});
            };
            const exit = document.createElement('a');
            exit.href = '/map';
            exit.textContent = 'Standard view';
            const fullscreen = document.createElement('button');
            fullscreen.type = 'button';
            fullscreen.className = 'ftx-kiosk-toggle';
            const fullscreenStatus = document.createElement('div');
            fullscreenStatus.setAttribute('role', 'status');
            const canFullscreen = document.fullscreenEnabled
                && typeof document.documentElement.requestFullscreen === 'function';
            const updateFullscreen = () => {
                const active = Boolean(document.fullscreenElement);
                fullscreen.textContent = active ? 'Exit fullscreen' : 'Fullscreen';
                fullscreen.setAttribute('aria-pressed', String(active));
                fullscreen.disabled = !canFullscreen && !active;
                if (!active) ownsFullscreen = false;
                map.invalidateSize();
            };
            updateFullscreen();
            if (!canFullscreen) {
                fullscreenStatus.textContent = 'Browser fullscreen unavailable. Map still fills the viewport.';
            }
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
                    if (!disposed) fullscreenStatus.textContent = 'Fullscreen unavailable or declined.';
                } finally {
                    if (!disposed) updateFullscreen();
                }
            };
            panel.append(fullscreen, fullscreenStatus, center, note, exit);
            return panel;
        };
        tools.addTo(map);
        const frame = window.requestAnimationFrame(() => map.invalidateSize());
        return () => {
            disposed = true;
            window.cancelAnimationFrame(frame);
            socket.off('connect', update);
            socket.off('disconnect', update);
            removeFullscreenListener();
            if (ownsFullscreen && document.fullscreenElement)
                void document.exitFullscreen().catch(() => {});
            statusControl.remove();
            tools.remove();
            localFix?.remove();
            document.body.classList.remove('ftx-participant-map');
        };
    }, [map]);
    return null;
}

function BrowserCheckIn() {
    const map = useMap();
    useEffect(() => {
        const controller = new AbortController();
        let disposed = false;
        const control = new L.Control({position: 'bottomleft'});
        control.onAdd = () => {
            const {wrapper, panel} = toolPanel('Location', 'location');
            const button = document.createElement('button');
            button.type = 'button';
            button.textContent = 'Share one location';
            const status = document.createElement('div');
            status.setAttribute('role', 'status');
            status.textContent = 'Lab feature, disabled by default. Shares one fix if enabled.';
            panel.append(button, status);
            button.disabled = !window.isSecureContext || !navigator.geolocation;
            if (button.disabled) status.textContent = 'Verified HTTPS and location required.';
            button.onclick = () => {
                if (disposed || button.disabled) return;
                if (!window.confirm('Share your current location once with the exercise network?')) return;
                button.disabled = true;
                status.textContent = 'Requesting location';
                navigator.geolocation.getCurrentPosition(async position => {
                    if (disposed) return;
                    try {
                        const {latitude, longitude, accuracy} = position.coords;
                        const response = await axios.post('/api/ftx/browser/position',
                            {latitude, longitude, accuracy}, {
                                withCredentials: true, withXSRFToken: true,
                                signal: controller.signal, timeout: 10000
                            });
                        if (!disposed) status.textContent = response.status === 202
                            ? 'Check-in accepted by server; delivery not confirmed.'
                            : 'Check-in not confirmed.';
                    } catch {
                        if (!disposed) status.textContent = 'Check-in failed or not enabled.';
                    } finally {
                        if (!disposed) button.disabled = false;
                    }
                }, () => {
                    if (!disposed) {
                        status.textContent = 'Location unavailable or permission denied.';
                        button.disabled = false;
                    }
                }, {maximumAge: 0, timeout: 30000});
            };
            return wrapper;
        };
        control.addTo(map);
        return () => { disposed = true; controller.abort(); control.remove(); };
    }, [map]);
    return null;
}

// Live-only browser fallback. No browser-side chat persistence or history API.
function attachGroupReception(panel: HTMLElement, signal: AbortSignal, clearContacts: () => void) {
    const receive = document.createElement('button');
    receive.type = 'button';
    receive.textContent = 'Connect live chat';
    receive.disabled = !window.isSecureContext || !window.EventSource;
    const status = document.createElement('div');
    status.setAttribute('role', 'status');
    status.textContent = receive.disabled
        ? 'Live reception unavailable on this browser.'
        : 'Live messages only. Missed messages are not replayed.';
    const list = document.createElement('div');
    list.setAttribute('role', 'log');
    list.setAttribute('aria-label', 'Received chat messages');
    list.style.maxHeight = '180px';
    list.style.overflowY = 'auto';
    list.style.overflowWrap = 'anywhere';
    const seen = new Set<string>();
    let stream: EventSource | undefined;
    let ready = false;

    function disconnect(clear: boolean) {
        stream?.close();
        stream = undefined;
        ready = false;
        receive.textContent = 'Connect live chat';
        if (clear) {
            seen.clear();
            list.replaceChildren();
            clearContacts();
        }
    }

    receive.onclick = async () => {
        if (signal.aborted || receive.disabled) return;
        if (stream) {
            disconnect(true);
            status.textContent = 'Disconnected.';
            return;
        }
        status.textContent = 'Connecting to authorized chat…';
        receive.disabled = true;
        try {
            await axios.post('/api/ftx/browser/chat/connect', {}, {
                withCredentials: true, withXSRFToken: true, signal, timeout: 10000
            });
        } catch {
            if (!signal.aborted) status.textContent = 'Chat not enabled or not authorized.';
            return;
        } finally {
            if (!signal.aborted) receive.disabled = false;
        }
        if (signal.aborted) return;
        const source = new EventSource('/api/ftx/browser/group-chat/stream');
        stream = source;
        receive.textContent = 'Disconnect chat';
        source.addEventListener('ready', () => {
            if (signal.aborted || stream !== source) return;
            ready = true;
            status.textContent = 'Live group and direct reception connected; no replay.';
        });
        source.addEventListener('chat', event => {
            if (!ready || signal.aborted || stream !== source) return;
            try {
                const item = JSON.parse((event as MessageEvent).data);
                if (!item || typeof item.id !== 'string' || !item.id
                    || item.id.length > 255 || seen.has(item.id)
                    || typeof item.sender !== 'string' || item.sender.length > 255
                    || typeof item.text !== 'string' || item.text.length > 255
                    || (item.kind !== 'group' && item.kind !== 'direct'))
                    return;
                const row = document.createElement('p');
                row.dataset.messageId = item.id;
                row.textContent = (item.kind === 'direct' ? '[Direct] ' : '[Group] ')
                    + item.sender + ': ' + item.text;
                seen.add(item.id);
                list.append(row);
                while (list.childElementCount > 64) {
                    const oldest = list.firstElementChild as HTMLElement;
                    seen.delete(oldest.dataset.messageId || '');
                    oldest.remove();
                }
                list.scrollTop = list.scrollHeight;
            } catch {
                // Ignore malformed stream data, never interpret it as HTML.
            }
        });
        source.addEventListener('revoked', () => {
            if (stream !== source) return;
            disconnect(true);
            status.textContent = 'Group access changed; reception stopped.';
        });
        source.addEventListener('unavailable', () => {
            if (stream !== source) return;
            disconnect(true);
            status.textContent = 'Chat service unavailable. Reconnect manually.';
        });
        source.onerror = () => {
            if (stream !== source || signal.aborted) return;
            if (!ready || source.readyState === EventSource.CLOSED) {
                disconnect(true);
                status.textContent = 'Reception unavailable or not authorized.';
            } else {
                ready = false;
                status.textContent = 'Reconnecting; messages may be missed.';
            }
        };
    };
    signal.addEventListener('abort', () => disconnect(true), {once: true});
    panel.append(receive, status, list);
}

function BrowserGroupChat() {
    const map = useMap();
    useEffect(() => {
        const controller = new AbortController();
        const control = new L.Control({position: 'bottomleft'});
        control.onAdd = () => {
            const {wrapper, panel} = toolPanel('Chat (lab)', 'chat');
            const label = document.createElement('label');
            label.textContent = 'Exercise chat (lab)';
            const recipient = document.createElement('select');
            recipient.setAttribute('aria-label', 'Message recipient');
            const groupOption = () => new Option('All Chat Rooms (send groups)', '');
            const selectPrompt = () => {
                const option = new Option('Choose recipient', '__choose__');
                option.disabled = true;
                return option;
            };
            recipient.append(selectPrompt(), groupOption());
            recipient.value = '__choose__';
            const clearContacts = () => {
                recipient.replaceChildren(selectPrompt(), groupOption());
                recipient.value = '__choose__';
            };
            const refresh = document.createElement('button');
            refresh.type = 'button';
            refresh.textContent = 'Refresh contacts';
            const contactStatus = document.createElement('div');
            contactStatus.setAttribute('role', 'status');
            contactStatus.textContent = 'Select group chat or refresh direct contacts.';
            refresh.disabled = !window.isSecureContext;
            refresh.onclick = async () => {
                if (controller.signal.aborted || refresh.disabled) return;
                refresh.disabled = true;
                const previous = recipient.value;
                clearContacts();
                try {
                    const result = await axios.get('/api/ftx/browser/chat/contacts', {
                        withCredentials: true, signal: controller.signal, timeout: 10000
                    });
                    if (controller.signal.aborted) return;
                    const contacts = result.data?.contacts;
                    if (!Array.isArray(contacts)) throw new Error('Invalid directory');
                    for (const c of contacts.slice(0, 128)) {
                        if (typeof c.uid === 'string' && c.uid.length <= 128
                            && typeof c.callsign === 'string' && c.callsign.length <= 255)
                            recipient.append(new Option(c.callsign, c.uid));
                    }
                    if (Array.from(recipient.options).some(option => option.value === previous))
                        recipient.value = previous;
                    contactStatus.textContent = 'Eligible devices; presence not confirmed.';
                } catch {
                    if (!controller.signal.aborted)
                        contactStatus.textContent = 'Contacts unavailable or not authorized.';
                } finally {
                    if (!controller.signal.aborted) refresh.disabled = false;
                }
            };
            const input = document.createElement('textarea');
            input.rows = 2;
            input.maxLength = 255;
            input.style.width = '100%';
            label.append(input);
            const button = document.createElement('button');
            button.type = 'button';
            button.textContent = 'Send message';
            const status = document.createElement('div');
            status.setAttribute('role', 'status');
            status.textContent = 'Sending requires an enabled native send group.';
            attachGroupReception(panel, controller.signal, clearContacts);
            panel.append(recipient, refresh, contactStatus, label, button, status);
            button.disabled = !window.isSecureContext;
            button.onclick = async () => {
                if (button.disabled || controller.signal.aborted) return;
                if (refresh.disabled || recipient.value === '__choose__') {
                    status.textContent = 'Choose a recipient before sending.';
                    return;
                }
                const text = input.value.trim();
                if (!text || new TextEncoder().encode(text).length > 255) {
                    status.textContent = 'Enter 1–255 UTF-8 bytes.';
                    return;
                }
                button.disabled = true;
                recipient.disabled = true;
                refresh.disabled = true;
                input.disabled = true;
                try {
                    const uid = recipient.value;
                    const endpoint = uid ? '/api/ftx/browser/direct-chat'
                        : '/api/ftx/browser/group-chat';
                    const payload = uid ? {text, recipient_uid: uid} : {text};
                    const response = await axios.post(endpoint,
                        payload, {withCredentials: true, withXSRFToken: true,
                            signal: controller.signal, timeout: 10000});
                    if (controller.signal.aborted) return;
                    if (response.status === 202) {
                        input.value = '';
                        status.textContent = 'Accepted; delivery not confirmed.';
                    } else {
                        status.textContent = 'Delivery unknown.';
                    }
                } catch {
                    if (!controller.signal.aborted)
                        status.textContent = 'Not confirmed; check before resending.';
                } finally {
                    if (!controller.signal.aborted) {
                        button.disabled = false;
                        recipient.disabled = false;
                        refresh.disabled = false;
                        input.disabled = false;
                    }
                }
            };
            return wrapper;
        };
        control.addTo(map);
        return () => { controller.abort(); control.remove(); };
    }, [map]);
    return null;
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
        .replace(entry, component + entry)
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

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
    if (process.argv.length !== 3) throw new Error("usage: node patch-ots-map.mjs UPSTREAM_CHECKOUT");
    const file = resolve(process.argv[2], "src/pages/Map/Map.tsx");
    writeFileSync(file, patchMap(readFileSync(file, "utf8")));
    const css = new URL("./ftx-participant.css", import.meta.url);
    writeFileSync(resolve(process.argv[2], "src/pages/Map/ftx-participant.css"),
        readFileSync(css, "utf8"));
}
