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
import html
import http.client
import json
import os
import re
import secrets
import socket
import ssl
import struct
import subprocess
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
        mumble: MumbleServer | None = None,
    ) -> None:
        """Start with nobody in voice; tick() reads the administrator's choice."""
        self.conf, self.fast, self.clock = conf, fast, clock
        #: The Mumble server for ATAK's Vx plugin, where it is installed.
        self.mumble = mumble
        #: Who has the channel, when it is someone in Mumble rather than a browser.
        self.mumble_who = ""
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
            if self.mumble:
                if self.on and atak_on(self.conf):
                    self.mumble.keep(self)
                else:
                    self.mumble.stop()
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
            self.spread(peer.who, data)
            if self.mumble:
                self.mumble.send(data)

    def spread(self, who: str, data: bytes) -> None:
        """Queue one packet for every browser but who's own."""
        out = frame(BINARY, data)
        for other in self.peers:
            if other.who != who:
                other.push(out, packet=True)

    def from_mumble(self, who: str, data: bytes, last: bool) -> None:
        """Pass one packet from someone in Mumble on to the browsers.

        They take the channel as a browser does, and are held to its rules for
        the browsers. Mumble itself has no turns: people there hear each other
        whoever has the channel here.
        """
        with self.lock:
            if not self.on or not who:
                return
            if self.floor.who != who:
                try:
                    self.floor.take(who)
                except RefusedError:
                    return
                self.mumble_who = who
                self.tell()
            if data and self.floor.passes(who, len(data)):
                self.spread(who, data)
            if last:
                self.finish()

    def finish(self, why: str = "") -> None:
        """End the turn, if there is one. Mumble hears a browser's turn end."""
        with self.lock:
            who = self.floor.end(why)
            if not who:
                return
            if who != self.mumble_who and self.mumble:
                self.mumble.send(b"", last=True)
            self.mumble_who = ""
            self.tell()

    def state(self, who: str) -> dict[str, Any]:
        """Return what who's panel shows."""
        with self.lock:
            return {
                "t": "state",
                "on": self.on,
                "people": len({p.who for p in self.peers} | set(self.in_mumble())),
                "most": LISTEN_MAX,
                **self.floor.state(who),
            }

    def in_mumble(self) -> list[str]:
        """Return who is in voice from a Mumble app."""
        return self.mumble.people() if self.mumble else []

    def admin(self) -> dict[str, Any]:
        """Return what the setup page shows, the Mumble password among it."""
        with self.lock:
            running = bool(self.mumble and self.mumble.links)
            return {
                **self.state(""),
                "mumble": {
                    "running": running,
                    "port": MUMBLE_PORT,
                    "password": mumble_password(self.mumble.state)
                    if running and self.mumble
                    else "",
                    "people": self.in_mumble(),
                },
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
                return self.say(200, voice.admin())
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


# --- ATAK: a Mumble server for the Vx plugin (FINAL-SPRINT.md part 5, step 2) -----

#: Debian 13's package mumble-server, 1.5.735. install.sh stops the package's own
#: service: this program runs the server only while voice is on.
MUMBLE_SERVER = "/usr/sbin/mumble-server"
#: mumble-server.ini: "Port to bind TCP and UDP sockets to." 64738 when left out.
MUMBLE_PORT = 64738
#: Where the server password stays across restarts: the only file this program keeps.
STATE = Path("/var/lib/ftx-voice")
#: Copied here by ftx-voice.service before it starts: the TAK server's certificate.
RUN = Path("/run/ftx-voice")
#: How the browsers show in Mumble. mumble-server.ini, username: "Regular
#: expression used to validate user names", [-=\w\[\]\{\}\(\)\@\|\.]+ when left out.
BRIDGE = "Browser-map"
#: The server's administrator, who may see each person's address (Mumble.proto,
#: UserStats.address) and put out one whose link is too slow.
GUARD = "SuperUser"
#: Mumble.proto, in the order of its messages: the number of each on the wire.
VERSION, UDP_TUNNEL, AUTHENTICATE, M_PING, REJECT, SERVER_SYNC = 0, 1, 2, 3, 4, 5
USER_REMOVE, USER_STATE, USER_STATS = 8, 9, 22
#: Said as 1.4.0, the server sends this client the audio of before 1.5 (Mumble's
#: docs/dev/network-protocol/voice_data.md: one header byte, type 4 for Opus).
OLD_VERSION = (1 << 16) | (4 << 8)
OPUS = 4
#: The Opus length's "terminator bit" (voice_data.md): the talker let go.
LAST = 0x2000
#: Each 20 ms packet is two of Mumble's 10 ms frames in its sequence numbers.
FRAMES = 2
GUARD_S = 5.0
#: A Mumble server that stopped, or never started, is started again after this.
MUMBLE_RETRY_S = 30.0


def varint(n: int) -> bytes:
    """Return Mumble's own variable-length integer (voice_data.md, not protobuf's)."""
    if n < 0x80:
        return bytes([n])
    if n < 0x4000:
        return bytes([0x80 | n >> 8, n & 0xFF])
    if n < 0x200000:
        return bytes([0xC0 | n >> 16]) + (n & 0xFFFF).to_bytes(2, "big")
    if n < 0x10000000:
        return bytes([0xE0 | n >> 24]) + (n & 0xFFFFFF).to_bytes(3, "big")
    return bytes([0xF0]) + n.to_bytes(4, "big")


def read_varint(data: bytes, at: int) -> tuple[int, int]:
    """Read one of Mumble's integers: its value and where the next begins."""
    first = data[at]
    # The leading 1 bits say how many bytes follow; the rest of the first is high.
    for top, size in ((0x80, 0), (0xC0, 1), (0xE0, 2), (0xF0, 3)):
        if first < top:
            high = first & (0xFF ^ top)
            low = int.from_bytes(data[at + 1 : at + 1 + size], "big")
            return high << 8 * size | low, at + 1 + size
    if first & 0xFC == 0xF0:
        return int.from_bytes(data[at + 1 : at + 5], "big"), at + 5
    raise ValueError("a number this client never needs")


def pb(*fields: tuple[int, int | str | bytes]) -> bytes:
    """Return a protobuf message of varints and strings (protobuf's encoding)."""
    out = b""
    for number, value in fields:
        if isinstance(value, int):
            out += pb_varint(number << 3) + pb_varint(value)
        else:
            raw = value.encode() if isinstance(value, str) else value
            out += pb_varint(number << 3 | 2) + pb_varint(len(raw)) + raw
    return out


def pb_varint(n: int) -> bytes:
    """Return protobuf's base-128 integer."""
    out = b""
    while True:
        low, n = n & 0x7F, n >> 7
        if not n:
            return out + bytes([low])
        out += bytes([0x80 | low])


def pb_fields(data: bytes) -> dict[int, list[int | bytes]]:
    """Read a protobuf message: each field's values, by number."""
    out: dict[int, list[int | bytes]] = {}
    at = 0
    while at < len(data):
        key, at = pb_read(data, at)
        number, kind = key >> 3, key & 7
        value: int | bytes
        if kind == 0:
            value, at = pb_read(data, at)
        elif kind == 2:
            size, at = pb_read(data, at)
            value, at = data[at : at + size], at + size
        elif kind in (1, 5):
            size = 8 if kind == 1 else 4
            value, at = data[at : at + size], at + size
        else:
            raise ValueError("a protobuf field of an unknown kind")
        out.setdefault(number, []).append(value)
    return out


def pb_read(data: bytes, at: int) -> tuple[int, int]:
    """Read one base-128 integer."""
    n = shift = 0
    while True:
        byte = data[at]
        n |= (byte & 0x7F) << shift
        at += 1
        if byte < 0x80:
            return n, at
        shift += 7


def audio_out(sequence: int, opus: bytes, last: bool) -> bytes:
    """Return one packet this client sends: header, sequence, length, Opus."""
    size = len(opus) | (LAST if last else 0)
    return bytes([OPUS << 5]) + varint(sequence) + varint(size) + opus


def audio_in(data: bytes) -> tuple[int, bytes, bool] | None:
    """Read one packet the server sends: who said it, its Opus and whether it ends."""
    if not data or data[0] >> 5 != OPUS:
        return None
    session, at = read_varint(data, 1)
    _sequence, at = read_varint(data, at)
    size, at = read_varint(data, at)
    return session, data[at : at + (size & 0x1FFF)], bool(size & LAST)


def ipv4(address: bytes) -> str:
    """Return the IPv4 address in Mumble's 16 bytes (IPv4-mapped IPv6), or ''."""
    if len(address) == 16 and address[:12] == b"\0" * 10 + b"\xff\xff":
        return ".".join(str(b) for b in address[12:])
    return ""


class Link:
    """One client of this node's Mumble server: the browsers' voice, or its guard."""

    def __init__(
        self, voice: Voice, host: str, port: int, name: str, password: str
    ) -> None:
        """Connect from a thread of its own, and again whenever the link is lost."""
        self.voice, self.host, self.port = voice, host, port
        self.name, self.password = name, password
        self.names: dict[int, str] = {}
        self.session = -1
        self.sequence = 0
        self.sock: ssl.SSLSocket | None = None
        self.lock = threading.Lock()
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self) -> None:
        """Keep connected until stopped."""
        while not self.stopped.is_set():
            try:
                self.talk_to_server()
            except (OSError, ValueError, IndexError) as e:
                if not self.stopped.is_set():
                    print(f"voice: Mumble link {self.name}: {e}", file=sys.stderr)
            self.close()
            self.stopped.wait(5)

    def talk_to_server(self) -> None:
        """Say who this is, then read the server until the link goes."""
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        # Its own server on this node, with the TAK server's certificate: the name
        # in it is the TAK host's, not this address.
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        raw = socket.create_connection((self.host, self.port), timeout=10)
        self.sock = context.wrap_socket(raw)
        self.sock.settimeout(PING_S / 2)
        self.message(VERSION, pb((1, OLD_VERSION), (2, "FML MULE"), (3, "Linux")))
        self.message(AUTHENTICATE, pb((1, self.name), (2, self.password), (5, 1)))
        pinged = asked = 0.0
        # Read into a buffer of its own: a socket file that timed out once cannot
        # be read again (Python's socket.SocketIO), and a quiet server is normal.
        waiting = bytearray()
        while not self.stopped.is_set():
            now = time.monotonic()
            if now - pinged >= PING_S:
                self.message(M_PING, pb((1, int(now))))
                pinged = now
            if self.name == GUARD and self.session >= 0 and now - asked >= GUARD_S:
                asked = now
                for session, who in list(self.names.items()):
                    if session != self.session and who not in (BRIDGE, GUARD):
                        self.message(USER_STATS, pb((1, session)))
            try:
                more = self.sock.recv(65536)
            except TimeoutError:
                continue
            if not more:
                raise ConnectionError("the server closed the link")
            waiting += more
            while len(waiting) >= 6:
                kind, size = struct.unpack("!HI", waiting[:6])
                if size > 1 << 20:
                    raise ValueError("a message too long for this client")
                if len(waiting) < 6 + size:
                    break
                self.handle(kind, bytes(waiting[6 : 6 + size]))
                del waiting[: 6 + size]

    def handle(self, kind: int, data: bytes) -> None:
        """Act on one message from the server."""
        if kind == UDP_TUNNEL and self.name == BRIDGE:
            heard = audio_in(data)
            if heard and heard[0] != self.session:
                who = self.names.get(heard[0], "")
                if who and who not in (BRIDGE, GUARD):
                    self.voice.from_mumble(who, heard[1], heard[2])
            return
        if kind == UDP_TUNNEL:
            return
        fields = pb_fields(data)
        first = {n: v[0] for n, v in fields.items()}
        if kind == SERVER_SYNC:
            self.session = int(first.get(1, -1))  # type: ignore[arg-type]
        elif kind == USER_STATE and 1 in first and 3 in first:
            self.names[int(first[1])] = bytes(first[3]).decode()  # type: ignore[arg-type]
        elif kind == USER_REMOVE and 1 in first:
            self.names.pop(int(first[1]), None)  # type: ignore[arg-type]
        elif kind == USER_STATS and 1 in first and 14 in first:
            address = ipv4(bytes(first[14]))  # type: ignore[arg-type]
            if address and not self.voice.fast(address):
                self.message(USER_REMOVE, pb((1, int(first[1])), (3, SLOW)))  # type: ignore[arg-type]
        elif kind == REJECT:
            why = bytes(first.get(2, b"")).decode()  # type: ignore[arg-type]
            raise ValueError(f"refused: {why}")

    def message(self, kind: int, payload: bytes) -> None:
        """Send one message: its number, its length, itself."""
        with self.lock:
            if self.sock is None:
                raise OSError("not connected")
            self.sock.sendall(struct.pack("!HI", kind, len(payload)) + payload)

    def send(self, opus: bytes, last: bool = False) -> None:
        """Send one packet of a browser's voice, over the TCP link (UDPTunnel)."""
        if self.session < 0:
            return
        packet = audio_out(self.sequence, opus, last)
        self.sequence = 0 if last else self.sequence + FRAMES
        try:
            self.message(UDP_TUNNEL, packet)
        except OSError:
            pass

    def close(self) -> None:
        """Drop the link; run() makes a new one unless stopped."""
        self.session = -1
        self.names = {}
        sock, self.sock = self.sock, None
        if sock:
            try:
                sock.close()
            except OSError:
                pass


