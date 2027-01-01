// Live video on the browser map (B-51). patch-ots-map.mjs puts this in Map.tsx, beside
// the other tools. ftx_video.py on the TAK host has the rules: one camera at a time,
// 15 minutes, no sound, and recorded only while the administrator has recordings on
// (ftx_recordings.py). This page only asks, sends and shows, and says before a person
// starts whether they will be recorded.
type LiveState = {
    on: boolean;
    slow: string;
    live: boolean;
    who: string;
    mine: boolean;
    left: number;
    watching: number;
    ended: string;
    // Mine: whether my turn is recorded now. Anyone else: whether one would be.
    recorded?: boolean;
    // Why recording stopped during my turn.
    unrecorded?: string;
};

const LIVE_ICE_MS = 3000;
// The sender is asked to go on in the last two minutes.
const LIVE_ASK_S = 120;

function liveStateValid(value: unknown): value is LiveState {
    if (!value || typeof value !== 'object') return false;
    const v = value as Record<string, unknown>;
    return ['on', 'live', 'mine'].every(k => typeof v[k] === 'boolean')
        && ['slow', 'who', 'ended'].every(k => typeof v[k] === 'string')
        && ['left', 'watching'].every(k => Number.isFinite(v[k]))
        && (v.recorded === undefined || typeof v.recorded === 'boolean')
        && (v.unrecorded === undefined || typeof v.unrecorded === 'string');
}

// What the person is told before they start, and while they share.
function liveRecordNote(recorded: boolean): string {
    return recorded
        ? 'This is recorded. The MULE keeps it 30 days as the exercise record. No sound is sent.'
        : 'No sound is sent, and the MULE records nothing. People who watch could record it.';
}

function liveWatching(count: number): string {
    return count === 0 ? 'Nobody is watching yet.'
        : count === 1 ? '1 person is watching.' : count + ' people are watching.';
}

// What the browser says when the camera does not open, as something to do.
function liveCameraProblem(name: string): string {
    if (name === 'NotAllowedError')
        return 'Your phone did not allow the camera. Reload this page, tap Share my camera, then Allow.';
    if (name === 'NotFoundError' || name === 'OverconstrainedError')
        return 'This device has no camera that this page can use.';
    if (name === 'NotReadableError')
        return 'Another app is using the camera. Close it, then try again.';
    return 'The camera did not open. Try again.';
}

async function liveAsk(path: string, body = '', signal?: AbortSignal): Promise<Response> {
    const reply = await fetch('/video/' + path, path === 'state'
        ? {cache: 'no-store', signal}
        : {method: 'POST', body, signal, headers: {'Content-Type': 'application/sdp'}});
    if (reply.ok) return reply;
    let why = '';
    try {
        const said = (await reply.json())?.why;
        if (typeof said === 'string') why = said;
    } catch {
        // nginx answers without a reason while the program starts.
    }
    throw new Error(why || (reply.status === 401 || reply.status === 403
        ? 'Sign in again to use live video.' : 'The MULE did not answer. Try again.'));
}

// Offer this connection to the MULE. Its answer comes with all its addresses, so
// ours are gathered first.
async function liveConnect(pc: RTCPeerConnection, path: string): Promise<void> {
    await pc.setLocalDescription(await pc.createOffer());
    await new Promise<void>(done => {
        if (pc.iceGatheringState === 'complete') return done();
        pc.addEventListener('icegatheringstatechange',
            () => pc.iceGatheringState === 'complete' && done());
        window.setTimeout(done, LIVE_ICE_MS);
    });
    const reply = await liveAsk(path, pc.localDescription?.sdp ?? '');
    await pc.setRemoteDescription({type: 'answer', sdp: await reply.text()});
}

