"""BB-121: the LoRa gateway stood still for three minutes, twice in one day.

The radio library here is the real one (meshtastic 2.7.11, ``.venv-lora``); the radio
behind it is ``Firmware``, a stand-in that answers the library as firmware 2.7.26 does,
by the lines of its source quoted in ``RadioThread`` (test/bench/fml-lora-gw.py).
SIMULATED: no radio, no serial line, no air. Without the client these tests are
skipped, not passed.
"""

from __future__ import annotations

import json
import random
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_fml_lora_gw import GW_UID, NODE, ROOM, gw

mesh_interface = pytest.importorskip("meshtastic.mesh_interface")
mesh_pb2 = pytest.importorskip("meshtastic.protobuf.mesh_pb2")
pytest.importorskip("pubsub")

from test_tak_alerts import ITAK_CANCEL, ITAK_RAISE  # noqa: E402

#: The firmware's send queue (MeshService.cpp: ``lastQueueStatus = {0, 0, 16, 0}``).
MAXLEN = 16
#: Any answer other than 0 is a refusal to the library (``if queueStatus.res``).
REFUSED = 32


class Firmware(mesh_interface.MeshInterface):
    """A radio that answers the library as firmware 2.7.26 does, with no air.

    - A packet it saw among its last 20 is ignored with no answer
      (PhoneAPI.cpp, ``wasSeenRecently``).
    - A packet is refused with ``free`` 0 when the queue is full, unless one of
      the radio's own of lower priority can be dropped for it; a packet relayed
      for another radio waits with ``tx_after`` and is never dropped
      (MeshPacketQueue::enqueue and replaceLowerPriorityPacket).
    - Only two answers wait for the library; a third pushes out the oldest
      (``MAX_RX_QUEUESTATUS_TOPHONE 2``, sendQueueStatusToPhone).
    - After reporting no room it says so by itself once there is some
      (MeshService::loop), and it answers a heartbeat (PhoneAPI.cpp).
    """

    def __init__(self, reader: bool = True) -> None:
        """Start empty; ``reader`` delivers answers on a thread, as a serial line."""
        super().__init__(noProto=False)
        self.isConnected.set()
        #: what waits for the air: (id, priority, relayed for another radio)
        self.tx: list[tuple[int, int, bool]] = []
        self.recent: list[int] = []
        self.answers: list[object] = []
        self.last_free = MAXLEN
        self.got: list[object] = []  # every packet it accepted
        self.ignored = 0
        self.lock = threading.RLock()
        self.running = reader
        if reader:
            threading.Thread(target=self._read, daemon=True).start()

    def free(self) -> int:
        """Return its free places."""
        return MAXLEN - len(self.tx)

    def _answer(self, res: int, pid: int) -> None:
        qs = mesh_pb2.QueueStatus(
            res=res, free=self.free(), maxlen=MAXLEN, mesh_packet_id=pid
        )
        if len(self.answers) >= 2:
            self.answers.pop(0)  # "discard oldest"
        self.answers.append(qs)
        self.last_free = qs.free

    def _seen(self, pid: int) -> bool:
        if pid in self.recent:
            return True
        self.recent = [*self.recent[-19:], pid]
        return False

    def _sendToRadioImpl(self, toRadio: object) -> None:
        with self.lock:
            if toRadio.HasField("heartbeat"):
                qs = mesh_pb2.QueueStatus(free=self.free(), maxlen=MAXLEN)
                self.answers.append(qs)
                return
            if not toRadio.HasField("packet"):
                return
            p = toRadio.packet
            if p.id and self._seen(p.id):
                self.ignored += 1
                return
            if len(self.tx) >= MAXLEN:
                own = [t for t in self.tx if not t[2] and t[1] < p.priority]
                if not own:
                    self._answer(REFUSED, p.id)
                    return
                self.tx.remove(own[-1])
            self.tx.append((p.id, p.priority, False))
            self.got.append(p)
            self._answer(0, p.id)

    def loop(self) -> None:
        """MeshService::loop: say there is room again, after saying there was none."""
        with self.lock:
            if self.last_free == 0 and self.free() != 0:
                self._answer(0, 0)

    def transmit(self, n: int = 1) -> None:
        """Put the first ``n`` packets on the air."""
        with self.lock:
            del self.tx[:n]
            self.loop()

    def fill(self, keep_free: int = 0) -> None:
        """Other radios' packets to relay, which the library is never told of."""
        with self.lock:
            while self.free() > keep_free:
                self.tx.append((0, 64, True))

    def deliver(self) -> None:
        """Give the library each answer, as its reader thread does."""
        while True:
            with self.lock:
                if not self.answers:
                    return
                qs = self.answers.pop(0)
            self._handleQueueStatusFromRadio(qs)

    def _read(self) -> None:
        while self.running:
            self.deliver()
            time.sleep(0.002)


