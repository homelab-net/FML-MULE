"""Tests for push-to-talk voice (os/ftx-2027-iec/ftx_voice.py, B-44).

The browsers here are WebSocket clients written for the test, sending packets as a
page does: masked binary frames, one Opus packet each. The relay never decodes a
packet, so made-up bytes of a real packet's size test it as well as real ones;
test/ftx-2027-iec/voice_run.py sends real Opus.
"""

from __future__ import annotations

import base64
import json
import os
import socket
import struct
import sys
import threading
import time
from collections.abc import Callable, Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
FTX = ROOT / "os" / "ftx-2027-iec"
sys.path.insert(0, str(FTX))
import ftx_first as first  # noqa: E402
import ftx_replica  # noqa: E402
import ftx_voice as vo  # noqa: E402

#: What a page's encoder makes at 24 kbit/s in 20 ms: about 60 bytes.
PACKET = 60
HOST = "ots.ftx.lan"


class Clock:
    """Time the test moves."""

    now = 1000.0

    def __call__(self) -> float:
        """Say what time it is."""
        return self.now


class Browser:
    """One page with the voice panel open, as a WebSocket client."""

    def __init__(
        self,
        port: int,
        who: str,
        origin: str = f"https://{HOST}",
        address: str = "10.77.0.50",
    ) -> None:
        """Connect and read the answer to the handshake."""
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(
            (
                "GET /voice/talk HTTP/1.1\r\n"
                f"Host: {HOST}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                f"Origin: {origin}\r\nX-FTX-Who: {who}\r\nX-Real-IP: {address}\r\n\r\n"
            ).encode()
        )
        self.file = self.sock.makefile("rb")
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            byte = self.file.read(1)
            if not byte:
                break
            head += byte
        self.status = int(head.split()[1]) if head else 0
        self.sock.settimeout(60)
        self.accept = vo.accept_key(key)
        self.head = head.decode()
        self.packets: list[bytes] = []
        self.states: list[dict[str, Any]] = []
        self.refused: list[str] = []
        self.closed = threading.Event()
        self.error = ""
        self.reader = threading.Thread(target=self.read, daemon=True)
        if self.status == 101:
            self.reader.start()

    def send(self, opcode: int, payload: bytes) -> None:
        """Send one masked frame (RFC 6455, 5.3)."""
        mask = os.urandom(4)
        n = len(payload)
        length = (
            bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack("!H", n)
        )
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes([0x80 | opcode]) + length + mask + body)

    def ask(self, do: str) -> None:
        """Ask to talk, or to stop."""
        self.send(vo.TEXT, json.dumps({"do": do}).encode())

    def read(self) -> None:
        """Keep what the relay sends; answer its pings as a browser does."""
        try:
            while True:
                first_byte, second = self.file.read(2)
                n = second & 0x7F
                if n == 126:
                    n = struct.unpack("!H", self.file.read(2))[0]
                data = self.file.read(n)
                opcode = first_byte & 0x0F
                if opcode == vo.BINARY:
                    self.packets.append(data)
                elif opcode == vo.TEXT:
                    said = json.loads(data)
                    if said["t"] == "state":
                        self.states.append(said)
                    else:
                        self.refused.append(said["why"])
                elif opcode == vo.PING:
                    self.send(vo.PONG, data)
                elif opcode == vo.CLOSE:
                    break
        except (OSError, ValueError) as e:
            self.error = repr(e)
        self.closed.set()

    def close(self) -> None:
        """Hang up. The socket stays open while its file is."""
        self.sock.shutdown(socket.SHUT_RDWR)
        self.sock.close()


def until(test: Callable[[], object], seconds: float = 5.0) -> None:
    """Wait for something that happens on another thread."""
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.01)


@pytest.fixture
def slow() -> set[str]:
    """Return the addresses whose link is too slow."""
    return set()


@pytest.fixture
def clock() -> Clock:
    """Return the relay's clock."""
    return Clock()


@pytest.fixture
def voice(tmp_path: Path, slow: set[str], clock: Clock) -> vo.Voice:
    """Return voice switched on, on a TAK host."""
    (tmp_path / "node.json").write_text('{"role": "authority"}')
    vo.write(tmp_path, True)
    out = vo.Voice(tmp_path, lambda a: a not in slow, clock)
    out.tick()
    return out


