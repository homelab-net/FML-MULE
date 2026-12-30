"""One live camera at a time, from a person's browser to everyone's map (B-51).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). Off until the administrator
turns it on. A person signed in to the browser map shares their phone's camera; the
others watch it there, or as "Live camera" in ATAK, iTAK or WinTAK. First come, first
served (Program Owner, 2026-12-29). No sound is sent and nothing is recorded.

MediaMTX carries the video and runs only on the TAK host, only while video is on. It
listens on this node alone, except for the UDP port a browser sends its video to.
This program stands before it: it knows who asks (nginx asks OpenTAKServer), keeps
the one place, counts who watches, and refuses anyone whose path here is a slow radio.
Positions, chat and emergencies share that radio, and 20 people already fill it.

Usage:
  ftx_video.py serve
"""

from __future__ import annotations

import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ftx_durable import publish_record

CONF = Path("/etc/fml-ftx")
#: Whether video is on, in CONF. A replacement host gets it (ftx_replica.py).
FILE = "video.json"
#: Written by ftx_where.py on the host: who reaches it over which radio.
LINKS = Path("/run/fml-ftx/links.json")
#: Older than this, the list says nothing. ftx_where.py writes it every 30 s.
LINKS_AGE_S = 100
MEDIAMTX = "/opt/fml-ftx/bin/mediamtx"
RUN = Path("/run/ftx-video")
#: The one stream's name in MediaMTX, and its address on the portal.
STREAM = "live"
#: What TAK apps show in their video list.
TITLE = "Live camera"
PORT, API, WHIP, HLS = 8094, 9997, 8889, 8888
#: The only port open to phones: where a browser sends or gets its video.
MEDIA_UDP = 8189
#: A person's turn, unless they tap Keep sharing.
TURN_S = 15 * 60
#: Without new video for this long, the place is free again.
SILENT_S = 30
#: People watching at once. Each one costs the air as much as the sender does.
WATCH_MAX = 8
#: A TAK app asks for a new piece about every 2 s. One that stopped is gone.
GONE_S = 10
TICK_S = 2
UPSTREAM_S = 8
OFFER_LIMIT = 64 * 1024
WHO = re.compile(r"[A-Za-z0-9_]{1,64}")
PIECE = re.compile(r"[A-Za-z0-9_-]{1,80}\.(?:m3u8|ts)")
ADMIN = "/admin/"

#: Why a person's turn ended, in words for that person.
ENDED = {
    "silent": "Your video stopped arriving. Move closer to the MULE, then share again.",
    "time": "Your 15 minutes are over. You can share again.",
    "slow": "The link between the MULEs is too slow for video now.",
    "admin": "The administrator stopped your camera.",
    "off": "The administrator turned live video off.",
    "restart": "Live video restarted. Tap Share my camera again.",
}
SLOW = "The link between the MULEs is too slow for video now. Everything else works."
FULL = f"{WATCH_MAX} people are watching, which is the most at once. Try again soon."
NOBODY = "Nobody is sharing a camera now."
FAILED = "The MULE did not take the video. Try again."


class RefusedError(Exception):
    """A request this program does not allow; the message is for the person."""


@dataclass(frozen=True)
class Turn:
    """One person's use of the one place."""

    who: str
    address: str
    session: str
    until: float
    moved: float
    received: int = 0