def mumble_ini(run: Path, host: str, password: str) -> str:
    """Return the Mumble server's settings, each beside the line that explains it.

    Quoted from mumble-server.ini as Mumble 1.5.735 ships it.
    """
    lines = {
        # "Path to database. If blank, will search for mumble-server.sqlite in
        # default locations": this program's own runtime folder, gone at a restart.
        "database": f"{run}/mumble.sqlite",
        # "Port to bind TCP and UDP sockets to."
        "port": str(MUMBLE_PORT),
        # "Specific IP or hostname to bind to. If this is left blank (default), the
        # server will bind to all available addresses": the TAK host's address
        # alone, so that it is never reached from a network lent for the internet.
        "host": host,
        # "Password to join server."
        "serverpassword": password,
        # "Maximum bandwidth (in bits per second) clients are allowed to send speech
        # at", 558000 when left out: 24 kbit/s of Opus and its packets' headers.
        "bandwidth": "48000",
        # "Maximum number of concurrent clients allowed", 100: the browsers' own
        # limit, and this program's two.
        "users": str(LISTEN_MAX + 2),
        # "If the welcome message is set to an empty string, no welcome message
        # will be sent to clients."
        "welcometext": "",
        # "A flag dictating whether clients may use the built-in recording
        # function ... any client that tries to start a recording is kicked", true
        # when left out. Nothing of voice is recorded (FINAL-SPRINT.md part 5).
        "allowRecording": "false",
        # "Set to 0 to keep forever, or -1 to disable logging to the DB."
        "logdays": "-1",
        # "If you want to use ZeroC Ice to communicate with the server, you need to
        # specify the endpoint": none, so no Ice.
        "ice": "",
        # "bonjour service discovery protocol": not on the exercise Wi-Fi.
        "bonjour": "false",
        # "If you have a proper SSL certificate, you can provide the filenames
        # here. Otherwise, the server will create its own certificate": the TAK
        # server's, which ftx-voice.service copies here before it starts.
        "sslCert": f"{run}/mumble.pem",
        "sslKey": f"{run}/mumble.key",
        # "To avoid autobanning successful connection attempts from the same IP
        # address, set autobanSuccessfulConnections=false": a phone put out for a
        # slow link, and this program's own links, connect again.
        "autobanSuccessfulConnections": "false",
        # "the name of the root channel".
        "registerName": "MULE voice",
    }
    return "".join(f"{key}={value}\n" for key, value in lines.items())