@pytest.fixture
def port(voice: vo.Voice) -> Iterator[int]:
    """Run the relay, answering as nginx passes browsers on."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), vo.make_handler(voice))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def packets(n: int, tag: int) -> list[bytes]:
    """Return n different packets of a real packet's size."""
    return [bytes([tag, i % 256]) + os.urandom(PACKET - 2) for i in range(n)]


def talk(browser: Browser, sent: list[bytes], clock: Clock, voice: vo.Voice) -> None:
    """Send packets 20 ms apart by the relay's clock, each after the last arrived."""
    for packet in sent:
        clock.now += 0.02
        heard = voice.heard
        browser.send(vo.BINARY, packet)
        until(lambda h=heard: voice.heard > h)


# --- the channel ---------------------------------------------------------------


def test_one_person_talks_at_a_time_and_the_other_is_told_who() -> None:
    clock = Clock()
    floor = vo.Floor(clock)
    floor.take("ALPHA")
    with pytest.raises(vo.RefusedError, match="ALPHA is talking"):
        floor.take("BRAVO")
    assert floor.passes("ALPHA", PACKET)
    assert not floor.passes("BRAVO", PACKET)
    assert floor.state("BRAVO")["who"] == "ALPHA"
    assert not floor.state("BRAVO")["mine"]
    assert floor.state("ALPHA")["mine"]


def test_a_turn_is_30_seconds_then_its_talker_waits() -> None:
    clock = Clock()
    floor = vo.Floor(clock)
    floor.take("ALPHA")
    for _ in range(int(vo.TURN_S / 0.02) - 1):
        clock.now += 0.02
        assert floor.passes("ALPHA", PACKET)
        assert floor.over() == ""
    clock.now += 0.1
    assert not floor.passes("ALPHA", PACKET)
    assert floor.over() == "time"
    floor.end("time")
    assert floor.state("ALPHA")["ended"] == vo.ENDED["time"]
    with pytest.raises(vo.RefusedError, match="Wait a moment"):
        floor.take("ALPHA")
    floor.take("BRAVO")
    floor.end()
    clock.now += vo.REST_S
    floor.take("ALPHA")


def test_a_talker_who_goes_quiet_frees_the_channel() -> None:
    clock = Clock()
    floor = vo.Floor(clock)
    floor.take("ALPHA")
    clock.now += vo.SILENT_S + 0.1
    assert floor.over() == "silent"
    # Letting go or going silent is not a turn that ran out: no wait after it.
    floor.end("silent")
    floor.take("ALPHA")


def test_no_talker_sends_listeners_much_more_than_24_kbit_s() -> None:
    clock = Clock()
    floor = vo.Floor(clock)
    floor.take("ALPHA")
    passed = 0
    # A page sending 400-byte packets every 10 ms: 320 kbit/s.
    for _ in range(1000):
        clock.now += 0.01
        passed += floor.passes("ALPHA", vo.PACKET_MAX) * vo.PACKET_MAX
    seconds = 10.0
    assert passed <= vo.BURST_BYTES + vo.RATE_BYTES_S * seconds
    assert vo.RATE_BYTES_S * 8 <= 40_000
    assert not floor.passes("ALPHA", vo.PACKET_MAX + 1)
    assert not floor.passes("ALPHA", 0)


# --- WebSocket framing ---------------------------------------------------------


def test_the_handshake_answer_is_the_one_in_rfc_6455() -> None:
    # RFC 6455, 1.3, gives this key and its answer.
    assert vo.accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="


def test_an_unmasked_frame_from_a_browser_is_refused() -> None:
    import io

    with pytest.raises(ConnectionError):
        vo.read_frame(io.BytesIO(bytes([0x82, 3]) + b"abc"))
    masked = bytes([0x82, 0x83]) + b"\x01\x02\x03\x04" + bytes([0x60, 0x60, 0x60])
    assert vo.read_frame(io.BytesIO(masked)) == (vo.BINARY, b"abc")
    long = bytes([0x82, 0x80 | 126]) + struct.pack("!H", 2000) + b"\0" * 4
    with pytest.raises(ConnectionError, match="too long"):
        vo.read_frame(io.BytesIO(long + b"\0" * 2000))