function LiveVideo() {
    const map = useMap();
    useEffect(() => {
        if (!participantMode() || !window.RTCPeerConnection) return;
        const {wrapper, panel} = toolPanel('Live video', 'live');
        const say = document.createElement('p');
        say.setAttribute('role', 'status');
        const picture = document.createElement('video');
        picture.muted = true;
        picture.autoplay = true;
        picture.playsInline = true;
        const note = document.createElement('p');
        note.className = 'ftx-live-note';
        const make = (label: string, act: () => void, main = false) => {
            const button = document.createElement('button');
            button.type = 'button';
            button.textContent = label;
            button.onclick = act;
            if (main) button.className = 'ftx-main';
            return button;
        };
        const watch = make('Watch', () => void startWatching(), true);
        const share = make('Share my camera', () => void openCamera(), true);
        const start = make('Start', () => void startSharing(), true);
        const keep = make('Keep sharing', () => void post('keep'), true);
        const stop = make('Stop', () => void leave());
        const row = document.createElement('div');
        row.className = 'ftx-live-buttons';
        const full = make('Full screen', () => {
            // An iPhone has full screen for a video only.
            const video = picture as HTMLVideoElement & {webkitEnterFullscreen?: () => void};
            if (video.requestFullscreen) void video.requestFullscreen().catch(() => {});
            else video.webkitEnterFullscreen?.();
        });
        row.append(watch, start, keep, share, full, stop);
        panel.append(say, picture, note, row);

        let mode: 'idle' | 'preview' | 'sharing' | 'watching' = 'idle';
        let state: LiveState | undefined;
        let problem = '';
        let busy = '';
        let pc: RTCPeerConnection | undefined;
        let camera: MediaStream | undefined;
        let disposed = false;

        function show() {
            const on = Boolean(state?.on);
            document.body.classList.toggle('ftx-can-video', on);
            const other = Boolean(state?.live && !state.mine);
            const asking = mode === 'sharing' && Boolean(state?.mine) && state!.left < LIVE_ASK_S;
            say.textContent = busy || problem || (
                mode === 'sharing' ? (state?.mine && state.recorded ? 'You are live and recorded. '
                    : 'You are live. ') + liveWatching(state?.watching ?? 0)
                : mode === 'watching' ? (state?.who || 'Someone') + '\u2019s camera'
                : mode === 'preview' ? 'This is what others will see. Nothing is sent yet.'
                : state?.slow || state?.ended
                || (other ? state!.who + ' is sharing a camera.' : 'Nobody is sharing a camera now.'));
            note.textContent = mode === 'preview'
                ? liveRecordNote(Boolean(state?.recorded))
                : mode === 'sharing' && state?.unrecorded
                ? 'Recording stopped. ' + state.unrecorded + ' Live video goes on.'
                : asking ? 'Your turn ends in less than ' + Math.max(1, Math.ceil(state!.left / 60))
                    + ' min.'
                : mode === 'sharing' ? 'Keep this page open. Locking the phone or changing apps stops the picture.'
                : '';
            note.hidden = !note.textContent;
            picture.hidden = mode === 'idle';
            const free = mode === 'idle' && !busy && !state?.slow;
            watch.hidden = !(free && other);
            share.hidden = !(free && !other && Boolean(navigator.mediaDevices));
            start.hidden = mode !== 'preview' || Boolean(busy);
            keep.hidden = !asking;
            full.hidden = mode !== 'watching';
            stop.hidden = mode === 'idle';
            stop.textContent = mode === 'preview' ? 'Cancel' : mode === 'watching'
                ? 'Stop watching' : 'Stop';
            wrapper.dataset.live = String(Boolean(state?.live));
            wrapper.querySelector('summary')?.setAttribute('aria-label',
                state?.live ? 'Live video, a camera is live' : 'Live video');
        }

        function hangUp() {
            pc?.close();
            pc = undefined;
            camera?.getTracks().forEach(track => track.stop());
            camera = undefined;
            picture.srcObject = null;
            mode = 'idle';
        }

        async function refresh() {
            try {
                const value: unknown = await (await liveAsk('state')).json();
                if (disposed) return;
                if (!liveStateValid(value)) throw new Error('Unknown state');
                state = value;
                // The MULE ended it, or the other person stopped.
                if (mode === 'sharing' && !state.mine && !busy) hangUp();
                if (mode === 'watching' && (!state.live || state.slow)) hangUp();
            } catch {
                if (disposed) return;
                if (mode === 'idle' || mode === 'preview') state = undefined;
            }
            show();
        }

        async function post(path: string) {
            try {
                await liveAsk(path);
                problem = '';
            } catch (error) {
                problem = (error as Error).message;
            }
            await refresh();
        }

        async function openCamera() {
            problem = '';
            busy = 'Tap Allow if your phone asks for the camera.';
            show();
            try {
                const stream = await navigator.mediaDevices.getUserMedia({audio: false, video: {
                    facingMode: 'environment', width: {ideal: 640}, height: {ideal: 360},
                    frameRate: {ideal: 15, max: 15}}});
                if (disposed || !wrapper.open) {
                    stream.getTracks().forEach(track => track.stop());
                } else {
                    camera = stream;
                    picture.srcObject = stream;
                    mode = 'preview';
                }
            } catch (error) {
                problem = liveCameraProblem((error as Error).name);
            }
            busy = '';
            show();
        }

        // Tell the person when the link is lost, whichever way the video goes.
        function follow(link: RTCPeerConnection, lost: string) {
            link.addEventListener('connectionstatechange', () => {
                if (link !== pc || link.connectionState !== 'failed') return;
                hangUp();
                problem = lost;
                show();
            });
        }

        async function run(words: string, next: 'sharing' | 'watching', path: string,
            prepare: (link: RTCPeerConnection) => void) {
            problem = '';
            busy = words;
            show();
            const link = new RTCPeerConnection();
            pc = link;
            try {
                prepare(link);
                await liveConnect(link, path);
                if (link !== pc) return;
                mode = next;
            } catch (error) {
                if (link !== pc) return;
                hangUp();
                problem = (error as Error).message;
            } finally {
                if (link === pc || !pc) busy = '';
            }
            await refresh();
        }

        async function startSharing() {
            const track = camera?.getVideoTracks()[0];
            if (!track) return;
            // Hold the size: a browser starts small and grows, and a TAK app that
            // opened the small picture may not follow.
            track.contentHint = 'detail';
            // Says what the person was shown; the MULE refuses a turn that is recorded
            // when the page said it was not, and the page then shows the note.
            const told = state?.recorded ? 'share?recorded=1' : 'share';
            await run('Starting', 'sharing', told, link => {
                const sender = link.addTransceiver(track,
                    {direction: 'sendonly', sendEncodings: [{maxBitrate: 500000}]});
                // TAK apps play H.264. A browser may offer another format first.
                const h264 = (RTCRtpSender.getCapabilities('video')?.codecs ?? [])
                    .filter(codec => codec.mimeType === 'video/H264');
                if (!h264.length) throw new Error('This browser cannot send video to TAK apps. Try another phone.');
                sender.setCodecPreferences(h264);
                follow(link, 'Your link to the MULE was lost. Move closer, then share again.');
            });
        }

        async function startWatching() {
            await run('Opening the camera', 'watching', 'watch', link => {
                link.addTransceiver('video', {direction: 'recvonly'});
                link.addEventListener('track', event => {
                    picture.srcObject = event.streams[0] ?? new MediaStream([event.track]);
                    void picture.play().catch(() => {});
                });
                follow(link, 'The video was lost. Tap Watch to try again.');
            });
        }

        async function leave() {
            const sharing = mode === 'sharing';
            hangUp();
            problem = '';
            busy = '';
            if (sharing) await post('stop');
            show();
        }

        // Closing the panel leaves a camera that is live alone: the button says so.
        wrapper.addEventListener('toggle', () => {
            if (wrapper.open) void refresh();
            else if (mode === 'preview' || mode === 'watching') void leave();
        });
        const control = new L.Control({position: 'bottomleft'});
        control.onAdd = () => wrapper;
        control.addTo(map);
        show();
        void refresh();
        // Often while in use; seldom while it only decides whether to show the button.
        let ticks = 0;
        const timer = window.setInterval(() => {
            ticks += 1;
            if (document.hidden || (!wrapper.open && mode === 'idle' && ticks % 6)) return;
            void refresh();
        }, 5000);
        const back = () => { if (!document.hidden) void refresh(); };
        document.addEventListener('visibilitychange', back);
        return () => {
            disposed = true;
            window.clearInterval(timer);
            document.removeEventListener('visibilitychange', back);
            hangUp();
            control.remove();
            document.body.classList.remove('ftx-can-video');
        };
    }, [map]);
    return null;
}