@dataclass
class Stage:
    """The one place: who has it, until when, and who watches."""

    clock: Callable[[], float] = time.monotonic
    turn: Turn | None = None
    ended: dict[str, str] = field(default_factory=dict)
    seen: dict[str, float] = field(default_factory=dict)
    browsers: int = 0

    def check_free(self, who: str) -> None:
        """Raise RefusedError while somebody else has the place."""
        if self.turn and self.turn.who != who:
            raise RefusedError(
                f"{self.turn.who} is sharing now. You can share when they stop."
            )

    def take(self, who: str, address: str, session: str) -> None:
        """Give the place to who. Their own earlier turn is replaced."""
        self.check_free(who)
        now = self.clock()
        self.turn = Turn(who, address, session, now + TURN_S, now)
        self.ended = {k: v for k, v in self.ended.items() if k != who}

    def keep(self, who: str) -> None:
        """Start who's 15 minutes again."""
        if not self.turn or self.turn.who != who:
            raise RefusedError("You are not sharing now.")
        self.turn = replace(self.turn, until=self.clock() + TURN_S)

    def heard(self, received: int) -> None:
        """Note how much video has arrived in all."""
        if self.turn and received > self.turn.received:
            self.turn = replace(self.turn, received=received, moved=self.clock())

    def over(self) -> str:
        """Return why the turn should end now, or nothing."""
        if not self.turn:
            return ""
        if self.clock() - self.turn.moved > SILENT_S:
            return "silent"
        return "time" if self.clock() > self.turn.until else ""

    def end(self, why: str = "") -> str:
        """Free the place and return the session to close."""
        turn, self.turn = self.turn, None
        if turn is None:
            return ""
        # Only the last turn's reason is kept.
        self.ended = {turn.who: ENDED[why]} if why else {}
        return turn.session

    def app(self, address: str) -> None:
        """Count a TAK app that asks for the video, or raise RefusedError when full."""
        now = self.clock()
        self.seen = {a: t for a, t in self.seen.items() if now - t <= GONE_S}
        if address not in self.seen:
            self.check_room()
        self.seen = {**self.seen, address: now}

    def check_room(self) -> None:
        """Raise RefusedError when the most people are watching."""
        if self.watching() >= WATCH_MAX:
            raise RefusedError(FULL)

    def watching(self) -> int:
        """Return how many people watch now, in browsers and TAK apps."""
        now = self.clock()
        return self.browsers + sum(now - t <= GONE_S for t in self.seen.values())

    def state(self, who: str) -> dict[str, Any]:
        """Return what who's page shows."""
        turn = self.turn
        mine = bool(turn and turn.who == who)
        return {
            "live": bool(turn),
            "who": turn.who if turn else "",
            "mine": mine,
            "left": max(0, round(turn.until - self.clock())) if turn and mine else 0,
            "watching": self.watching(),
            "ended": self.ended.get(who, ""),
        }


