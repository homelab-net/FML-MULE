// Chat and sharing a location on the browser map. patch-ots-map.mjs puts this in
// Map.tsx. The server (ftx_browser_position.py) decides who may do what, every time.
function BrowserCheckIn() {
    const map = useMap();
    useEffect(() => {
        if (!participantMode()) return;
        const controller = new AbortController();
        let disposed = false;
        const control = new L.Control({position: 'bottomleft'});
        control.onAdd = () => {
            const {wrapper, panel} = toolPanel('Share location', 'location');
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'ftx-main';
            button.textContent = 'Share where I am now';
            const status = document.createElement('p');
            status.setAttribute('role', 'status');
            status.textContent = 'Everyone will see where you are now. It is sent once, not followed.';
            panel.append(status, button);
            button.disabled = !window.isSecureContext || !navigator.geolocation;
            if (button.disabled) status.textContent = 'This browser cannot share a location. Use a TAK app.';
            // Pressing the button is the consent. Nothing asks the phone before it.
            button.onclick = async () => {
                if (disposed || button.disabled) return;
                button.disabled = true;
                status.textContent = 'Checking';
                let permitted = false;
                try {
                    permitted = (await browserActions(controller.signal)).includes('check-in');
                } catch {
                    if (disposed) return;
                    status.textContent = 'The MULE did not answer, so nothing was shared. Try again.';
                    button.disabled = false;
                    return;
                }
                if (disposed) return;
                if (!permitted || !wrapper.open || !socket.connected) {
                    status.textContent = 'Nothing was shared. Check that the map says Connected, then try again.';
                    button.disabled = false;
                    return;
                }
                status.textContent = 'Finding where you are';
                navigator.geolocation.getCurrentPosition(async position => {
                    if (disposed) return;
                    try {
                        const {latitude, longitude, accuracy} = position.coords;
                        await axios.post('/api/ftx/browser/position',
                            {latitude, longitude, accuracy}, {
                                withCredentials: true, withXSRFToken: true,
                                signal: controller.signal, timeout: 10000
                            });
                        if (!disposed) status.textContent = 'Shared at ' + chatTime(new Date().toISOString())
                            + '. Share again when you move.';
                    } catch (error) {
                        if (!disposed) status.textContent =
                            axios.isAxiosError(error) && error.response?.status === 429
                                ? 'You just shared. Wait half a minute, then share again.'
                                : 'Your location was not shared. Try again.';
                    } finally {
                        if (!disposed) button.disabled = false;
                    }
                }, () => {
                    if (disposed) return;
                    status.textContent = 'Your phone did not give its location. Allow location for this page, then try again.';
                    button.disabled = false;
                }, {maximumAge: 0, timeout: 30000});
            };
            return wrapper;
        };
        control.addTo(map);
        return () => { disposed = true; controller.abort(); control.remove(); };
    }, [map]);
    return null;
}

type ChatMessage = {
    id: string;
    sender: string;
    text: string;
    time: string;
    mine: boolean;
    kind: 'group' | 'direct';
};

const CHAT_KEEP = 64;
const CHAT_SILENT_MS = 15000;
const CHAT_RETRY_MS = 16000;

function chatTime(value: string): string {
    const at = new Date(value);
    return Number.isNaN(at.getTime()) ? ''
        : at.toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'});
}

function chatMessage(value: unknown): ChatMessage | null {
    if (!value || typeof value !== 'object') return null;
    const v = value as Record<string, unknown>;
    const short = (x: unknown): x is string => typeof x === 'string' && x.length <= 255;
    if (!short(v.id) || !v.id || !short(v.sender) || !short(v.text)
        || (v.kind !== 'group' && v.kind !== 'direct')) return null;
    return {id: v.id, sender: v.sender, text: v.text, kind: v.kind,
        time: short(v.time) ? v.time : '', mine: v.mine === true};
}

// The server's recent messages first, in its order, then what only this page has.
function chatMerge(recent: ChatMessage[], here: ChatMessage[]): ChatMessage[] {
    const known = new Set(recent.map(m => m.id));
    return [...recent, ...here.filter(m => !known.has(m.id))].slice(-CHAT_KEEP);
}