# --- two browsers through the relay --------------------------------------------


def test_two_browsers_hear_each_other_in_turn(
    port: int, clock: Clock, voice: vo.Voice
) -> None:
    alpha, bravo = Browser(port, "ALPHA"), Browser(port, "BRAVO")
    assert (alpha.status, bravo.status) == (101, 101)
    assert alpha.accept in alpha.head
    until(lambda: bravo.states and bravo.states[-1]["people"] == 2)

    alpha.ask("talk")
    until(lambda: alpha.states and alpha.states[-1]["mine"])
    assert bravo.states[-1]["who"] == "ALPHA"
    first_turn = packets(50, 0xA1)
    talk(alpha, first_turn, clock, voice)
    until(lambda: len(bravo.packets) == 50)
    assert bravo.packets == first_turn
    # Nobody hears their own voice back.
    assert alpha.packets == []

    # BRAVO cannot cut in; their packets go nowhere while ALPHA has the channel.
    bravo.ask("talk")
    until(lambda: bravo.refused)
    assert bravo.refused[-1] == "ALPHA is talking. Wait until they stop."
    talk(bravo, packets(1, 0xB0), clock, voice)

    alpha.ask("stop")
    until(lambda: bravo.states[-1]["who"] == "")
    bravo.ask("talk")
    until(lambda: bravo.states[-1]["mine"])
    assert alpha.states[-1]["who"] == "BRAVO"
    second_turn = packets(50, 0xB1)
    talk(bravo, second_turn, clock, voice)
    until(lambda: len(alpha.packets) == 50)
    assert alpha.packets == second_turn
    assert bravo.packets == first_turn
    alpha.close()
    bravo.close()


def test_the_relay_cuts_a_talker_off_after_30_seconds(
    port: int, clock: Clock, voice: vo.Voice
) -> None:
    alpha, bravo = Browser(port, "ALPHA"), Browser(port, "BRAVO")
    until(lambda: bravo.states and bravo.states[-1]["people"] == 2)
    alpha.ask("talk")
    until(lambda: alpha.states and alpha.states[-1]["mine"])
    sent = packets(int(vo.TURN_S / 0.02) + 100, 0xA2)
    talk(alpha, sent, clock, voice)
    until(lambda: len(bravo.packets) >= int(vo.TURN_S / 0.02) - 1)
    voice.tick()
    until(lambda: not alpha.states[-1]["mine"])
    assert alpha.states[-1]["ended"] == vo.ENDED["time"]
    time.sleep(0.2)
    # What came after the 30 seconds was never passed on.
    assert len(bravo.packets) <= int(vo.TURN_S / 0.02)
    assert bravo.packets == sent[: len(bravo.packets)]
    alpha.close()
    bravo.close()


def test_a_talker_who_leaves_frees_the_channel(port: int, clock: Clock) -> None:
    alpha, bravo = Browser(port, "ALPHA"), Browser(port, "BRAVO")
    until(lambda: bravo.states and bravo.states[-1]["people"] == 2)
    alpha.ask("talk")
    until(lambda: bravo.states[-1]["who"] == "ALPHA")
    alpha.close()
    until(lambda: bravo.states[-1]["who"] == "" and bravo.states[-1]["people"] == 1)
    bravo.close()


def test_a_listener_that_falls_behind_loses_old_packets_not_the_others(
    port: int, clock: Clock, voice: vo.Voice
) -> None:
    alpha, bravo = Browser(port, "ALPHA"), Browser(port, "BRAVO")
    charlie = Browser(port, "CHARLIE")
    until(lambda: charlie.states and charlie.states[-1]["people"] == 3)
    slow_peer = next(p for p in voice.peers if p.who == "CHARLIE")
    # CHARLIE's writer stops, as it would on a link that takes nothing.
    stuck = threading.Event()
    real_write = slow_peer.wfile.write
    slow_peer.wfile.write = lambda data: stuck.wait() or real_write(data)  # type: ignore[method-assign]
    alpha.ask("talk")
    until(lambda: bravo.states[-1]["who"] == "ALPHA")
    talk(alpha, packets(200, 0xA3), clock, voice)
    until(lambda: len(bravo.packets) == 200)
    assert len(slow_peer.out) <= vo.QUEUE_MAX + 2
    assert slow_peer.dropped > 0
    stuck.set()
    for b in (alpha, bravo, charlie):
        b.close()