// Push-to-talk voice (B-44). patch-ots-map.mjs puts this in Map.tsx too. ftx_voice.py
// on the TAK host has the rules: one channel, one person at a time, 30 seconds a
// turn, the talker's name shown, nothing recorded, and not joined to any radio
// (FML-ADR-067). This browser encodes its own microphone as Opus with WebCodecs and
// decodes what others say; the MULE only passes the packets on.
type VoiceState = {
    t: 'state';
    on: boolean;
    people: number;
    most: number;
    who: string;
    mine: boolean;
    left: number;
    ended: string;
    // Only before the panel connects (/voice/state).
    slow?: string;
    port?: number;
};

const VOICE_RATE = 48000;
// 20 ms, WebCodecs' own default for Opus (OpusEncoderConfig.frameDuration).
const VOICE_FRAME = 960;
// About 24 kbit/s for each listener (FINAL-SPRINT.md, part 5). ftx_voice.py cuts a
// talker who sends more.
const VOICE_BITRATE = 24000;
const VOICE_CONFIG: AudioEncoderConfig = {
    codec: 'opus', sampleRate: VOICE_RATE, numberOfChannels: 1, bitrate: VOICE_BITRATE};
// Speech starts this far behind, to ride over a packet that comes a little late,
// and starts again from here when it falls more than VOICE_LAG_S behind.
const VOICE_LEAD_S = 0.12;
const VOICE_LAG_S = 0.6;
const VOICE_OLD = 'Voice does not work in this browser. On an iPhone it needs iOS 26 or '
    + 'later. Use your voice radio, or update this browser.';