def mumble_password(state: Path = STATE) -> str:
    """Return the password people type into Vx, made once and kept."""
    path = state / "mumble-password"
    try:
        found = path.read_text("ascii").strip()
    except OSError:
        found = ""
    if re.fullmatch(r"[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}", found):
        return found
    letters = "abcdefghjkmnpqrstuvwxyz23456789"
    made = "-".join(
        "".join(secrets.choice(letters) for _ in range(4)) for _ in range(3)
    )
    publish_record(path, made + "\n")
    return made


class MumbleServer:
    """Runs the Mumble server while voice is on, and this program's two clients."""

    def __init__(
        self,
        run: Path = RUN,
        state: Path = STATE,
        binary: str = MUMBLE_SERVER,
        start: Callable[..., Any] = subprocess.Popen,
    ) -> None:
        """Start with nothing running."""
        self.run, self.state, self.binary, self.start = run, state, binary, start
        self.process: Any = None
        self.links: list[Link] = []
        self.host = ""
        self.tried = float("-inf")

    def installed(self) -> bool:
        """Say whether the server and the TAK server's certificate are here."""
        files = (self.run / "mumble.pem", self.run / "mumble.key")
        return os.access(self.binary, os.X_OK) and all(f.exists() for f in files)

    def keep(self, voice: Voice) -> None:
        """Start the server and the links, or again if it stopped, at most so often.

        A server that cannot start (its port taken, a bad certificate) is tried
        again after MUMBLE_RETRY_S, and never stops the browsers' voice.
        """
        if self.process is not None and self.process.poll() is None:
            return
        self.stop()
        now = time.monotonic()
        if not self.installed() or now - self.tried < MUMBLE_RETRY_S:
            return
        self.tried = now
        try:
            self.launch(voice)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"voice: the Mumble server did not start: {e}", file=sys.stderr)
            self.stop()

    def launch(self, voice: Voice) -> None:
        """Write the settings, set the SuperUser password, and start it all."""
        self.host = host_address(voice.conf)
        password = mumble_password(self.state)
        self.run.mkdir(parents=True, exist_ok=True)
        ini = self.run / "mumble-server.ini"
        ini.touch(mode=0o600)
        ini.write_text(mumble_ini(self.run, self.host, password), "utf-8")
        # mumble-server -h: "-readsupw [srv] Reads password for server srv from
        # standard input." A new database logs the password it makes for SuperUser;
        # this one is read from here and never written anywhere.
        guard = secrets.token_urlsafe(18)
        setting = self.start(
            [self.binary, "-ini", str(ini), "-readsupw"], stdin=subprocess.PIPE
        )
        setting.communicate(guard.encode(), timeout=60)
        self.process = self.start([self.binary, "-fg", "-ini", str(ini)])
        time.sleep(1)
        self.links = [
            Link(voice, self.host, MUMBLE_PORT, BRIDGE, password),
            Link(voice, self.host, MUMBLE_PORT, GUARD, guard),
        ]

    def send(self, opus: bytes, last: bool = False) -> None:
        """Pass a browser's packet to Mumble."""
        for link in self.links:
            if link.name == BRIDGE:
                link.send(opus, last)

    def people(self) -> list[str]:
        """Return who is in Mumble, but this program's own two."""
        for link in self.links:
            if link.name == BRIDGE:
                return sorted(
                    n for n in link.names.values() if n not in (BRIDGE, GUARD)
                )
        return []

    def stop(self) -> None:
        """Stop the links and the server."""
        for link in self.links:
            link.stopped.set()
            link.close()
        self.links = []
        if self.process is None:
            return
        self.process.terminate()
        try:
            self.process.wait(5)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self.process = None


