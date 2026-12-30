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
        const control = new L.Control({position: 'bottomleft'});
        control.onAdd = () => wrapper;
        control.addTo(map);
        showUnread();
        show();
        return () => {
            document.removeEventListener('ftx-chat-offered', offered);
            controller.abort();
            control.remove();
        };
    }, [map]);
    return null;
}