# --- who may use it ------------------------------------------------------------


def test_a_page_elsewhere_cannot_use_a_signed_in_browser(port: int) -> None:
    assert Browser(port, "ALPHA", origin="https://elsewhere.example").status == 403
    assert Browser(port, "ALPHA", origin=f"http://{HOST}").status == 403
    assert Browser(port, "").status == 403
    assert Browser(port, "ALPHA;x").status == 403


def test_voice_over_a_slow_radio_is_refused(port: int, slow: set[str]) -> None:
    slow.add("10.77.0.99")
    far = Browser(port, "ALPHA", address="10.77.0.99")
    until(far.closed.is_set)
    assert far.refused == [vo.SLOW]


def test_a_link_that_becomes_slow_is_dropped(
    port: int, slow: set[str], voice: vo.Voice
) -> None:
    alpha = Browser(port, "ALPHA", address="10.77.0.60")
    until(lambda: alpha.states)
    slow.add("10.77.0.60")
    voice.tick()
    until(alpha.closed.is_set)
    assert alpha.refused == [vo.SLOW]
    assert voice.peers == []


def test_at_most_listen_max_people_and_the_next_is_told(port: int) -> None:
    people = [Browser(port, f"P{i}") for i in range(vo.LISTEN_MAX)]
    until(lambda: people[-1].states and people[-1].states[-1]["people"] == 10)
    late = Browser(port, "LATE")
    until(late.closed.is_set)
    assert late.refused == [vo.FULL]
    # The same person again, in a second tab, takes their own place.
    again = Browser(port, "P0")
    until(lambda: again.states and again.states[-1]["people"] == vo.LISTEN_MAX)
    until(people[0].closed.is_set)
    for b in [*people, again]:
        b.close()


def test_voice_is_off_until_the_administrator_turns_it_on(tmp_path: Path) -> None:
    (tmp_path / "node.json").write_text('{"role": "authority"}')
    voice = vo.Voice(tmp_path, lambda _a: True)
    voice.tick()
    assert not voice.on
    assert "Voice: off" in vo.card(tmp_path, "t")
    assert "Turn voice on" in vo.card(tmp_path, "t")
    vo.write(tmp_path, True)
    voice.tick()
    assert voice.on
    with pytest.raises(ValueError):
        vo.write(tmp_path, "yes")


def test_a_standby_node_has_no_voice(tmp_path: Path) -> None:
    (tmp_path / "node.json").write_text('{"role": "member"}')
    vo.write(tmp_path, True)
    voice = vo.Voice(tmp_path, lambda _a: True)
    voice.tick()
    assert not voice.on


def test_turning_voice_off_hangs_up_on_everyone(
    port: int, voice: vo.Voice, tmp_path: Path
) -> None:
    alpha = Browser(port, "ALPHA")
    until(lambda: alpha.states)
    alpha.ask("talk")
    until(lambda: alpha.states[-1]["mine"])
    vo.write(tmp_path, False)
    voice.tick()
    until(alpha.closed.is_set)
    assert voice.peers == []
    assert voice.floor.who == ""


def test_a_replacement_host_gets_the_switch() -> None:
    assert vo.FILE in ftx_replica.CONF_FILES


def test_voice_goes_behind_chat_and_ahead_of_maps() -> None:
    mark = first.PORTS[(first.TCP, vo.PUBLIC_PORT)]
    # 802.1d priority: chat is 5, maps are ordinary (0), Wi-Fi's video queue is 4-5.
    assert first.BACKGROUND < mark < first.URGENT
    assert mark - 256 == 4


def test_nothing_of_a_voice_is_kept(tmp_path: Path) -> None:
    source = (FTX / "ftx_voice.py").read_text("utf-8")
    for keeps in ("open(", ".write_bytes(", "write_text(", "sqlite", "recordings"):
        assert keeps not in source