def hand(iface: object, payload: bytes = b"x") -> threading.Thread:
    """Call sendData on a thread of its own; return the thread."""
    t = threading.Thread(
        target=iface.sendData,
        args=(payload,),
        kwargs={"destinationId": "^all", "portNum": 256},
        daemon=True,
    )
    t.start()
    return t


def settle(fw: Firmware) -> None:
    """Wait until the reader has given the library every answer."""
    deadline = time.monotonic() + 1
    while (fw.answers or fw.queueStatus is None) and time.monotonic() < deadline:
        time.sleep(0.005)
    time.sleep(0.02)


def a_full_radio(fw: Firmware) -> None:
    """Fill the radio so that it refuses a packet and cannot get on the air."""
    fw.fill()
    hand(fw, b"refused").join(1)
    settle(fw)
    assert fw.queueStatus.res == REFUSED and fw.queueStatus.free == 0


# The cause, shown on the library itself ---------------------------------------


def test_the_library_waits_for_as_long_as_the_radio_is_full() -> None:
    """The suspect named in the handoff, on the library itself."""
    fw = Firmware()
    a_full_radio(fw)
    stuck = hand(fw, b"next")
    stuck.join(1.5)
    assert stuck.is_alive(), "sendData() returned with no room in the radio"
    assert "time.sleep(0.5)" in "".join(_stack(stuck))
    fw.transmit(1)  # the radio says by itself that there is room again
    stuck.join(2)
    assert not stuck.is_alive()


def test_a_radio_that_stops_reading_holds_the_caller_in_pyserial() -> None:
    """The other suspect: the library's write to a USB line nobody reads."""
    stream_interface = pytest.importorskip("meshtastic.stream_interface")
    line = unread_line()

    class Line(stream_interface.StreamInterface):
        def __init__(self) -> None:
            self.stream = line  # the constructor asks for one, then clears it
            super().__init__(connectNow=False)
            self.stream = line
            self.isConnected.set()

    stuck = hand(Line())
    stuck.join(1.5)
    assert stuck.is_alive()
    assert "serialposix.py" in "".join(_stack(stuck))


def unread_line() -> object:
    """Open a serial port as the library does, on a line nobody reads."""
    import os
    import pty

    serial = pytest.importorskip("serial")
    far, near = pty.openpty()
    port = serial.Serial(os.ttyname(near), 115200, timeout=0.5, write_timeout=0)
    quiet = 0
    while quiet < 20:  # fill what the line can hold, until it takes nothing more
        try:
            os.write(port.fd, b"x" * 4096)
            quiet = 0
        except BlockingIOError:
            quiet += 1
            time.sleep(0.01)
    unread_line.keep = (far, near, port)  # the far end stays open, unread
    return port


def _stack(thread: threading.Thread) -> list[str]:
    import traceback

    return traceback.format_stack(sys._current_frames()[thread.ident])


# The gateway ------------------------------------------------------------------


def radio_gateway(
    monkeypatch: pytest.MonkeyPatch, fw: Firmware, **more: object
) -> object:
    """Open a gateway on ``fw`` the way the node opens its radio."""
    channel = NS(
        index=0,
        role=1,
        settings=NS(name="MULE-TEST", psk=bytes(32), module_settings=NS()),
    )
    fw.localNode = NS(channels=[channel], localConfig=NS(lora=NS(hop_limit=3)))
    fw.getMyNodeInfo = lambda: {"user": {"id": "!0000aaaa"}}
    fake = NS(SerialInterface=lambda _dev: fw)
    monkeypatch.setitem(sys.modules, "meshtastic.serial_interface", fake)
    args = NS(
        uid=GW_UID,
        room=[ROOM],
        lora_format="tak",
        pli_interval=60.0,
        dev="x",
        channel="MULE-TEST",
        allow_primary=True,
        relay_node_positions=False,
        node_name="mule-1",
        **more,
    )
    g = gw.Gateway(args)
    loop = NS(call_soon_threadsafe=lambda fn, *a: fn(*a))
    g.radio_up(loop, NS(put_nowait=lambda _m: None))
    return g