// Stay connected while the map is open: messages arrive by themselves, and what was
// missed is read again after each break.
function chatReception(signal: AbortSignal, heard: (list: ChatMessage[], recent: boolean) => void,
    say: (words: string) => void) {
    let stream: EventSource | undefined;
    let attempt = 0;
    let generation = 0;
    let retryTimer: number | undefined;
    let lastActivity = 0;
    let stopped = true;

    function close() {
        generation++;
        stream?.close();
        stream = undefined;
        if (retryTimer !== undefined) window.clearTimeout(retryTimer);
        retryTimer = undefined;
    }

    function stop(words: string) {
        close();
        stopped = true;
        say(words);
    }

    function retry(renew = false) {
        if (stopped || signal.aborted) return;
        close();
        if (!renew) say('Not connected. Trying again.');
        retryTimer = window.setTimeout(() => void connect(),
            renew ? 500 : chatRetryDelay(attempt++) ?? CHAT_RETRY_MS);
    }

    function refused(error: unknown): boolean {
        return axios.isAxiosError(error) && [401, 403, 409].includes(error.response?.status ?? 0);
    }

    async function loadRecent(current: number) {
        try {
            const response = await axios.get('/api/ftx/browser/chat/history', {
                withCredentials: true, signal, timeout: 10000
            });
            if (signal.aborted || current !== generation) return;
            if (!Array.isArray(response.data?.messages)) throw new Error('Invalid history');
            heard(response.data.messages.slice(-CHAT_KEEP).map(chatMessage)
                .filter((m: ChatMessage | null): m is ChatMessage => m !== null), true);
        } catch {
            // New messages still arrive. The next connection reads them again.
        }
    }

    async function connect() {
        if (stopped || signal.aborted) return;
        const current = ++generation;
        try {
            await axios.post('/api/ftx/browser/chat/connect', {}, {
                withCredentials: true, withXSRFToken: true, signal, timeout: 10000
            });
        } catch (error) {
            if (stopped || signal.aborted || current !== generation) return;
            if (refused(error)) stop('Chat is not open to this account. Sign in again, or ask the administrator.');
            else retry();
            return;
        }
        if (stopped || signal.aborted || current !== generation) return;
        const source = new EventSource('/api/ftx/browser/group-chat/stream');
        stream = source;
        lastActivity = performance.now();
        const on = (name: string, act: (event: Event) => void) =>
            source.addEventListener(name, event => {
                if (signal.aborted || stream !== source) return;
                lastActivity = performance.now();
                act(event);
            });
        on('ready', () => {
            attempt = 0;
            say('');
            void loadRecent(current);
        });
        on('heartbeat', () => {});
        on('renew', () => retry(true));
        on('unavailable', () => retry());
        on('revoked', () => stop('Your access to chat changed. Close chat and open it again.'));
        on('chat', event => {
            try {
                const message = chatMessage(JSON.parse((event as MessageEvent).data));
                if (message) heard([message], false);
            } catch {
                // Ignore malformed stream data, never interpret it as HTML.
            }
        });
        source.onerror = () => {
            if (stream === source && !signal.aborted) retry();
        };
    }

    // A phone that was locked hears nothing: notice when it is unlocked.
    const watchdog = () => {
        if (stream && performance.now() - lastActivity >= CHAT_SILENT_MS) retry();
    };
    const timer = window.setInterval(watchdog, 1000);
    document.addEventListener('visibilitychange', watchdog);
    signal.addEventListener('abort', () => {
        window.clearInterval(timer);
        document.removeEventListener('visibilitychange', watchdog);
        close();
    }, {once: true});
    return {start() {
        if (!stopped || signal.aborted || !window.isSecureContext || !window.EventSource) return;
        stopped = false;
        attempt = 0;
        say('Connecting');
        void connect();
    }};
}

