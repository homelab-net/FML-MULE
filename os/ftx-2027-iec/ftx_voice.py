"""Push-to-talk voice on the browser map: one channel, one talker at a time (B-44).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). Off until the administrator
turns it on. A person signed in to the browser map holds a button to talk; everyone
else who has the voice panel open hears them. One person at a time, 30 seconds a
turn, and the talker's name is shown (FINAL-SPRINT.md, part 5).

The browser encodes its microphone as Opus itself (WebCodecs) and sends one packet
every 20 ms over a WebSocket. This program only passes the talker's packets on, as
they are, to each listener: it decodes nothing, mixes nothing and keeps nothing.
Nothing is recorded. It is not joined to any radio: the DM-32 handhelds stay a
voice net of their own (FML-ADR-067). It never reaches LoRa, which carries TAK
messages only, and it refuses anyone whose path to the TAK host is a slow radio
(HaLow alone), as live video does, until voice over HaLow is measured.

nginx stands before it on a port of its own, 8447, so that ftx_first.py can send
voice behind emergencies, chat and positions and ahead of maps. nginx asks
OpenTAKServer who is signed in, as for live video, and sets the name.

Usage:
  ftx_voice.py serve
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import socket
import struct
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, BinaryIO

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ftx_durable import publish_record
from ftx_video import fast

CONF = Path("/etc/fml-ftx")
#: Whether voice is on, in CONF. A replacement host gets it (ftx_replica.py).
FILE = "voice.json"
#: This program, on this node only. nginx passes the browsers on.
PORT = 8095
#: nginx's own TLS port for voice alone, so that its packets can be marked
#: (ftx_first.PORTS). Browsers reach it from the map's page on 443.
PUBLIC_PORT = 8447
#: A turn (FINAL-SPRINT.md, part 5: "30 seconds a turn").
TURN_S = 30.0
#: A talker whose packets stop this long has let go, or has gone.
SILENT_S = 2.0
#: After a turn that ran out, its talker waits this long, so that another can answer.
REST_S = 5.0
#: People with the voice panel open at once: the number tested (FINAL-SPRINT.md,
#: part 5, "10 listeners"). Each one costs the Wi-Fi one copy of every packet.
LISTEN_MAX = 10
#: The page asks its encoder for 24 kbit/s in 20 ms packets (ftx-live-video.ts,
#: VOICE_BITRATE): about 60 bytes each. Opus's own limit for one packet is 1275
#: bytes (RFC 6716, 3.2.1), far above what 24 kbit/s makes.
PACKET_MAX = 400
#: What one talker may send on: the page asks for 24 kbit/s, but an encoder's
#: variable rate runs over it for a while (libopus at 24k made 38 kbit/s of a test
#: tone, voice_run.py). A page that sends more than this is cut to it, so that no
#: listener gets much more than asked.
RATE_BYTES_S = 40_000 // 8
BURST_BYTES = 4 * 1024
#: A listener that cannot keep up loses the oldest packets past this many (0.4 s).
#: Late speech is worse than a gap.
QUEUE_MAX = 20
#: A message from a browser, other than a packet, is a few words of JSON.
TEXT_MAX = 256
#: nginx closes a quiet connection after 60 s (templates/nginx-ots.conf); this
#: program speaks more often than that, and hangs up on one that says nothing back.
PING_S = 10.0
QUIET_S = 35.0
TICK_S = 0.5
WHO = re.compile(r"[A-Za-z0-9_]{1,64}")
ADMIN = "/admin/"
#: RFC 6455, 1.3: the server appends this to the browser's key.
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

#: Why a turn ended, in words for the person who had it.
ENDED = {
    "time": "Your 30 seconds are over. Let go, and wait a moment for an answer.",
    "silent": "Your voice stopped arriving. Hold the button to talk again.",
    "slow": "Your link to the MULE is too slow for voice now.",
    "admin": "The administrator turned voice off.",
}
SLOW = "Your link to the MULE is too slow for voice now. Chat still works."
FULL = f"{LISTEN_MAX} people are in voice, which is the most at once. Try again soon."
OFF = "Voice is off."


class RefusedError(Exception):
    """A request this program does not allow; the message is for the person."""


@dataclass
class Floor:
    """The one channel: who may talk now, until when, and how much they may send."""

    clock: Callable[[], float] = time.monotonic
    who: str = ""
    until: float = 0.0
    moved: float = 0.0
    tokens: float = 0.0
    filled: float = 0.0
    #: person -> why their last turn ended.
    ended: dict[str, str] = field(default_factory=dict)
    #: person -> when they may talk again.
    resting: dict[str, float] = field(default_factory=dict)

    def take(self, who: str) -> None:
        """Give who the channel, or raise RefusedError. Their own turn goes on."""
        now = self.clock()
        if self.who == who:
            return
        if self.who:
            raise RefusedError(f"{self.who} is talking. Wait until they stop.")
        if self.resting.get(who, 0.0) > now:
            raise RefusedError("Wait a moment, so that someone can answer.")
        self.who, self.until, self.moved = who, now + TURN_S, now
        self.tokens, self.filled = float(BURST_BYTES), now
        self.ended.pop(who, None)

    def passes(self, who: str, size: int) -> bool:
        """Say whether one packet from who goes on to the listeners."""
        if who != self.who or not 0 < size <= PACKET_MAX:
            return False
        now = self.clock()
        if now > self.until:
            return False
        self.tokens = min(
            float(BURST_BYTES), self.tokens + (now - self.filled) * RATE_BYTES_S
        )
        self.filled = now
        if size > self.tokens:
            return False
        self.tokens -= size
        self.moved = now
        return True

    def over(self) -> str:
        """Return why the turn should end now, a key of ENDED, or nothing."""
        if not self.who:
            return ""
        now = self.clock()
        if now > self.until:
            return "time"
        return "silent" if now - self.moved > SILENT_S else ""

    def end(self, why: str = "") -> str:
        """Free the channel and return who had it."""
        who, self.who = self.who, ""
        if who and why:
            self.ended[who] = ENDED[why]
        if who and why == "time":
            self.resting[who] = self.clock() + REST_S
        return who

    def state(self, who: str) -> dict[str, Any]:
        """Return what who's panel shows about the channel."""
        mine = bool(self.who) and self.who == who
        return {
            "who": self.who,
            "mine": mine,
            "left": max(0, round(self.until - self.clock())) if self.who else 0,
            "ended": "" if mine else self.ended.get(who, ""),
        }