def test_the_gateway_never_waits_for_the_radio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Acknowledgements and the heartbeat had no guard (FINAL-SPRINT-HANDOFF.md)."""
    fw = Firmware()
    a_full_radio(fw)
    g = radio_gateway(monkeypatch, fw)
    g.nodes_ch, g.hb_key = 0, b"k" * 32
    monkeypatch.setattr(g, "own_epoch", lambda: 1)
    monkeypatch.setattr(g, "next_heartbeat_seq", lambda: 1)
    calls = [
        lambda: g.send_heartbeat("up"),
        lambda: g.to_radio(time.monotonic(), b"chat", leave=0, destinationId="^all"),
        lambda: g.send_held(time.monotonic()),
    ]
    for call in calls:
        t = threading.Thread(target=call, daemon=True)
        t.start()
        t.join(1)
        assert not t.is_alive(), "the event loop waited for the radio"


def test_a_stuck_radio_names_its_line_and_ends_the_gateway(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fw = Firmware()
    a_full_radio(fw)
    g = radio_gateway(monkeypatch, fw)
    clock = [1000.0]
    g.iface.clock = lambda: clock[0]
    ended: list[int] = []
    g.exit = ended.append
    g.iface.sendData(b"x", destinationId="^all", portNum=256)
    deadline = time.monotonic() + 2
    while g.iface.stuck_s(clock[0]) == 0 and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.6)  # into the library's wait
    capsys.readouterr()
    clock[0] += gw.RADIO_STUCK_S - 1
    g.check_radio(clock[0])
    assert ended == []
    clock[0] += 1
    g.check_radio(clock[0])
    assert ended == [gw.RADIO_STUCK_EXIT]
    said = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert said["ev"] == "radio stuck" and said["waited_s"] == gw.RADIO_STUCK_S
    where = " ".join(said["where"])
    assert "_sendToRadio" in where and "time.sleep(0.5)" in where
    fw.transmit(1)


def test_the_unit_restarts_a_stuck_gateway_in_about_45_seconds() -> None:
    unit = (
        Path(__file__).resolve().parents[2]
        / "os/ftx-2027-iec/templates/units/ftx-lora-gw.service"
    ).read_text()
    values = dict(
        line.split("=", 1) for line in unit.splitlines() if line[:1].isupper()
    )
    watchdog = float(values["WatchdogSec"].removesuffix("s"))
    restart = float(values["RestartSec"].removesuffix("s"))
    # A stuck radio, or a gateway that stands still: started again in about 45 s.
    assert gw.RADIO_STUCK_S + restart == watchdog + restart == 45
    assert float(values["TimeoutAbortSec"].removesuffix("s")) <= restart
    ping, dump = gw.watchdog_times({"WATCHDOG_USEC": str(int(watchdog * 1e6))})
    assert ping <= watchdog / 2 and dump is not None and dump < watchdog
    assert gw.watchdog_times({}) == (gw.WATCHDOG_PING_S, None)
    assert "--note-stop /var/lib/fml-ftx/gw/stopped.json" in values["ExecStopPost"]


@pytest.mark.parametrize(
    ("env", "why"),
    [
        ({"SERVICE_RESULT": "watchdog", "EXIT_CODE": "dumped"}, "watchdog"),
        ({"SERVICE_RESULT": "exit-code", "EXIT_CODE": "exited"}, None),
        ({"SERVICE_RESULT": "success", "EXIT_CODE": "exited"}, None),
    ],
)
def test_a_stop_is_recorded_only_when_the_gateway_stood_still(
    tmp_path: Path, env: dict[str, str], why: str | None
) -> None:
    path = tmp_path / "stopped.json"
    stuck = {"SERVICE_RESULT": "exit-code", "EXIT_CODE": "exited"}
    stuck["EXIT_STATUS"] = str(gw.RADIO_STUCK_EXIT)
    assert gw.note_stop(str(path), stuck, 1_800_000_000.0)["count"] == 1
    got = gw.note_stop(str(path), {**env, "EXIT_STATUS": "1"}, 1_800_000_100.0)
    record = json.loads(path.read_text())
    if why is None:
        assert got is None and record["at"] == 1_800_000_000
    else:
        assert record == {"at": 1_800_000_100, "why": gw.STOPS[why], "count": 2}


# 60 simulated minutes with a full radio --------------------------------------


class SimTime:
    """The time module, with some of its functions replaced."""

    def __init__(self, **replaced: object) -> None:
        """Keep the replacements."""
        self.__dict__.update(replaced)

    def __getattr__(self, name: str) -> object:
        """Everything else is the real module's."""
        return getattr(time, name)


class Stalled(Exception):
    """The library waited longer than the gateway allows a radio call."""


