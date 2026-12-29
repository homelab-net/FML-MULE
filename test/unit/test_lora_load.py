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
    place |= {"point": [lat, -104.5, 1900.0], "phone": "Pegleg", "dbm": -60}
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
    t.mule_pin_sent["fml-mule-980280"] = (0.0, 38.5, -104.5)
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

    mule = gw.LoraOut(
        "pli", "^all", "TEAM m", point=(38.5, -104.5, 9), uid="fml-mule-1"
    )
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