const VOICE_TRUST = 'Voice did not connect. If this browser warned about the MULE\u2019s '
    + 'certificate before, open the voice address, accept it the same way, then tap Listen.';
const VOICE_NOTE = 'Nothing is recorded, and this does not reach the handheld radios. '
    + 'On an iPhone, voice may stop when another app is in front or the phone is locked.';
// The microphone's sound, passed to this page 128 samples at a time. It sends
// silence on, so that the browser keeps running it.
const VOICE_TAP = `registerProcessor('ftx-tap', class extends AudioWorkletProcessor {
    process(inputs) { const c = inputs[0] && inputs[0][0]; if (c) this.port.postMessage(c.slice(0)); return true; }
});`;

function voiceStateValid(value: unknown): value is VoiceState {
    if (!value || typeof value !== 'object') return false;
    const v = value as Record<string, unknown>;
    return v.t === 'state' && ['on', 'mine'].every(k => typeof v[k] === 'boolean')
        && ['who', 'ended'].every(k => typeof v[k] === 'string')
        && ['people', 'most', 'left'].every(k => Number.isFinite(v[k]))
        && (v.slow === undefined || typeof v.slow === 'string')
        && (v.port === undefined || Number.isInteger(v.port));
}

// '' when this browser can talk and listen, or what to tell the person.
async function voiceSupported(): Promise<string> {
    if (!window.isSecureContext || typeof AudioEncoder === 'undefined'
        || typeof AudioDecoder === 'undefined' || typeof AudioWorkletNode === 'undefined'
        || !navigator.mediaDevices?.getUserMedia) return VOICE_OLD;
    try {
        const [talk, hear] = await Promise.all([
            AudioEncoder.isConfigSupported(VOICE_CONFIG),
            AudioDecoder.isConfigSupported(
                {codec: 'opus', sampleRate: VOICE_RATE, numberOfChannels: 1})]);
        return talk.supported && hear.supported ? '' : VOICE_OLD;
    } catch {
        return VOICE_OLD;
    }
}