# --- RFC 6455, the little of it a browser uses ------------------------------------


def accept_key(key: str) -> str:
    """Return Sec-WebSocket-Accept for a browser's key (RFC 6455, 4.2.2)."""
    digest = hashlib.sha1((key + WS_GUID).encode(), usedforsecurity=False).digest()
    return base64.b64encode(digest).decode()


def frame(opcode: int, payload: bytes = b"") -> bytes:
    """Return one unfragmented frame. RFC 6455, 5.1: a server never masks."""
    head = bytes([0x80 | opcode])
    n = len(payload)
    if n < 126:
        return head + bytes([n]) + payload
    if n < 1 << 16:
        return head + bytes([126]) + struct.pack("!H", n) + payload
    return head + bytes([127]) + struct.pack("!Q", n) + payload


def read_exact(stream: BinaryIO, n: int) -> bytes:
    """Read n bytes, or raise ConnectionError when the browser went."""
    data = stream.read(n) if n else b""
    if len(data) != n:
        raise ConnectionError("closed")
    return data


def read_frame(stream: BinaryIO, limit: int = PACKET_MAX) -> tuple[int, bytes]:
    """Read one frame from a browser: its opcode and unmasked payload.

    RFC 6455, 5.1: "a client MUST mask all frames that it sends to the server" and
    the server "MUST close the connection upon receiving a frame that is not
    masked". A page sends each packet and each word whole, so a fragment, or
    anything longer than limit, is refused too.
    """
    first, second = read_exact(stream, 2)
    opcode, n = first & 0x0F, second & 0x7F
    if not first & 0x80 or first & 0x70 or not second & 0x80:
        raise ConnectionError("a fragment, an extension or an unmasked frame")
    if n == 126:
        n = struct.unpack("!H", read_exact(stream, 2))[0]
    elif n == 127:
        n = struct.unpack("!Q", read_exact(stream, 8))[0]
    if n > max(limit, TEXT_MAX):
        raise ConnectionError("too long")
    mask = read_exact(stream, 4)
    data = read_exact(stream, n)
    key = int.from_bytes((mask * (n // 4 + 1))[:n], "big")
    return opcode, (int.from_bytes(data, "big") ^ key).to_bytes(n, "big")


TEXT, BINARY, CLOSE, PING, PONG = 0x1, 0x2, 0x8, 0x9, 0xA


class Peer:
    """One browser with the voice panel open: what waits to be sent to it."""

    def __init__(
        self, who: str, address: str, sock: socket.socket, wfile: BinaryIO
    ) -> None:
        """Start its writer; nothing is sent to it until it is added."""
        self.who, self.address, self.sock, self.wfile = who, address, sock, wfile
        self.out: deque[bytes] = deque()
        self.wake = threading.Condition()
        self.closed = self.closing = False
        self.dropped = 0
        self.writer = threading.Thread(target=self.write_all, daemon=True)
        self.writer.start()

    def push(self, data: bytes, packet: bool = False) -> None:
        """Queue one frame. Past QUEUE_MAX packets, the oldest packet goes."""
        with self.wake:
            if self.closed or self.closing:
                return
            self.out.append(data)
            if packet and len(self.out) > QUEUE_MAX:
                self.out.popleft()
                self.dropped += 1
            self.wake.notify()

    def write_all(self) -> None:
        """Send what waits, in order, until the browser goes."""
        while True:
            with self.wake:
                while not self.out and not self.closed and not self.closing:
                    self.wake.wait()
                if self.closed or not self.out:
                    break
                data = self.out.popleft()
            try:
                self.wfile.write(data)
                self.wfile.flush()
            except (OSError, ValueError):  # ValueError: the handler closed it
                break
        self.close()

    def end(self) -> None:
        """Send what waits, then hang up."""
        with self.wake:
            self.closing = True
            self.wake.notify()

    def close(self) -> None:
        """Stop sending, and hang up."""
        with self.wake:
            if self.closed:
                return
            self.closed = True
            self.wake.notify()
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class Voice:
    """The switch, the channel and who listens."""

    def __init__(
        self,
        conf: Path = CONF,
        fast: Callable[[str], bool] = fast,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Start with nobody in voice; tick() reads the administrator's choice."""
        self.conf, self.fast, self.clock = conf, fast, clock
        self.floor = Floor(clock)
        self.peers: list[Peer] = []
        self.lock = threading.RLock()
        self.on = False
        self.told = float("-inf")
        #: Packets that arrived, and those passed on (voice_run.py reports both).
        self.heard = self.passed = 0

    def wanted(self) -> bool:
        """Say whether voice is on, on the TAK host."""
        try:
            node = json.loads((self.conf / "node.json").read_text("utf-8"))
        except (OSError, ValueError):
            return False
        return node.get("role") == "authority" and is_on(self.conf)

    def tick(self) -> None:
        """Follow the switch, end a turn that is over, and drop slow links."""
        with self.lock:
            self.on = self.wanted()
            if not self.on:
                self.finish("admin")
                for peer in self.peers:
                    peer.close()
                self.peers = []
                return
            for peer in [p for p in self.peers if not self.fast(p.address)]:
                if peer.who == self.floor.who:
                    self.finish("slow")
                self.peers.remove(peer)
                self.say(peer, SLOW)
                peer.end()
            why = self.floor.over()
            if why:
                self.finish(why)
            now = self.clock()
            if now - self.told >= PING_S:
                self.told = now
                for peer in self.peers:
                    peer.push(frame(PING))
                self.tell()

    def join(self, peer: Peer) -> None:
        """Add one browser, or raise RefusedError."""
        with self.lock:
            if not self.on:
                raise RefusedError(OFF)
            if not self.fast(peer.address):
                raise RefusedError(SLOW)
            same = [p for p in self.peers if p.who == peer.who]
            if len(self.peers) - len(same) >= LISTEN_MAX:
                raise RefusedError(FULL)
            # The same person in a second tab, or back after a lost link.
            for old in same:
                self.leave(old)
            self.peers.append(peer)
            self.tell()

    def leave(self, peer: Peer) -> None:
        """Remove one browser; its turn ends with it."""
        with self.lock:
            if peer in self.peers:
                self.peers.remove(peer)
            if self.floor.who == peer.who and not any(
                p.who == peer.who for p in self.peers
            ):
                self.finish()
            peer.close()
            self.tell()

    def ask(self, peer: Peer, words: str) -> None:
        """Act on one message from a browser: talk or stop."""
        try:
            said = json.loads(words)
        except ValueError:
            return
        do = said.get("do") if isinstance(said, dict) else None
        with self.lock:
            if peer not in self.peers:
                return
            if do == "talk":
                try:
                    self.floor.take(peer.who)
                except RefusedError as e:
                    return self.say(peer, str(e))
            elif do == "stop" and self.floor.who == peer.who:
                self.finish()
            self.tell()
        return None

    def packet(self, peer: Peer, data: bytes) -> None:
        """Pass one packet from the talker on to everyone else."""
        with self.lock:
            self.heard += 1
            if peer not in self.peers or not self.floor.passes(peer.who, len(data)):
                return
            self.passed += 1
            out = frame(BINARY, data)
            for other in self.peers:
                if other.who != peer.who:
                    other.push(out, packet=True)

    def finish(self, why: str = "") -> None:
        """End the turn, if there is one."""
        with self.lock:
            if self.floor.end(why):
                self.tell()

    def state(self, who: str) -> dict[str, Any]:
        """Return what who's panel shows."""
        with self.lock:
            return {
                "t": "state",
                "on": self.on,
                "people": len({p.who for p in self.peers}),
                "most": LISTEN_MAX,
                **self.floor.state(who),
            }

    def tell(self) -> None:
        """Send each browser what its panel shows now."""
        with self.lock:
            for peer in self.peers:
                peer.push(frame(TEXT, json.dumps(self.state(peer.who)).encode()))

    def say(self, peer: Peer, words: str) -> None:
        """Tell one browser why something was refused."""
        peer.push(frame(TEXT, json.dumps({"t": "refused", "why": words}).encode()))

    def page(self, who: str, address: str) -> dict[str, Any]:
        """Return what the panel shows before it connects."""
        with self.lock:
            return {
                **self.state(who),
                "slow": SLOW if self.on and not self.fast(address) else "",
                "port": PUBLIC_PORT,
            }


def make_handler(voice: Voice) -> type[BaseHTTPRequestHandler]:
    """Return the request handler. nginx says who asks and from where."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_: object) -> None:
            """Log no person's address."""

        def say(self, status: int, value: object) -> None:
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def who(self) -> str:
            who = self.headers.get("X-FTX-Who", "")
            return who if WHO.fullmatch(who) else ""

        def do_GET(self) -> None:
            path = self.path.partition("?")[0]
            if path == ADMIN + "state":
                return self.say(200, voice.state(""))
            if path == "/voice/state" and self.who():
                return self.say(200, voice.page(self.who(), self.address()))
            if path == "/voice/talk":
                return self.talk()
            return self.say(404, {})

        def address(self) -> str:
            return self.headers.get("X-Real-IP", "")

        def talk(self) -> None:
            """Take the browser's WebSocket, and read from it until it goes."""
            who, key = self.who(), self.headers.get("Sec-WebSocket-Key", "")
            upgrade = self.headers.get("Upgrade", "").lower() == "websocket"
            # RFC 6455, 10.2: a server checks Origin, so that a page elsewhere
            # cannot use this browser's sign-in to listen or to talk.
            origin = f"https://{self.headers.get('Host', '').partition(':')[0]}"
            if not who or self.headers.get("Origin") != origin:
                return self.say(403, {"why": "Sign in again."})
            if (
                not upgrade
                or not key
                or self.headers.get("Sec-WebSocket-Version") != "13"
            ):
                return self.say(400, {})
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept_key(key))
            self.end_headers()
            self.wfile.flush()
            self.close_connection = True
            self.connection.settimeout(QUIET_S)
            peer = Peer(who, self.address(), self.connection, self.wfile)
            try:
                voice.join(peer)
            except RefusedError as e:
                voice.say(peer, str(e))
                # RFC 6455, 7.4.1: 1008 "a message that violates its policy".
                peer.push(frame(CLOSE, struct.pack("!H", 1008)))
                peer.end()
                peer.writer.join(QUIET_S)
                return None
            try:
                self.listen(peer)
            except (OSError, ConnectionError):
                pass
            finally:
                voice.leave(peer)
            return None

        def listen(self, peer: Peer) -> None:
            while not peer.closed:
                opcode, data = read_frame(self.rfile)
                if opcode == BINARY:
                    voice.packet(peer, data)
                elif opcode == TEXT and len(data) <= TEXT_MAX:
                    voice.ask(peer, data.decode("utf-8", "replace"))
                elif opcode == PING:
                    peer.push(frame(PONG, data))
                elif opcode == CLOSE:
                    peer.push(frame(CLOSE, data[:2]))
                    return
                elif opcode != PONG:
                    return

    return Handler


# --- the setup page's switch ---------------------------------------------------


def is_on(conf: Path) -> bool:
    """Say whether the administrator turned voice on. Never chosen is off."""
    try:
        return json.loads((conf / FILE).read_text("utf-8")) == {"on": True}
    except (OSError, ValueError):
        return False


def write(conf: Path, on: object) -> None:
    """As root: keep the administrator's choice."""
    if not isinstance(on, bool):
        raise ValueError("not a voice setting")
    publish_record(conf / FILE, json.dumps({"on": on}) + "\n", public=True)


def card(conf: Path, csrf: str) -> str:
    """Return the administrator page's switch."""
    on = is_on(conf)
    token = f"<input type=hidden name=csrf value={csrf}>"
    return (
        f"<details><summary>Voice: {'on' if on else 'off'}</summary>"
        "<p>Push to talk on the map in people's browsers: one channel, one person at "
        f"a time, 30 seconds a turn, up to {LISTEN_MAX} people at once. Their name "
        "is shown while they talk.</p>"
        "<p class=hint>Nothing is recorded. It does not reach the handheld radios, "
        "and it works over the fast link between MULEs, not over HaLow or LoRa. "
        "On an iPhone it needs iOS 26 or later, and it may stop when another app is "
        "in front or the phone is locked. Keep using the voice radios for anything "
        "that matters.</p>"
        f"<form method=post action=voice>{token}"
        f"<button name=voice value={'off' if on else 'on'}>Turn voice "
        f"{'off' if on else 'on'}</button></form></details>"
    )


def serve() -> None:
    """Answer nginx, and keep the rules every TICK_S."""
    voice = Voice()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), make_handler(voice))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    while True:
        voice.tick()
        time.sleep(TICK_S)


if __name__ == "__main__":
    if sys.argv[1:] != ["serve"]:
        raise SystemExit((__doc__ or "").strip())
    serve()