def test_an_hour_with_a_full_radio_never_stalls_and_answers_each_emergency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """60 simulated minutes, a quarter second at a time, on one thread.

    The radio's thread is run by hand after each step (``send_one``), and the
    library's 0.5 s naps advance the simulated clock instead of the real one, so
    a wait shows as simulated seconds. Other radios keep the radio's queue full:
    after each packet on the air, at most two places are free, and for 50 s in
    every 10 minutes nothing gets on the air at all. Someone on LoRa raises an
    emergency every three minutes and ends it a minute later, each heard twice,
    as LoRa repeats do. With the heartbeat on the old path, the first quiet
    spell stopped the gateway for its whole length.
    """
    rng = random.Random(121)  # noqa: S311 (a repeatable run, not a secret)
    now = [0.0]
    waited = [0.0]

    def nap(seconds: float) -> None:
        now[0] += seconds
        waited[0] += seconds
        if waited[0] >= gw.RADIO_STUCK_S:
            raise Stalled(f"{waited[0]:.1f} s waiting for a place in the radio")
        air(seconds)
        fw.deliver()

    aired = [0.0]

    def air(seconds: float) -> None:
        aired[0] += seconds
        while aired[0] >= 1.2:  # a LongFast packet, about 1 s on the air
            aired[0] -= 1.2
            if now[0] % 600.0 >= 550.0:
                continue  # the air is never clear: nothing goes
            fw.transmit(1)
            fw.fill(keep_free=rng.choice((0, 1, 2)))

    # The library's and the gateway's own references only: other threads keep
    # the real clock.
    monkeypatch.setattr(mesh_interface, "time", SimTime(sleep=nap))
    monkeypatch.setattr(gw, "time", SimTime(monotonic=lambda: now[0]))
    fw = Firmware(reader=False)
    g = radio_gateway(monkeypatch, fw)
    g.iface = gw.RadioThread(fw, clock=lambda: now[0], start=False)
    g.nodes_ch, g.hb_key = 0, b"k" * 32
    monkeypatch.setattr(g, "own_epoch", lambda: 1)
    fw.fill()
    worst = 0.0
    step = 0.25
    while now[0] < 3600.0:
        now[0] += step
        t = now[0]
        air(step)
        fw.deliver()
        if int(t / step) % 40 == 0:  # a chat every 10 s
            g.lora_send(gw.LoraOut("chat", "^all", "BRAVO", to=ROOM, text="c", uid="b"))
        if int(t / step) % 8 == 0:  # a position every 2 s, from many phones
            fix = (39.2, -98.4, 0.0)
            g.lora_send(gw.LoraOut("pli", "^all", "P", point=fix, uid=f"p{t}"))
        if int(t / step) % 240 == 0:
            g.send_heartbeat("up")
        phase = t % 180.0
        for at, xml in ((0.0, ITAK_RAISE), (60.0, ITAK_CANCEL)):
            if at <= phase < at + 2 * step:  # heard twice
                m = gw.LoraIn("cot", NODE, "ALPHA", cot=_with_time(xml, t))
                g.apply(g.tr.from_lora(m, t), "lora")
        g.send_held(t)
        while not g.iface.calls.empty():
            waited[0] = 0.0
            g.iface.send_one(*g.iface.calls.get_nowait())
            worst = max(worst, waited[0])
            fw.deliver()
    answers = [p.decoded.payload for p in fw.got if b"emergency" in p.decoded.payload]
    raised = sum(b"received your emergency" in a for a in answers)
    ended = sum(b"end of your emergency" in a for a in answers)
    assert (raised, ended) == (20, 20), [b"end" in a for a in answers]
    assert worst < gw.RADIO_STUCK_S
    assert g.stats["to_lora"] > 1000


def _with_time(xml: bytes, t: float) -> bytes:
    """Give each emergency of the hour its own raise time, kept by its cancel."""
    raise_at = int(t // 180.0) * 180
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(1_798_000_000 + raise_at))
    return xml.replace(b"2026-12-30T19:47:22Z", stamp.encode())


def test_the_gateway_records_when_its_radio_last_heard_another(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """B-41: what the status page reads to tell a deaf radio from a quiet one."""
    from pubsub import pub

    path = tmp_path / "radio-heard.json"
    fw = Firmware()
    g = radio_gateway(monkeypatch, fw, radio_heard=str(path))
    g.write_radio_heard()
    first = json.loads(path.read_text())
    assert first["heard_monotonic"] is None and first["opened_monotonic"] > 0
    own = {"fromId": "!0000aaaa", "decoded": {"portnum": "TELEMETRY_APP"}}
    pub.sendMessage("meshtastic.receive", packet=own, interface=fw)
    assert g.heard_any is None  # its own radio's reports are not hearing
    other = {"fromId": "!0000beef", "decoded": {"portnum": "NODEINFO_APP"}}
    pub.sendMessage("meshtastic.receive", packet=other, interface=fw)
    g.write_radio_heard()
    assert json.loads(path.read_text())["heard_monotonic"] == g.heard_any
    pub.unsubscribe(g.on_rx, "meshtastic.receive")
