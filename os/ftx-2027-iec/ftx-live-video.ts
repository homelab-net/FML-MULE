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
