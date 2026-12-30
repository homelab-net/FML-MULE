"""How busy the LoRa channel is, and what the gateway cuts back first."""

from __future__ import annotations

import importlib.util
import sys
import time
from pathlib import Path
from types import ModuleType

import pytest

BENCH = Path(__file__).resolve().parents[1] / "bench"


def _load(name: str, file: str) -> ModuleType:
    sys.path.insert(0, str(BENCH))
    spec = importlib.util.spec_from_file_location(name, BENCH / file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


gw = _load("fml_lora_gw_load", "fml-lora-gw.py")
ll = gw.lora_load
SOON = gw.MULE_PIN_SOON_S


def _gateway(use: float = 0.0, now: float = 0.0) -> object:
    t = gw.Translator("own", frozenset({"All Chat Rooms"}), "tak", 60.0)
    t.pli_spacing_s = 12.0
    t.load.report(use, now)
    return t


def _marker(lat: float = 38.5, box: str = "980280") -> bytes:
    place = {"name": "mule-1", "here": True, "live": True, "at": time.time()}
    place |= {"point": [lat, -98.5, 1900.0], "phone": "Example", "dbm": -60}
    return gw.build_node_place(box, place, set())


def test_the_level_follows_the_average_and_does_not_flip() -> None:
    load = ll.Load()
    assert load.level(0.0) == ll.CALM  # nothing reported
    for use, want in ((16, ll.BUSY), (12, ll.BUSY), (26, ll.FULL), (21, ll.FULL)):
        load.reports = [(0.0, float(use))]
        assert load.level(0.0) == want
    load.reports = [(0.0, 19.0)]
    assert load.level(0.0) == ll.BUSY
    load.reports = [(0.0, 9.0)]
    assert load.level(0.0) == ll.CALM


def test_one_busy_minute_is_averaged_and_old_reports_are_dropped() -> None:
    load = ll.Load()
    for minute, use in enumerate((2, 2, 2, 2, 40)):
        load.report(use, 60.0 * minute)
    assert load.percent(240.0) == pytest.approx(9.6)
    assert load.percent(240.0 + ll.REPORT_S + 1) is None
    for wrong in (-1.0, 101.0, float("nan")):
        load.report(wrong, 300.0)
    assert load.percent(300.0) == pytest.approx(9.6)


def test_a_crowd_makes_it_busy_before_the_figure_does() -> None:
    assert ll.Load().level(0.0, ll.CROWD) == ll.CALM
    assert ll.Load().level(0.0, ll.CROWD + 1) == ll.BUSY


@pytest.mark.parametrize(("use", "every"), [(5, 60), (16, 120), (30, 240)])
def test_positions_slow_down_as_the_channel_fills(use: float, every: float) -> None:
    assert _gateway(use).pli_every(0.0) == every


def test_a_moving_mule_goes_short_when_busy_and_gets_its_marker_when_it_stops() -> None:
    t = _gateway(16)
    assert [p.kind for p in t.mule_pins([_marker()], 0.0)] == ["cot"]
    assert t.mule_pins([_marker(38.502)], SOON - 1) == []
    t.load.report(16, SOON)
    (short,) = t.mule_pins([_marker(38.502)], SOON)
    assert (short.kind, short.callsign) == ("pli", "TEAM mule-1")
    assert short.uid == "fml-mule-980280"
    # Stopped: the phones drop the short form after 10 minutes.
    assert t.mule_pins([_marker(38.502)], 2 * SOON - 1) == []
    (marker,) = t.mule_pins([_marker(38.502)], 2 * SOON)
    assert marker.kind == "cot"
    assert t.mule_pins([_marker(38.502)], 3 * SOON) == []


def test_a_full_channel_holds_pins_and_still_shows_a_moving_mule() -> None:
    t = _gateway(30)
    assert t.mule_pins([_marker()], 0.0) == []
    t.mule_pin_sent["fml-mule-980280"] = (0.0, 39.5, -98.5)
    t.load.report(30, 2 * SOON)
    moved = [_marker(38.502)]
    assert t.mule_pins(moved, SOON) == []
    assert [p.kind for p in t.mule_pins(moved, 2 * SOON)] == ["pli"]


def test_the_order_on_the_air() -> None:
    chat = gw.LoraOut("chat", "^all", "A", text="hi")
    person = gw.LoraOut("pli", "^all", "A", point=(1, 1, 0), uid="ANDROID-1")
    mule = gw.LoraOut("pli", "^all", "TEAM m", point=(1, 1, 0), uid="fml-mule-1")
    ranks = [gw.priority_of(out) for out in (chat, person, mule)]
    assert [*ranks, gw.PRIORITY_PIN] == sorted({*ranks, gw.PRIORITY_PIN}, reverse=True)


def test_the_short_form_is_labelled_and_reads_back() -> None:
    pytest.importorskip("meshtastic")
    from meshtastic.protobuf import atak_pb2

    mule = gw.LoraOut("pli", "^all", "TEAM m", point=(39.5, -98.5, 9), uid="fml-mule-1")
    body, _port = gw.encode(mule, "own")
    packet = atak_pb2.TAKPacket.FromString(body)
    assert packet.group.role == atak_pb2.MemberRole.HQ
    back = gw.read_takpacket(body)
    assert (back.callsign, back.uid) == ("TEAM m", "fml-mule-1")
    assert len(body) < 80


def test_a_mule_heard_on_lora_is_no_person_and_never_moves_one_on_the_server() -> None:
    t = _gateway()
    fake = gw.LoraIn("pli", "!0000000a", "TEAM m", uid="fml-mule-1", point=(1, 1, 0))
    assert isinstance(t.from_lora(fake, 1.0)[0], gw.Refused)
    assert t.radio_only(1.0) == 0
    t.own_endpoint = "10.0.0.1:4242:tcp"  # a node cut off shows it to its phones
    assert isinstance(t.from_lora(fake, 2.0)[0], gw.TakOut)


def test_only_this_nodes_own_radio_reports_the_channel() -> None:
    def packet(node: str, **metrics: float) -> dict:
        return {"fromId": node, "decoded": {"telemetry": {"deviceMetrics": metrics}}}

    assert gw.channel_use(packet("!me", channelUtilization=12.5), "!me") == 12.5
    assert gw.channel_use(packet("!me"), "!me") == 0.0
    assert gw.channel_use(packet("!other", channelUtilization=12.5), "!me") is None
    assert gw.channel_use({"fromId": "!me", "decoded": {}}, "!me") is None


# Someone who fills the channel (FINAL-SPRINT.md, part 1) -----------------------

ALPHA_RADIO, BRAVO_RADIO = "!0000a001", "!0000b002"


def _the_bench_iphone(s: object) -> None:
    """21 positions in 4 minutes from one iPhone (2026-12-30), and one a minute."""
    for i in range(21):
        s.note(ALPHA_RADIO, "ALPHA", True, 1000.0 + i * 12.0)
    for i in range(5):
        s.note(BRAVO_RADIO, "BRAVO", True, 1000.0 + i * 60.0)


def test_the_one_who_fills_the_channel_is_named_with_their_part() -> None:
    s = ll.Senders()
    _the_bench_iphone(s)
    now = 1000.0 + 240.0
    (alpha,) = s.filling(now, 45.0)
    assert (alpha.name, alpha.positions, alpha.minutes) == ("ALPHA", 21, 4)
    assert alpha.part == pytest.approx(45.0 * 21 / 26)
    assert alpha.part >= ll.SENDER_PART_AT
    # A phone at one a minute is not named, however busy others make the channel.
    assert [x.name for x in s.lately(now, 45.0)] == ["ALPHA", "BRAVO"]
    # With no figure from the radio, the count alone names them.
    (alpha,) = s.filling(now, None)
    assert alpha.name == "ALPHA" and alpha.part is None
    # Five minutes on, it is forgotten.
    assert s.filling(now + ll.SENDER_WINDOW_S + 13.0, 45.0) == []


def test_a_quiet_channel_names_nobody_and_made_up_radios_are_bounded() -> None:
    s = ll.Senders()
    _the_bench_iphone(s)
    assert s.filling(1240.0, 2.0) == []  # 21 positions, but the channel is free
    for i in range(ll.SENDERS_MAX + 10):
        s.note(f"!{i:08x}", "", False, 2000.0)
    assert len(s.heard) == ll.SENDERS_MAX and len(s.names) <= ll.SENDERS_MAX


def test_the_heard_list_names_them_but_not_another_mules_radio(
    tmp_path: Path,
) -> None:
    from types import SimpleNamespace as NS

    path = tmp_path / "heard.json"
    g = gw.Gateway(NS(uid="gw", room=["R"], lora_format="tak", pli_interval=60.0))
    g.a.heard = str(path)
    for i in range(21):
        m = gw.LoraIn("pli", ALPHA_RADIO, "ALPHA", point=(39.2, -98.4, 0.0))
        g.count_sender(m, 1000.0 + i * 12.0)
        relay = gw.LoraIn("pli", "!0000c003", f"P{i}", point=(39.2, -98.4, 0.0))
        g.count_sender(relay, 1000.0 + i * 12.0)
    g.tr.node_seen["!0000c003"] = ("P1", "p1", 1240.0, True)  # many people: a MULE
    g.tr.load.report(45.0, 1240.0)
    g.write_heard(now=1240.0, wall=1_800_000_000.0)
    import json

    rows = {r["node"]: r for r in json.loads(path.read_text())}
    assert "fills" not in rows["!0000c003"]
    assert rows[ALPHA_RADIO]["callsign"] == "ALPHA"
    assert rows[ALPHA_RADIO]["fills"] == {
        "packets": 21,
        "positions": 21,
        "minutes": 4,
        "part": 22,
    }