// The one line that says who is talking.
function voiceLine(state: VoiceState | undefined, listening: boolean): string {
    if (!state) return 'The MULE did not answer. Try again.';
    if (state.mine) return 'You are talking. ' + state.left + ' s left.';
    if (state.who) return state.who + ' is talking.';
    if (state.ended) return state.ended;
    return listening ? 'Nobody is talking. Hold the button to talk.'
        : 'Tap Listen to hear the channel. One person talks at a time.';
}

// What the browser says when the microphone does not open, as something to do.
function voiceMicProblem(name: string): string {
    if (name === 'NotAllowedError')
        return 'Your phone did not allow the microphone. Reload this page, hold the button, then Allow.';
    if (name === 'NotFoundError') return 'This device has no microphone that this page can use.';
    if (name === 'NotReadableError') return 'Another app is using the microphone. Close it, then try again.';
    return 'The microphone did not open. Try again.';
}

// Speech from another rate to 48 kHz, by straight lines between samples: enough for
// a voice, and no worse than the handheld radios.
function voiceResample(input: Float32Array, rate: number): Float32Array {
    if (rate === VOICE_RATE) return input;
    const out = new Float32Array(Math.floor(input.length * VOICE_RATE / rate));
    for (let i = 0; i < out.length; i++) {
        const at = i * rate / VOICE_RATE, low = Math.floor(at);
        const high = Math.min(low + 1, input.length - 1);
        out[i] = input[low] + (input[high] - input[low]) * (at - low);
    }
    return out;
}

