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
import re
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
    port: int, clock: Clock, voice: vo.Voice, tmp_path: Path
) -> None:
    before = sorted((p, p.stat().st_mtime_ns) for p in tmp_path.rglob("*"))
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
    # Nothing of what was said is kept anywhere.
    assert sorted((p, p.stat().st_mtime_ns) for p in tmp_path.rglob("*")) == before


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


# --- ATAK: the Mumble server for the Vx plugin ----------------------------------


def test_mumbles_own_numbers_read_back_at_every_length() -> None:
    # voice_data.md: 7 bits in one byte, then 10xxxxxx, 110xxxxx, 1110xxxx, 11110000.
    for n, size in [(0, 1), (0x7F, 1), (0x80, 2), (0x3FFF, 2), (0x4000, 3)]:
        assert len(vo.varint(n)) == size
    for n in (0x1FFFFF, 0x200000, 0xFFFFFFF, 0x10000000, 0xFFFFFFFF):
        assert vo.read_varint(b"x" + vo.varint(n), 1) == (n, 1 + len(vo.varint(n)))
    assert vo.varint(0x80) == b"\x80\x80"


def test_a_browsers_packet_goes_to_mumble_as_old_clients_send_it() -> None:
    packet = vo.audio_out(6, b"opus", last=False)
    # Header: type 4, Opus, target 0; then the sequence, then the length.
    assert packet == bytes([0x80, 6, 4]) + b"opus"
    assert vo.audio_out(8, b"", last=True) == bytes([0x80, 8]) + b"\xa0\x00"
    # What the server sends carries who said it first.
    heard = bytes([0x80]) + vo.varint(7) + vo.varint(42) + vo.varint(4 | vo.LAST)
    assert vo.audio_in(heard + b"opus") == (7, b"opus", True)
    assert vo.audio_in(bytes([0x20, 0])) is None  # a ping, not speech


def test_protobuf_fields_read_back() -> None:
    data = vo.pb((1, 5), (3, "ALPHA"), (14, b"\x00\xff"), (1, 300))
    assert vo.pb_fields(data) == {1: [5, 300], 3: [b"ALPHA"], 14: [b"\x00\xff"]}
    mapped = bytes(10) + b"\xff\xff" + bytes([10, 77, 0, 5])
    assert vo.ipv4(mapped) == "10.77.0.5"
    assert vo.ipv4(bytes(16)) == ""


def test_the_mumble_server_records_nothing_and_listens_on_the_tak_host_alone(
    tmp_path: Path,
) -> None:
    settings = dict(
        line.split("=", 1)
        for line in vo.mumble_ini(tmp_path, "10.77.0.1", "pw").splitlines()
    )
    assert settings["allowRecording"] == "false"
    assert settings["host"] == "10.77.0.1"
    assert settings["serverpassword"] == "pw"
    assert settings["ice"] == ""
    assert settings["database"].startswith(str(tmp_path))
    assert int(settings["bandwidth"]) <= 48_000
    assert int(settings["users"]) == vo.LISTEN_MAX + 2


def test_the_vx_password_is_made_once_and_kept(tmp_path: Path) -> None:
    first = vo.mumble_password(tmp_path)
    assert re.fullmatch(r"[a-z2-9]{4}-[a-z2-9]{4}-[a-z2-9]{4}", first)
    assert vo.mumble_password(tmp_path) == first
    assert oct((tmp_path / "mumble-password").stat().st_mode & 0o777) == "0o600"


class FakeMumble:
    """Stands in for MumbleServer: what it was sent, and who is in it."""

    def __init__(self) -> None:
        """Nothing sent yet."""
        self.sent: list[tuple[bytes, bool]] = []
        self.kept = 0
        self.stopped = 0
        self.links = []
        self.state = Path()

    def keep(self, _voice: vo.Voice) -> None:
        """Pretend to run."""
        self.kept += 1

    def stop(self) -> None:
        """Pretend to stop."""
        self.stopped += 1

    def send(self, opus: bytes, last: bool = False) -> None:
        """Keep what a browser said."""
        self.sent.append((opus, last))

    def people(self) -> list[str]:
        """Say who is in Mumble."""
        return ["CHARLIE"]