function BrowserGroupChat() {
    const map = useMap();
    useEffect(() => {
        if (!participantMode()) return;
        const controller = new AbortController();
        const {signal} = controller;
        const {wrapper, panel} = toolPanel('Chat', 'chat');
        const summary = wrapper.querySelector('summary') as HTMLElement;
        const badge = document.createElement('span');
        badge.className = 'ftx-unread';
        badge.setAttribute('aria-hidden', 'true');
        summary.append(badge);
        const recipient = document.createElement('select');
        recipient.setAttribute('aria-label', 'Send to');
        const to = document.createElement('label');
        to.append('To ', recipient);
        const list = document.createElement('div');
        list.className = 'ftx-chat-list';
        list.setAttribute('role', 'log');
        list.setAttribute('aria-label', 'Messages');
        list.tabIndex = 0;
        const link = document.createElement('p');
        link.setAttribute('role', 'status');
        const input = document.createElement('textarea');
        input.rows = 2;
        input.maxLength = 255;
        input.placeholder = 'Message';
        input.setAttribute('aria-label', 'Message');
        const send = document.createElement('button');
        send.type = 'button';
        send.className = 'ftx-main';
        send.textContent = 'Send';
        const note = document.createElement('p');
        note.setAttribute('role', 'status');
        panel.append(to, list, link, input, send, note);

        let messages: ChatMessage[] = [];
        let unread = 0;
        let opened = false;

        function showUnread() {
            badge.textContent = unread > 9 ? '9+' : String(unread);
            badge.hidden = unread === 0;
            summary.setAttribute('aria-label', unread ? 'Chat, ' + unread + ' unread' : 'Chat');
        }

        function show() {
            const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
            list.replaceChildren(...messages.map(m => {
                const row = document.createElement('p');
                row.className = m.mine ? 'ftx-mine' : '';
                const who = document.createElement('b');
                who.textContent = m.mine ? 'You' : m.sender;
                const when = document.createElement('small');
                when.textContent = [m.kind === 'direct' ? 'private' : '', chatTime(m.time)]
                    .filter(Boolean).join(', ');
                const words = document.createElement('span');
                words.textContent = m.text;
                row.append(who, ' ', when, words);
                return row;
            }));
            if (!messages.length) {
                const empty = document.createElement('p');
                empty.className = 'ftx-empty';
                empty.textContent = 'No messages yet.';
                list.append(empty);
            }
            if (atEnd) list.scrollTop = list.scrollHeight;
        }

        function heard(news: ChatMessage[], recent: boolean) {
            const known = new Set(messages.map(m => m.id));
            const fresh = news.filter(m => !known.has(m.id) && !m.mine).length;
            messages = recent ? chatMerge(news, messages) : chatMerge(messages, news);
            // What was there before the page opened is not news.
            if (!wrapper.open && (!recent || opened)) unread += fresh;
            if (recent) opened = true;
            showUnread();
            show();
        }

        const everyone = () => new Option('Everyone', '');
        recipient.append(everyone());
        async function people() {
            const chosen = recipient.value;
            const name = recipient.selectedOptions[0]?.textContent ?? '';
            try {
                const result = await axios.get('/api/ftx/browser/chat/contacts', {
                    withCredentials: true, signal, timeout: 10000
                });
                if (signal.aborted || !Array.isArray(result.data?.contacts)) return;
                const options = [everyone()];
                for (const c of result.data.contacts.slice(0, 128))
                    if (typeof c?.uid === 'string' && c.uid && c.uid.length <= 128
                        && typeof c.callsign === 'string' && c.callsign.length <= 255)
                        options.push(new Option(c.callsign, c.uid));
                // A private message must never go to everyone because someone left.
                if (!options.some(option => option.value === chosen))
                    options.push(new Option(name, chosen));
                recipient.replaceChildren(...options);
                recipient.value = chosen;
            } catch {
                // Everyone, and whoever was listed before, can still be chosen.
            }
        }

        async function submit() {
            const text = input.value.trim();
            if (!text || send.disabled || signal.aborted) return;
            if (new TextEncoder().encode(text).length > 255) {
                note.textContent = 'That message is too long. Shorten it, then tap Send.';
                return;
            }
            const uid = recipient.value;
            send.disabled = true;
            note.textContent = 'Sending';
            try {
                const response = await axios.post(
                    uid ? '/api/ftx/browser/direct-chat' : '/api/ftx/browser/group-chat',
                    uid ? {text, recipient_uid: uid} : {text},
                    {withCredentials: true, withXSRFToken: true, signal, timeout: 10000});
                if (signal.aborted) return;
                input.value = '';
                note.textContent = '';
                list.scrollTop = list.scrollHeight;
                if (typeof response.data?.id === 'string')
                    heard([{id: response.data.id, sender: '', text, mine: true,
                        time: new Date().toISOString(), kind: uid ? 'direct' : 'group'}], false);
                list.scrollTop = list.scrollHeight;
            } catch (error) {
                if (signal.aborted) return;
                const status = axios.isAxiosError(error) ? error.response?.status : undefined;
                note.textContent = status === 429 ? 'Wait a moment, then tap Send again.'
                    : status === 403 && uid ? 'This person cannot get private messages now. Choose Everyone, or try later.'
                    : status === 401 || status === 403 ? 'Not sent. Sign in again to use chat.'
                    : status ? 'Not sent. Tap Send to try again.'
                    // The answer was lost, so it may have been sent.
                    : 'The MULE did not answer. If your message is not above, tap Send again.';
            } finally {
                if (!signal.aborted) send.disabled = false;
            }
        }
        send.onclick = () => void submit();
        input.addEventListener('keydown', event => {
            if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return;
            event.preventDefault();
            void submit();
        });

        const reception = chatReception(signal, heard, words => {
            link.textContent = words;
            link.hidden = !words;
        });
        wrapper.addEventListener('toggle', () => {
            if (!wrapper.open) return;
            unread = 0;
            showUnread();
            reception.start();
            void people();
            list.scrollTop = list.scrollHeight;
        });
        // Only accounts that may read chat are connected (ParticipantTools).
        const offered = () => reception.start();
        document.addEventListener('ftx-chat-offered', offered);
        // Chat on a person's card (the TAK-style map) opens chat with them chosen.
        const chatTo = (event: Event) => {
            const {uid, name} = (event as CustomEvent).detail ?? {};
            if (typeof uid !== 'string' || !uid || uid.length > 128
                || typeof name !== 'string' || name.length > 255) return;
            if (![...recipient.options].some(option => option.value === uid))
                recipient.append(new Option(name, uid));
            recipient.value = uid;
            wrapper.open = true;
            input.focus();
        };
        document.addEventListener('ftx-chat-to', chatTo);
        const control = new L.Control({position: 'bottomleft'});
        control.onAdd = () => wrapper;
        control.addTo(map);
        showUnread();
        show();
        return () => {
            document.removeEventListener('ftx-chat-offered', offered);
            document.removeEventListener('ftx-chat-to', chatTo);
            controller.abort();
            control.remove();
        };
    }, [map]);
    return null;
}