def fast(address: str, path: Path = LINKS, now: float | None = None) -> bool:
    """Say whether this phone reaches the host without a slow radio.

    Unknown is no, unless every other node's link is fast: then it does not
    matter which one the phone is on.
    """
    try:
        links = json.loads(path.read_text("utf-8"))
        age = (time.monotonic() if now is None else now) - float(links["mono"])
        if not 0 <= age <= LINKS_AGE_S:
            return False
        return address in links["fast"] or (
            address not in links["slow"] and links["all_fast"] is True
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False


def media_config(secret: str) -> str:
    """Return MediaMTX's settings. YAML 1.2 takes JSON as it is.

    mediamtx.yml, v1.23.0: overridePublisher, "Allow another client to disconnect
    the current publisher and publish in its place", is true when left out.
    hlsCDNSecret: "Secret to identify requests coming from a CDN", here this
    program, which counts the people itself. hlsVariant defaults to lowLatency,
    which needs HTTPS; iTAK 2.12.3 played mpegts over HTTP (2026-12-29).
    """
    here = "127.0.0.1"
    return json.dumps(
        {
            "logLevel": "warn",
            "api": True,
            "apiAddress": f"{here}:{API}",
            "rtsp": False,
            "rtmp": False,
            "srt": False,
            "moq": False,
            "hls": True,
            "hlsAddress": f"{here}:{HLS}",
            "hlsVariant": "mpegts",
            "hlsSegmentDuration": "1s",
            "hlsSegmentCount": 4,
            "hlsAlwaysRemux": True,
            "hlsCDNSecret": secret,
            "webrtc": True,
            "webrtcAddress": f"{here}:{WHIP}",
            "webrtcLocalUDPAddress": f":{MEDIA_UDP}",
            "webrtcIPsFromInterfacesList": ["br0"],
            "paths": {STREAM: {"overridePublisher": False}},
        },
        indent=1,
    )


def ask(
    port: int, method: str, path: str, body: bytes = b"", **headers: str
) -> tuple[int, bytes, str]:
    """Ask MediaMTX on this node: status, body and Location."""
    link = http.client.HTTPConnection("127.0.0.1", port, timeout=UPSTREAM_S)
    try:
        link.request(
            method,
            path,
            body or None,
            {k.replace("_", "-"): v for k, v in headers.items()},
        )
        reply = link.getresponse()
        return reply.status, reply.read(), reply.headers.get("Location") or ""
    except http.client.HTTPException as e:
        raise OSError(str(e)) from e
    finally:
        link.close()


class Video:
    """Runs MediaMTX while video is on, and applies the rules to it."""

    def __init__(
        self,
        conf: Path = CONF,
        run: Path = RUN,
        ask: Callable[..., tuple[int, bytes, str]] = ask,
        fast: Callable[[str], bool] = fast,
        start: Callable[..., Any] = subprocess.Popen,
    ) -> None:
        """Start with video off; tick() reads the administrator's choice."""
        self.conf, self.run, self.ask, self.fast = conf, run, ask, fast
        self.start = start
        self.stage = Stage()
        self.secret = secrets.token_hex(16)
        self.media: Any = None
        self.lock = threading.RLock()

    def wanted(self) -> bool:
        """Say whether video is on, and installed, on the TAK host."""
        try:
            node = json.loads((self.conf / "node.json").read_text("utf-8"))
        except (OSError, ValueError):
            return False
        return node.get("role") == "authority" and is_on(self.conf) and installed()

    def tick(self) -> None:
        """Start or stop MediaMTX, and end a turn that is over."""
        with self.lock:
            if not self.wanted():
                self.finish("off")
                self.quit()
                return
            if self.media is None or self.media.poll() is not None:
                self.finish("restart")
                self.launch()
                return
            try:
                self.measure()
            except (OSError, ValueError, KeyError, TypeError) as e:
                print(f"video: MediaMTX did not answer: {e}", file=sys.stderr)
            turn = self.stage.turn
            why = self.stage.over()
            if turn and not why and not self.fast(turn.address):
                why = "slow"
            if why:
                self.finish(why)

    def launch(self) -> None:
        """Start MediaMTX with settings only this program can read."""
        self.run.mkdir(parents=True, exist_ok=True)
        settings = self.run / "mediamtx.yml"
        settings.touch(mode=0o600)
        settings.write_text(media_config(self.secret), "utf-8")
        self.media = self.start([MEDIAMTX, str(settings)])

    def quit(self) -> None:
        """Stop MediaMTX."""
        if self.media is None:
            return
        self.media.terminate()
        try:
            self.media.wait(5)
        except subprocess.TimeoutExpired:
            self.media.kill()
        self.media = None

    def measure(self) -> None:
        """Read how much video arrived and how many browsers watch."""
        status, body, _ = self.ask(API, "GET", f"/v3/paths/get/{STREAM}")
        if status != 200:
            self.stage.browsers = 0
            return
        path = json.loads(body)
        self.stage.heard(int(path["bytesReceived"]))
        self.stage.browsers = sum(
            r.get("type") == "webRTCSession" for r in path.get("readers") or []
        )

    def finish(self, why: str = "") -> None:
        """End the turn, if there is one, and hang up on the sender."""
        with self.lock:
            session = self.stage.end(why)
        if session:
            try:
                self.ask(WHIP, "DELETE", session)
            except OSError as e:
                print(f"video: the sender was not hung up: {e}", file=sys.stderr)

    def ready(self, address: str) -> None:
        """Raise RefusedError unless video is on and this phone's link is fast."""
        if self.media is None or self.media.poll() is not None:
            raise RefusedError("Live video is off.")
        if not self.fast(address):
            raise RefusedError(SLOW)

    def share(self, who: str, address: str, offer: bytes) -> bytes:
        """Give who the place and return MediaMTX's answer to their browser."""
        with self.lock:
            self.ready(address)
            self.stage.check_free(who)
            self.finish()
            answer, session = self.offer("whip", offer)
            self.stage.take(who, address, session)
            return answer

    def watch(self, address: str, offer: bytes) -> bytes:
        """Let one more browser watch and return MediaMTX's answer to it."""
        with self.lock:
            self.ready(address)
            if not self.stage.turn:
                raise RefusedError(NOBODY)
            self.stage.check_room()
            answer, _session = self.offer("whep", offer)
            # Until MediaMTX is asked again, or several at once would all fit.
            self.stage.browsers += 1
            return answer

    def offer(self, kind: str, offer: bytes) -> tuple[bytes, str]:
        """Pass a browser's offer on: MediaMTX's answer and the session's address."""
        try:
            status, body, session = self.ask(
                WHIP, "POST", f"/{STREAM}/{kind}", offer, Content_Type="application/sdp"
            )
        except OSError as e:
            print(f"video: no answer to an offer: {e}", file=sys.stderr)
            raise RefusedError(FAILED) from e
        if status != 201 or not session.startswith(f"/{STREAM}/{kind}/"):
            print(f"video: an offer was answered with {status}", file=sys.stderr)
            raise RefusedError(FAILED)
        return body, session

    def piece(self, name: str, address: str) -> bytes:
        """Return one piece of the video, or its list, for a TAK app."""
        with self.lock:
            self.ready(address)
            if not self.stage.turn:
                raise RefusedError(NOBODY)
            self.stage.app(address)
        try:
            status, body, _ = self.ask(
                HLS, "GET", f"/{STREAM}/{name}", Authorization=f"Bearer {self.secret}"
            )
        except OSError as e:
            raise RefusedError(NOBODY) from e
        if status != 200:
            raise RefusedError(NOBODY)
        return body

    def page(self, who: str, address: str) -> dict[str, Any]:
        """Return everything one person's page shows."""
        with self.lock:
            on = self.media is not None
            return {
                "on": on,
                "slow": SLOW if on and not self.fast(address) else "",
                "most": WATCH_MAX,
                **self.stage.state(who),
            }


def make_handler(video: Video) -> type[BaseHTTPRequestHandler]:
    """Return the request handler. nginx says who asks and from where."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_: object) -> None:
            """Log no person's address."""

        def reply(self, status: int, body: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def say(self, status: int, value: object) -> None:
            self.reply(status, json.dumps(value).encode(), "application/json")

        def who(self) -> str:
            who = self.headers.get("X-FTX-Who", "")
            return who if WHO.fullmatch(who) else ""

        def address(self) -> str:
            return self.headers.get("X-Real-IP", "")

        def do_GET(self) -> None:
            path = self.path.partition("?")[0]
            if path == ADMIN + "state":
                return self.say(200, video.page("", ""))
            if path.startswith(f"/{STREAM}/"):
                return self.piece(path.removeprefix(f"/{STREAM}/"))
            if path == "/video/state" and self.who():
                return self.say(200, video.page(self.who(), self.address()))
            return self.say(404, {})

        def piece(self, name: str) -> None:
            if not PIECE.fullmatch(name):
                return self.say(404, {})
            try:
                body = video.piece(name, self.address())
            except RefusedError as e:
                return self.reply(404, str(e).encode(), "text/plain; charset=utf-8")
            kind = "application/vnd.apple.mpegurl" if name[-1] == "8" else "video/mp2t"
            return self.reply(200, body, kind)

        def do_POST(self) -> None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= OFFER_LIMIT:
                return self.say(413, {"why": FAILED})
            body = self.rfile.read(length)
            if self.path == ADMIN + "stop":
                video.finish("admin")
                return self.say(200, {})
            who = self.who()
            # A page elsewhere must not start a camera in a signed-in browser.
            if not who or self.headers.get("Sec-Fetch-Site") != "same-origin":
                return self.say(403, {"why": "Sign in again."})
            try:
                return self.act(who, body)
            except RefusedError as e:
                return self.say(409, {"why": str(e)})

        def act(self, who: str, body: bytes) -> None:
            if self.path == "/video/share":
                answer = video.share(who, self.address(), body)
                return self.reply(201, answer, "application/sdp")
            if self.path == "/video/watch":
                answer = video.watch(self.address(), body)
                return self.reply(201, answer, "application/sdp")
            if self.path == "/video/keep":
                with video.lock:
                    video.stage.keep(who)
            elif self.path == "/video/stop":
                with video.lock:
                    if video.stage.turn and video.stage.turn.who == who:
                        video.finish()
            else:
                return self.say(404, {})
            return self.say(200, video.page(who, self.address()))

    return Handler


# --- the setup page's switch ---------------------------------------------------


def installed() -> bool:
    """Say whether MediaMTX is here. An update that downloads nothing leaves it out."""
    return os.access(MEDIAMTX, os.X_OK)


def is_on(conf: Path) -> bool:
    """Say whether the administrator turned video on. Never chosen is off."""
    try:
        return json.loads((conf / FILE).read_text("utf-8")) == {"on": True}
    except (OSError, ValueError):
        return False


def write(conf: Path, on: object) -> None:
    """As root: keep the administrator's choice."""
    if not isinstance(on, bool):
        raise ValueError("not a video setting")
    publish_record(conf / FILE, json.dumps({"on": on}) + "\n", public=True)


def now_live() -> str:
    """Return who is sharing now, for the administrator, or nothing."""
    try:
        status, body, _ = ask(PORT, "GET", ADMIN + "state")
        who = json.loads(body)["who"] if status == 200 else ""
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return who if isinstance(who, str) and WHO.fullmatch(who) else ""


def stop_now() -> str:
    """Stop whoever is sharing, and return what to tell the administrator."""
    try:
        ask(PORT, "POST", ADMIN + "stop")
    except OSError:
        return "The camera was not stopped. Turn live video off instead."
    return "The camera was stopped."


def card(conf: Path, csrf: str, live: Callable[[], str] = now_live) -> str:
    """Return the administrator page's switch."""
    if not installed():
        return (
            "<details><summary>Live video: not installed</summary><p>This MULE was "
            "updated without its video program. Everything else works. The deployment "
            "guide, section 8, <b>Live video</b>, says how to add it.</p></details>"
        )
    on = is_on(conf)
    who = live() if on else ""
    state = f"on, {who} is sharing" if who else "on" if on else "off"
    token = f"<input type=hidden name=csrf value={csrf}>"
    stop = (
        f"<form method=post action=video>{token}"
        f"<button name=video value=stop>Stop {who}'s camera</button></form>"
        if who
        else ""
    )
    return (
        f"<details{' open' if who else ''}><summary>Live video: {state}</summary>{stop}"
        "<p>One person at a time shares their phone's camera from the map in their "
        f"browser. Up to {WATCH_MAX} people watch, there or in their TAK app's video "
        f"list as <b>{TITLE}</b>.</p>"
        "<p class=hint>There is no sound, and the MULE records nothing. Someone who "
        "watches can still record their own screen. Anyone on this Wi-Fi can watch, "
        "so tell people before you turn it on. It works over the fast link between "
        "MULEs, not over HaLow or LoRa.</p>"
        f"<form method=post action=video>{token}"
        f"<button name=video value={'off' if on else 'on'}>Turn live video "
        f"{'off' if on else 'on'}</button></form></details>"
    )


def serve() -> None:
    """Answer nginx, and keep the rules every TICK_S."""
    video = Video()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), make_handler(video))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        while True:
            video.tick()
            time.sleep(TICK_S)
    finally:
        video.quit()


if __name__ == "__main__":
    if sys.argv[1:] != ["serve"]:
        raise SystemExit((__doc__ or "").strip())
    serve()