def host_address(conf: Path) -> str:
    """Return the TAK host's address, which its phones reach as ots.<domain>."""
    try:
        node = json.loads((conf / "node.json").read_text("utf-8"))
        return str(node.get("authority") or node["address"])
    except (OSError, ValueError, KeyError):
        return "127.0.0.1"


# --- the setup page's switch ---------------------------------------------------


def setting(conf: Path) -> dict[str, bool]:
    """Return the administrator's choice, voice and ATAK's way in; unset is off."""
    try:
        found = json.loads((conf / FILE).read_text("utf-8"))
    except (OSError, ValueError):
        return {"on": False, "atak": False}
    on = isinstance(found, dict) and found.get("on") is True
    return {"on": on, "atak": on and found.get("atak") is True}


def is_on(conf: Path) -> bool:
    """Say whether the administrator turned voice on."""
    return setting(conf)["on"]


def atak_on(conf: Path) -> bool:
    """Say whether the administrator turned ATAK's way in on too (its own switch)."""
    return setting(conf)["atak"]


def write(conf: Path, value: object) -> None:
    """As root: keep the administrator's choice, voice alone or with ATAK's way in."""
    if isinstance(value, bool):
        value = {"on": value, "atak": False}
    if (
        not isinstance(value, dict)
        or set(value) != {"on", "atak"}
        or not all(isinstance(v, bool) for v in value.values())
        or (value["atak"] and not value["on"])
    ):
        raise ValueError("not a voice setting")
    publish_record(conf / FILE, json.dumps(value) + "\n", public=True)