// The TAK-style map (B-111 to B-114), only while the administrator's switch on the
// setup page is on; the access answer carries it (takHeard). Only this browser's
// screen changes: nothing here sends anything, and ATAK, iTAK, WinTAK, TAK Aware and
// TAKX are untouched. The builders (takOwnBox, takCard, ...) are in patch-ots-map.mjs.
type TakPerson = {
    uid: string; callsign: string; team: string; role: string; colour: string;
    stamp: number | null; connected: boolean; marker: L.Marker;
};
type TakLayers = {people: L.Layer[]; points: L.Layer[]; lines: L.Layer[]};

const takMap = {
    on: false,
    callsign: '',
    people: new globalThis.Map<string, TakPerson>(),
    layers: undefined as TakLayers | undefined,
    // Set while the TAK-style parts are on the map (takBuild).
    open: (_uid: string): boolean => false,
    redraw: () => {},
};

// What the access answer says; the parts are built or taken down when it changes.
function takHeard(data: unknown) {
    const next = takAccess(data);
    if (next.on === takMap.on && next.callsign === takMap.callsign) return;
    takMap.on = next.on;
    takMap.callsign = next.callsign;
    document.body.classList.toggle('ftx-tak-map', next.on);
    document.dispatchEvent(new Event('ftx-tak-map'));
}