def test_atak_voice_has_a_switch_of_its_own(tmp_path: Path) -> None:
    (tmp_path / "node.json").write_text('{"role": "authority"}')
    fake = FakeMumble()
    voice = vo.Voice(tmp_path, lambda _a: True, Clock(), fake)  # type: ignore[arg-type]
    vo.write(tmp_path, True)
    voice.tick()
    assert voice.on and fake.kept == 0
    vo.write(tmp_path, {"on": True, "atak": True})
    voice.tick()
    assert fake.kept == 1
    for bad in ({"on": False, "atak": True}, {"on": True}, {"on": 1, "atak": False}):
        with pytest.raises(ValueError):
            vo.write(tmp_path, bad)
    assert vo.atak_on(tmp_path)
    vo.write(tmp_path, False)
    voice.tick()
    assert not vo.atak_on(tmp_path) and fake.stopped


def test_someone_in_mumble_takes_the_channel_as_a_browser_does(
    port: int, clock: Clock, voice: vo.Voice
) -> None:
    fake = FakeMumble()
    voice.mumble = fake  # type: ignore[assignment]
    alpha, bravo = Browser(port, "ALPHA"), Browser(port, "BRAVO")
    until(lambda: bravo.states and bravo.states[-1]["people"] == 3)
    said = packets(10, 0xC1)
    for packet in said:
        clock.now += 0.02
        voice.from_mumble("CHARLIE", packet, last=False)
    until(lambda: len(alpha.packets) == 10 and len(bravo.packets) == 10)
    assert alpha.packets == said
    assert bravo.states[-1]["who"] == "CHARLIE"
    bravo.ask("talk")
    until(lambda: bravo.refused)
    assert bravo.refused[-1] == "CHARLIE is talking. Wait until they stop."
    voice.from_mumble("CHARLIE", b"", last=True)
    until(lambda: bravo.states[-1]["who"] == "")
    # Mumble hears a browser's turn, and that it ended.
    bravo.ask("talk")
    until(lambda: bravo.states[-1]["mine"])
    talk(bravo, packets(3, 0xB2), clock, voice)
    bravo.ask("stop")
    until(lambda: bravo.states[-1]["who"] == "")
    assert [len(p) for p, _ in fake.sent] == [PACKET] * 3 + [0]
    assert fake.sent[-1] == (b"", True)
    # Someone in Mumble cannot cut in on a browser either.
    bravo.ask("talk")
    until(lambda: bravo.states[-1]["mine"])
    voice.from_mumble("CHARLIE", packets(1, 0xC2)[0], last=False)
    time.sleep(0.2)
    assert len(alpha.packets) == 10 + 3  # CHARLIE's, then BRAVO's, and no more
    alpha.close()
    bravo.close()


def test_someone_in_mumble_is_cut_off_for_the_browsers_after_30_seconds(
    voice: vo.Voice, clock: Clock
) -> None:
    voice.mumble = FakeMumble()  # type: ignore[assignment]
    for _ in range(int(vo.TURN_S / 0.02) - 1):
        clock.now += 0.02
        voice.from_mumble("CHARLIE", b"x" * PACKET, last=False)
    assert voice.floor.who == "CHARLIE" and voice.passed == 0
    passed = voice.floor.tokens
    clock.now += 1
    voice.from_mumble("CHARLIE", b"x" * PACKET, last=False)
    assert voice.floor.tokens == passed  # not passed on
    voice.tick()
    assert voice.floor.who == ""
    voice.from_mumble("CHARLIE", b"x" * PACKET, last=False)
    assert voice.floor.who == ""  # resting