def admin_state() -> dict[str, Any] | None:
    """Ask this program what the setup page shows, or None when it is down."""
    link = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
    try:
        link.request("GET", ADMIN + "state")
        reply = link.getresponse()
        found = json.loads(reply.read()) if reply.status == 200 else None
    except (OSError, ValueError, http.client.HTTPException):
        found = None
    finally:
        link.close()
    return found if isinstance(found, dict) else None


def card(
    conf: Path,
    csrf: str,
    ask: Callable[[], dict[str, Any] | None] = admin_state,
) -> str:
    """Return the administrator page's switch, and how ATAK joins when it can."""
    on, atak = is_on(conf), atak_on(conf)
    token = f"<input type=hidden name=csrf value={csrf}>"
    mumble = ((ask() if atak else None) or {}).get("mumble") or {}
    switch = (
        f"<form method=post action=voice>{token}<button name=voice "
        f"value=atak-{'off' if atak else 'on'}>Turn ATAK voice "
        f"{'off' if atak else 'on'}</button></form>"
    )
    atak_words = ""
    if atak and mumble.get("running"):
        password = html.escape(str(mumble.get("password", "")))
        atak_words = (
            "<p>ATAK voice is on, untested with its Vx plugin. In Vx's Voice "
            f"Preferences: the server <b>{html.escape(host_address(conf))}</b>, port "
            f"<b>{MUMBLE_PORT}</b>, password <b>{password}</b>. The phone needs the "
            "TAK server's certificate installed as a CA certificate first. Vx "
            "has no turns: people there hear each other at any time, and the "
            "browsers hear one of them at a time.</p>"
        )
    elif atak:
        atak_words = (
            "<p class=hint>ATAK voice is on but not running: it needs the "
            "mumble-server package and the TAK server's certificate. The deployment "
            "guide, section 8, <b>Push-to-talk voice</b>, says how.</p>"
        )
    elif on:
        atak_words = (
            "<p class=hint>ATAK voice, through a Mumble server for ATAK's Vx plugin, "
            "is off. It is untested with Vx, and opens port 64738 on this Wi-Fi to "
            "anyone with its password.</p>"
        )
    atak_words += switch if on else ""
    return (
        f"<details><summary>Voice: {'on' if on else 'off'}</summary>"
        "<p>Push to talk on the map in people's browsers: one channel, one person at "
        f"a time, 30 seconds a turn, up to {LISTEN_MAX} people at once. Their name "
        "is shown while they talk.</p>"
        f"{atak_words}"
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
    voice = Voice(mumble=MumbleServer())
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