// Map.tsx tells these who is drawn, and who is gone.
function takSeen(uid: string, eud: any, stamp: number | null, connected: boolean, marker: L.Marker) {
    if (!takMap.on) return;
    takMap.people.set(uid, {
        uid, callsign: eud.callsign || uid,
        team: typeof eud.team === 'string' ? eud.team : '',
        role: typeof eud.team_role === 'string' ? eud.team_role : '',
        colour: takColour(eud.team, eud.team_color), stamp, connected, marker,
    });
    takMap.redraw();
}

function takForget(uid: string | null) {
    if (uid === null) takMap.people.clear();
    else takMap.people.delete(uid);
    takMap.redraw();
}

// A person's circle while the TAK-style map is on; otherwise Map.tsx's own arrow.
function takPersonIcon(eud: any, className: string): L.DivIcon | null {
    if (!takMap.on || eud?.last_point?.type === 'b-m-p-s-p-loc') return null;
    return L.divIcon({
        html: takIcon(takColour(eud.team, eud.team_color), takRole(eud.team_role)),
        // The label sits under the circle, as under the arrow.
        iconSize: [28, 28], iconAnchor: [14, 14], tooltipAnchor: [-12, -19],
        className: className + ' ftx-tak-person',
    });
}

function takBuild(map: L.Map): () => void {
    const parts: L.Control[] = [];
    const place = (position: L.ControlPosition, element: HTMLElement) => {
        const control = new L.Control({position});
        control.onAdd = () => element;
        control.addTo(map);
        parts.push(control);
    };
    // North is always up here: a badge, not a compass (no Track Up).
    const north = L.DomUtil.create('div', 'leaflet-bar ftx-north');
    north.setAttribute('role', 'img');
    north.setAttribute('aria-label', 'North is up');
    north.textContent = 'N';
    place('topleft', north);

    // Where the middle of the map is, in decimal degrees.
    const centre = L.DomUtil.create('div', 'leaflet-bar ftx-centre');
    const showCentre = () => {
        const at = map.getCenter();
        centre.textContent = 'Centre ' + takLatLon(at.lat, at.lng);
    };
    showCentre();
    map.on('move', showCentre);
    place('bottomleft', centre);

    // The own box, and the own place once Find me is pressed. Nothing is sent.
    const own = L.DomUtil.create('div', 'leaflet-bar ftx-own');
    own.setAttribute('role', 'group');
    own.setAttribute('aria-label', 'You');
    let fix: GeolocationCoordinates | undefined;
    let self: L.Marker | undefined;
    const showOwn = () => takOwnBox(own, takMap.callsign, socket.connected, fix);
    showOwn();
    const ownFix = (event: Event) => {
        const coords = (event as CustomEvent).detail as GeolocationCoordinates | undefined;
        if (!coords || !Number.isFinite(coords.latitude) || !Number.isFinite(coords.longitude)) return;
        fix = coords;
        const icon = L.divIcon({html: takSelfIcon(coords.heading), iconSize: [32, 32],
            iconAnchor: [16, 16], className: 'ftx-self'});
        self?.remove();
        self = L.marker([coords.latitude, coords.longitude], {icon, interactive: false,
            keyboard: false}).addTo(map);
        showOwn();
    };
    document.addEventListener('ftx-own-fix', ownFix);
    socket.on('connect', showOwn);
    socket.on('disconnect', showOwn);
    place('bottomleft', own);

    // The card for one person, and the list of everyone on the map.
    const card = L.DomUtil.create('div', 'leaflet-bar ftx-card');
    card.hidden = true;
    L.DomEvent.disableClickPropagation(card);
    L.DomEvent.disableScrollPropagation(card);
    let shown = '';
    const closeCard = () => {
        card.hidden = true;
        shown = '';
    };
    const showCard = (uid: string): boolean => {
        const person = takMap.people.get(uid);
        if (!person) return false;
        document.querySelectorAll<HTMLDetailsElement>('.ftx-tool[open]')
            .forEach(tool => { tool.open = false; });
        const canChat = document.body.classList.contains('ftx-can-chat');
        const {chat, centre: middle, close} = takCard(card, person, Date.now(), canChat);
        chat.onclick = () => {
            closeCard();
            document.dispatchEvent(new CustomEvent('ftx-chat-to',
                {detail: {uid: person.uid, name: person.callsign}}));
        };
        middle.onclick = () => {
            closeCard();
            map.setView(person.marker.getLatLng(), Math.max(map.getZoom(), 15));
        };
        close.onclick = closeCard;
        card.hidden = false;
        shown = uid;
        (canChat ? chat : middle).focus();
        return true;
    };
    card.addEventListener('keydown', event => {
        if (event.key === 'Escape') closeCard();
    });
    place('bottomleft', card);

    const {wrapper, panel} = toolPanel('People', 'people');
    const list = document.createElement('ul');
    list.className = 'ftx-people-list';
    list.setAttribute('aria-label', 'People on the map');
    panel.append(list);
    // Drawn again only when what it says changes, so a row is not replaced under a finger.
    let listed = '';
    const drawList = (again = true) => {
        const now = Date.now();
        const people = [...takMap.people.values()];
        const words = people.map(p => [p.uid, p.callsign, p.team, takAgo(p.stamp, now)].join('|'))
            .sort().join('\n');
        if (!again && words === listed) return;
        listed = words;
        const buttons = takPeople(list, people, now);
        for (const button of buttons) button.onclick = () => {
            const uid = button.dataset.uid ?? '';
            wrapper.open = false;
            showCard(uid);
        };
    };
    wrapper.addEventListener('toggle', () => {
        if (wrapper.open) {
            closeCard();
            drawList();
        }
    });
    place('bottomleft', wrapper);
    // A tool opened elsewhere closes the card (toggle does not bubble: capture it).
    const toolOpened = (event: Event) => {
        const tool = event.target as HTMLDetailsElement;
        if (tool.classList?.contains('ftx-tool') && tool.open) closeCard();
    };
    document.addEventListener('toggle', toolOpened, true);

    // At most one redraw a frame, however many people moved.
    let frame = 0;
    takMap.redraw = () => {
        if (frame) return;
        frame = window.requestAnimationFrame(() => {
            frame = 0;
            if (wrapper.open) drawList(false);
            // A card stays as it was opened, unless that person is gone.
            if (shown && !takMap.people.has(shown)) closeCard();
        });
    };
    takMap.open = showCard;

    // Switches for what the map draws, in the Layers menu with the base maps.
    const switches = document.createElement('fieldset');
    switches.className = 'ftx-switches';
    const inputs = takSwitches(switches, {});
    for (const key of ['people', 'points', 'lines'] as const) {
        const input = inputs[key] as HTMLInputElement;
        input.onchange = () => {
            for (const layer of takMap.layers?.[key] ?? [])
                if (input.checked) map.addLayer(layer);
                else map.removeLayer(layer);
        };
    }
    const menu = window.requestAnimationFrame(() => {
        document.querySelector('.leaflet-control-layers-list')?.append(switches);
    });
    return () => {
        window.cancelAnimationFrame(menu);
        window.cancelAnimationFrame(frame);
        frame = 0;
        map.off('move', showCentre);
        document.removeEventListener('ftx-own-fix', ownFix);
        document.removeEventListener('toggle', toolOpened, true);
        socket.off('connect', showOwn);
        socket.off('disconnect', showOwn);
        self?.remove();
        switches.remove();
        // Whatever was hidden shows again.
        for (const layer of Object.values(takMap.layers ?? {}).flat()) map.addLayer(layer);
        for (const part of parts) part.remove();
        takMap.open = () => false;
        takMap.redraw = () => {};
        takMap.people.clear();
    };
}

function TakMap() {
    const map = useMap();
    useEffect(() => {
        if (!participantMode()) return;
        let dispose: (() => void) | undefined;
        const apply = () => {
            dispose?.();
            dispose = takMap.on ? takBuild(map) : undefined;
        };
        apply();
        document.addEventListener('ftx-tak-map', apply);
        return () => {
            document.removeEventListener('ftx-tak-map', apply);
            dispose?.();
        };
    }, [map]);
    return null;
}