def test_the_mumble_server_starts_with_a_superuser_password_never_logged(
    tmp_path: Path,
) -> None:
    run, state = tmp_path / "run", tmp_path / "state"
    run.mkdir()
    state.mkdir()
    (tmp_path / "node.json").write_text(
        '{"role": "authority", "authority": "10.77.0.1"}'
    )
    calls: list[tuple[list[str], dict[str, object]]] = []

    class Process:
        def __init__(self, command: list[str], **kw: object) -> None:
            calls.append((command, kw))

        def communicate(self, data: bytes, timeout: float) -> None:
            calls[-1][1]["given"] = data

        def poll(self) -> None:
            return None

        def terminate(self) -> None:
            pass

        def wait(self, _s: float) -> int:
            return 0

    server = vo.MumbleServer(run, state, sys.executable, Process)
    voice = vo.Voice(tmp_path, lambda _a: True, Clock(), server)
    server.keep(voice)
    assert calls == []  # no certificate yet
    for name in ("mumble.pem", "mumble.key"):
        (run / name).write_text("synthetic")
    server.keep(voice)
    try:
        (setting, first), (running, _) = calls
        given = first["given"]
        assert isinstance(given, bytes)
        assert setting[-1] == "-readsupw" and len(given) >= 20
        assert running[1] == "-fg"
        ini = (run / "mumble-server.ini").read_text()
        assert "host=10.77.0.1\n" in ini
        assert given.decode() not in ini
        assert oct((run / "mumble-server.ini").stat().st_mode & 0o777) == "0o600"
        assert [x.name for x in server.links] == [vo.BRIDGE, vo.GUARD]
    finally:
        server.stop()


def test_the_setup_card_gives_atak_its_password_only_when_running(
    tmp_path: Path,
) -> None:
    (tmp_path / "node.json").write_text('{"authority": "10.77.0.1"}')
    vo.write(tmp_path, True)
    page = vo.card(tmp_path, "t", lambda: None)
    assert "Turn ATAK voice on" in page and "untested" in page
    vo.write(tmp_path, {"on": True, "atak": True})
    up = {"mumble": {"running": True, "password": "abcd-efgh-jkmn"}}
    page = vo.card(tmp_path, "t", lambda: up)
    assert "abcd-efgh-jkmn" in page and "10.77.0.1" in page and "64738" in page
    assert "Turn ATAK voice off" in page
    assert "not running" in vo.card(tmp_path, "t", lambda: None)
    vo.write(tmp_path, False)
    assert "ATAK" not in vo.card(tmp_path, "t", lambda: up)


def test_atak_voice_goes_behind_chat_too() -> None:
    for proto in (first.TCP, first.UDP):
        assert first.PORTS[(proto, vo.MUMBLE_PORT)] == first.VOICE


def test_nginx_gives_voice_the_sign_in_and_a_page_to_accept_the_certificate() -> None:
    conf = (FTX / "templates" / "nginx-ots.conf").read_text("utf-8")
    blocks = re.findall(r"location ([^{]+)\{([^}]*:8095[^}]*)\}", conf)
    assert {where.strip() for where, _ in blocks} == {"= /voice/state", "= /voice/talk"}
    for _where, block in blocks:
        # The name comes from OpenTAKServer, never from the browser.
        assert "auth_request /ftx-who;" in block
        assert "proxy_set_header X-FTX-Who $$ftx_who;" in block
        assert "X-Real-IP $$remote_addr" in block
    server = conf[conf.index(f"listen {vo.PUBLIC_PORT} ssl") :]
    server = server[: server.index("\n}\n")]
    assert 'proxy_set_header Connection "Upgrade";' in server
    assert "location = / {" in server and "return 200" in server


def test_a_mumble_server_that_will_not_start_is_tried_again_later(
    tmp_path: Path,
) -> None:
    run = tmp_path / "run"
    run.mkdir()
    for name in ("mumble.pem", "mumble.key"):
        (run / name).write_text("synthetic")
    tries: list[list[str]] = []

    def refuse(command: list[str], **_kw: object) -> None:
        tries.append(command)
        raise OSError("port in use")

    server = vo.MumbleServer(run, tmp_path, sys.executable, refuse)
    voice = vo.Voice(tmp_path, lambda _a: True, Clock(), server)
    server.keep(voice)  # no exception reaches the browsers' voice
    server.keep(voice)
    assert len(tries) == 1
    server.tried -= vo.MUMBLE_RETRY_S
    server.keep(voice)
    assert len(tries) == 2