function PushToTalk() {
    const map = useMap();
    useEffect(() => {
        if (!participantMode()) return;
        const {wrapper, panel} = toolPanel('Voice', 'voice');
        const say = document.createElement('p');
        say.setAttribute('role', 'status');
        const note = document.createElement('p');
        note.className = 'ftx-live-note';
        note.textContent = VOICE_NOTE;
        const make = (label: string, main = false) => {
            const button = document.createElement('button');
            button.type = 'button';
            button.textContent = label;
            if (main) button.className = 'ftx-main';
            return button;
        };
        const listen = make('Listen', true);
        const hold = make('Hold to talk', true);
        hold.className = 'ftx-main ftx-hold';
        const leave = make('Leave voice');
        // Where to accept the MULE's certificate for voice's own port.
        const trust = document.createElement('a');
        trust.textContent = 'Open the voice address';
        trust.target = '_blank';
        trust.rel = 'noopener';
        trust.hidden = true;
        const row = document.createElement('div');
        row.className = 'ftx-live-buttons';
        row.append(listen, hold, leave);
        panel.append(say, trust, row, note);

        let state: VoiceState | undefined;
        let problem = '';
        let old = '';
        let ws: WebSocket | undefined;
        let ctx: AudioContext | undefined;
        let decoder: AudioDecoder | undefined;
        let next = 0;
        let heard = 0;
        let holding = false;
        let talk: {mic: MediaStream; encoder: AudioEncoder; tap: AudioWorkletNode;
            source: MediaStreamAudioSourceNode} | undefined;
        let disposed = false;
        let tapReady: Promise<void> | undefined;

        function show() {
            const on = Boolean(state?.on);
            document.body.classList.toggle('ftx-can-voice', on);
            const listening = ws?.readyState === WebSocket.OPEN;
            say.textContent = old || problem || state?.slow || voiceLine(state, listening);
            listen.hidden = Boolean(old) || listening || !on || Boolean(state?.slow);
            hold.hidden = !listening || Boolean(old);
            hold.disabled = Boolean(state?.who && !state.mine);
            hold.setAttribute('aria-pressed', String(holding));
            hold.textContent = state?.mine ? 'Talking, let go to stop' : 'Hold to talk';
            leave.hidden = !listening;
            wrapper.dataset.live = String(listening);
            wrapper.querySelector('summary')?.setAttribute('aria-label',
                !listening ? 'Voice' : state?.who ? 'Voice, ' + state.who + ' is talking'
                    : 'Voice, listening');
        }

        async function refresh() {
            if (ws) return;
            try {
                const reply = await fetch('/voice/state', {cache: 'no-store'});
                if (!reply.ok) throw new Error(reply.status === 401 || reply.status === 403
                    ? 'Sign in again to use voice.' : 'The MULE did not answer. Try again.');
                const value: unknown = await reply.json();
                if (!voiceStateValid(value)) throw new Error('The MULE did not answer. Try again.');
                if (disposed || ws) return;
                state = value;
            } catch (error) {
                if (disposed || ws) return;
                state = undefined;
                problem = (error as Error).message;
            }
            show();
        }

        function play(data: AudioData) {
            if (!ctx) return data.close();
            const buffer = ctx.createBuffer(1, data.numberOfFrames, data.sampleRate);
            data.copyTo(buffer.getChannelData(0), {planeIndex: 0, format: 'f32-planar'});
            data.close();
            const now = ctx.currentTime;
            if (next < now || next > now + VOICE_LAG_S) next = now + VOICE_LEAD_S;
            const source = ctx.createBufferSource();
            source.buffer = buffer;
            source.connect(ctx.destination);
            source.start(next);
            next += buffer.duration;
        }

        function hear(packet: ArrayBuffer) {
            if (!decoder || decoder.state !== 'configured') return;
            decoder.decode(new EncodedAudioChunk({type: 'key', timestamp: heard, data: packet}));
            heard += 20000;
        }

        async function join() {
            problem = '';
            // An iPhone plays sound only from a context started by a tap.
            ctx = ctx ?? new AudioContext();
            void ctx.resume();
            decoder = new AudioDecoder({output: play, error: () => {
                problem = 'This browser stopped playing voice. Leave voice, then Listen again.';
                show();
            }});
            decoder.configure({codec: 'opus', sampleRate: VOICE_RATE, numberOfChannels: 1});
            const origin = 'https://' + location.hostname + ':' + (state?.port ?? 8447);
            trust.href = origin + '/';
            const link = new WebSocket(origin.replace('https:', 'wss:') + '/voice/talk');
            link.binaryType = 'arraybuffer';
            ws = link;
            link.onmessage = event => {
                if (link !== ws) return;
                if (event.data instanceof ArrayBuffer) return hear(event.data);
                let said: unknown;
                try {
                    said = JSON.parse(String(event.data));
                } catch {
                    return;
                }
                if (voiceStateValid(said)) {
                    const lost = Boolean(state?.mine) && !said.mine;
                    state = {...said, port: state?.port};
                    problem = '';
                    if (lost) void stopTalking(false);
                } else if (typeof (said as {why?: unknown})?.why === 'string')
                    problem = (said as {why: string}).why;
                show();
            };
            link.onopen = () => show();
            let opened = false;
            link.addEventListener('open', () => { opened = true; });
            link.onclose = () => {
                if (link !== ws) return;
                void stopTalking(false);
                ws = undefined;
                // Never opened: most often a certificate this port has not been
                // allowed yet, which a WebSocket cannot ask about.
                trust.hidden = opened || Boolean(problem);
                if (!problem) problem = opened ? 'Voice was cut off. Tap Listen to join again.'
                    : VOICE_TRUST;
                show();
                void refresh();
            };
            show();
        }

        function send(words: object) {
            if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(words));
        }

        async function startTalking() {
            if (!ctx || holding) return;
            holding = true;
            problem = '';
            show();
            let mic: MediaStream;
            try {
                mic = await navigator.mediaDevices.getUserMedia({audio: {
                    echoCancellation: true, noiseSuppression: true, autoGainControl: true,
                    channelCount: 1}});
            } catch (error) {
                holding = false;
                problem = voiceMicProblem((error as Error).name);
                return show();
            }
            // Let go while the phone asked for the microphone.
            if (!holding || disposed) return mic.getTracks().forEach(track => track.stop());
            const rate = ctx.sampleRate;
            tapReady = tapReady ?? ctx.audioWorklet.addModule(URL.createObjectURL(
                new Blob([VOICE_TAP], {type: 'text/javascript'})));
            try {
                await tapReady;
            } catch {
                tapReady = undefined;
                holding = false;
                mic.getTracks().forEach(track => track.stop());
                problem = VOICE_OLD;
                return show();
            }
            if (!holding || disposed) return mic.getTracks().forEach(track => track.stop());
            const encoder = new AudioEncoder({
                output: chunk => {
                    const packet = new Uint8Array(chunk.byteLength);
                    chunk.copyTo(packet);
                    if (ws?.readyState === WebSocket.OPEN) ws.send(packet);
                },
                error: () => { problem = 'This browser stopped sending voice. Try again.'; show(); }});
            encoder.configure(VOICE_CONFIG);
            const source = ctx.createMediaStreamSource(mic);
            const tap = new AudioWorkletNode(ctx, 'ftx-tap');
            let waiting = new Float32Array(0);
            let sent = 0;
            tap.port.onmessage = event => {
                const more = voiceResample(event.data as Float32Array, rate);
                const all = new Float32Array(waiting.length + more.length);
                all.set(waiting);
                all.set(more, waiting.length);
                let at = 0;
                for (; all.length - at >= VOICE_FRAME; at += VOICE_FRAME) {
                    const data = new AudioData({format: 'f32-planar', sampleRate: VOICE_RATE,
                        numberOfChannels: 1, numberOfFrames: VOICE_FRAME, timestamp: sent,
                        data: all.slice(at, at + VOICE_FRAME)});
                    encoder.encode(data);
                    data.close();
                    sent += 20000;
                }
                waiting = all.slice(at);
            };
            source.connect(tap);
            tap.connect(ctx.destination);
            talk = {mic, encoder, tap, source};
            send({do: 'talk'});
        }

        // Stop sending; say so to the MULE unless it ended the turn itself.
        async function stopTalking(tell = true) {
            holding = false;
            const was = talk;
            talk = undefined;
            if (was) {
                was.source.disconnect();
                was.tap.disconnect();
                was.tap.port.onmessage = null;
                was.mic.getTracks().forEach(track => track.stop());
                // The last words go before the stop.
                await was.encoder.flush().catch(() => {});
                was.encoder.close();
            }
            if (tell && was) send({do: 'stop'});
            show();
        }

        function hangUp() {
            void stopTalking();
            const link = ws;
            ws = undefined;
            link?.close();
            if (decoder && decoder.state !== 'closed') decoder.close();
            decoder = undefined;
            problem = '';
        }

        listen.onclick = () => { trust.hidden = true; void join(); };
        leave.onclick = () => { hangUp(); show(); void refresh(); };
        // Hold by touch, mouse or pen: the button keeps the pointer until it is let go.
        hold.addEventListener('pointerdown', event => {
            hold.setPointerCapture(event.pointerId);
            void startTalking();
        });
        for (const end of ['pointerup', 'pointercancel', 'lostpointercapture'])
            hold.addEventListener(end, () => void stopTalking());
        hold.addEventListener('contextmenu', event => event.preventDefault());
        // Or by the keyboard: Space or Enter held down.
        hold.addEventListener('keydown', event => {
            if ((event.key === ' ' || event.key === 'Enter') && !event.repeat) {
                event.preventDefault();
                void startTalking();
            }
        });
        hold.addEventListener('keyup', event => {
            if (event.key === ' ' || event.key === 'Enter') void stopTalking();
        });

        wrapper.addEventListener('toggle', () => void refresh());
        void voiceSupported().then(said => { old = said; show(); });
        const control = new L.Control({position: 'bottomleft'});
        control.onAdd = () => wrapper;
        control.addTo(map);
        show();
        void refresh();
        // Whether to show the button at all, seldom; the WebSocket says the rest.
        const timer = window.setInterval(() => {
            if (!document.hidden && (wrapper.open || !ws)) void refresh();
        }, 30000);
        return () => {
            disposed = true;
            window.clearInterval(timer);
            hangUp();
            void ctx?.close();
            control.remove();
            document.body.classList.remove('ftx-can-voice');
        };
    }, [map]);
    return null;
}
