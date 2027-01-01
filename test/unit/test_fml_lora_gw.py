"""Tests for test/bench/fml-lora-gw.py's translation rules.

The Translator is the gateway's decision logic with no radio and no socket, so
every rule the bench run could not show -- room scoping, direct messages both
ways, fail-closed recipients, echo suppression, the payload budget -- is pinned
here. The protobuf encode/decode needs the meshtastic client and is skipped where
it is absent (CI); the bench host runs it.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import importlib.util
import itertools
import json
import math
import random
import re
import socket
import sys
import time
import types
import xml.etree.ElementTree as ET
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

_TOOL = Path(__file__).resolve().parents[2] / "test" / "bench" / "fml-lora-gw.py"
_SPEC = importlib.util.spec_from_file_location("fml_lora_gw", _TOOL)
assert _SPEC is not None and _SPEC.loader is not None
gw = importlib.util.module_from_spec(_SPEC)
# dataclasses look their module up in sys.modules while the class is built.
sys.modules[_SPEC.name] = gw
_SPEC.loader.exec_module(gw)

ROOM = "FML-BENCH"
GW_UID = "fml-bench-gw"
IP_UID = "ip-eud-1"
NODE = "!22509c08"


def tr(fmt: str = "tak") -> object:
    return gw.Translator(GW_UID, frozenset({ROOM}), fmt, 60.0)


def chat_xml(sender: str, uid: str, room: str, chat_id: str, text: str) -> bytes:
    return gw.build_geochat(sender, uid, room, chat_id, text)


def pli_xml(callsign: str, uid: str) -> bytes:
    return gw.build_pli(callsign, uid, (1.0, 2.0, 3.0))


def only(actions: list) -> object:
    assert len(actions) == 1, actions
    return actions[0]


# --------------------------------------------------------------- TAK -> LoRa


def test_room_chat_is_broadcast_on_the_mesh() -> None:
    out = only(tr().from_tak(chat_xml("IP1", IP_UID, ROOM, ROOM, "hello"), 0))
    assert isinstance(out, gw.LoraOut)
    assert (out.kind, out.dest, out.callsign, out.to, out.text) == (
        "chat",
        "^all",
        "IP1",
        ROOM,
        "hello",
    )


def test_a_room_that_is_not_configured_is_not_put_on_the_air() -> None:
    xml = chat_xml("IP1", IP_UID, gw.ALL_CHAT, gw.ALL_CHAT, "live room traffic")
    assert isinstance(only(tr().from_tak(xml, 0)), gw.Refused)


def test_ip_direct_message_to_a_lora_eud_goes_to_that_node_only() -> None:
    t = tr()
    t.from_lora(gw.LoraIn("chat", NODE, "LORA1", to=ROOM, text="hi"))
    mesh_uid = t.mesh_uid(NODE, "LORA1")
    xml = chat_xml("IP1", IP_UID, "LORA1", mesh_uid, "just you")
    out = only(t.from_tak(xml, 0))
    assert isinstance(out, gw.LoraOut)
    assert out.dest == NODE
    assert out.to == "LORA1"
    assert out.text == "just you"


def test_eight_euds_behind_one_mule_stay_distinct_and_addressable() -> None:
    """Up to eight EUDs share one MULE's radio; DMs must reach the right one."""
    t = tr()
    for n in range(8):
        t.from_lora(gw.LoraIn("chat", NODE, f"TEAM{n}", to=ROOM, text="up"))
    uids = {t.mesh_uid(NODE, f"TEAM{n}") for n in range(8)}
    assert len(uids) == 8
    xml = chat_xml("IP1", IP_UID, "TEAM5", t.mesh_uid(NODE, "TEAM5"), "for five")
    out = only(t.from_tak(xml, 0))
    assert isinstance(out, gw.LoraOut)
    assert (out.dest, out.to) == (NODE, "TEAM5")


def test_direct_message_between_ip_euds_is_not_for_the_mesh() -> None:
    xml = chat_xml("IP1", IP_UID, "IP2", "ip-eud-2", "private")
    assert isinstance(only(tr().from_tak(xml, 0)), gw.Refused)


def test_echo_of_the_gateways_own_chat_is_dropped() -> None:
    t = tr()
    xml = chat_xml("LORA1", t.mesh_uid(NODE, "LORA1"), ROOM, ROOM, "loop?")
    assert t.from_tak(xml, 0) == []


def test_echo_of_the_gateways_own_sa_is_dropped() -> None:
    assert tr().from_tak(pli_xml("FML-GW", GW_UID), 0) == []


def test_pli_is_rate_limited_per_uid() -> None:
    t = tr()
    assert isinstance(only(t.from_tak(pli_xml("IP1", IP_UID), 100.0)), gw.LoraOut)
    assert t.from_tak(pli_xml("IP1", IP_UID), 130.0) == []
    assert isinstance(only(t.from_tak(pli_xml("IP1", IP_UID), 161.0)), gw.LoraOut)


def test_pli_without_a_point_is_refused_not_fatal() -> None:
    ev = ET.fromstring(pli_xml("IP1", IP_UID))  # noqa: S314 (own test fixture)
    ev.remove(ev.find("point"))
    assert isinstance(only(tr().from_tak(ET.tostring(ev), 0)), gw.Refused)


def test_oversize_message_is_refused_not_truncated() -> None:
    xml = chat_xml("IP1", IP_UID, ROOM, ROOM, "x" * 300)
    out, _notice = tr().from_tak(xml, 0)
    assert isinstance(out, gw.Refused)
    assert "231" in out.reason


def test_malformed_cot_is_refused() -> None:
    assert isinstance(only(tr().from_tak(b"<event><detail>", 0)), gw.Refused)


def test_text_mode_sends_room_chat_as_plain_text_and_skips_pli() -> None:
    t = tr("text")
    out = only(t.from_tak(chat_xml("IP1", IP_UID, ROOM, ROOM, "hi app"), 0))
    assert isinstance(out, gw.LoraOut)
    assert out.kind == "text"
    assert t.from_tak(pli_xml("IP1", IP_UID), 0) == []


# --------------------------------------------------------------- LoRa -> TAK


def _parsed(action: object) -> ET.Element:
    assert isinstance(action, gw.TakOut)
    return ET.fromstring(action.xml)  # noqa: S314 (built by the module under test)


def test_lora_room_chat_reaches_the_relayed_room() -> None:
    ev = _parsed(only(tr().from_lora(gw.LoraIn("chat", NODE, "LORA1", ROOM, "hi"))))
    chat = ev.find("detail/__chat")
    assert chat.get("chatroom") == ROOM
    assert chat.get("id") == ROOM
    assert chat.get("senderCallsign") == "LORA1"
    assert ev.find("detail/remarks").text == "hi"


def test_lora_chat_to_all_chat_rooms_is_refused() -> None:
    m = gw.LoraIn("chat", NODE, "LORA1", gw.ALL_CHAT, "to everyone")
    assert isinstance(only(tr().from_lora(m)), gw.Refused)


def test_lora_direct_message_to_an_unknown_recipient_is_refused() -> None:
    """CONOPS 23: never widened to a room or to everyone."""
    m = gw.LoraIn("chat", NODE, "LORA1", "NOBODY", "secret")
    out = only(tr().from_lora(m))
    assert isinstance(out, gw.Refused)
    assert "unresolved" in out.reason


def test_lora_direct_message_to_a_known_ip_eud_by_callsign() -> None:
    t = tr()
    t.from_tak(pli_xml("IP1", IP_UID), 0)  # learn IP1 -> ip-eud-1
    ev = _parsed(only(t.from_lora(gw.LoraIn("chat", NODE, "LORA1", "IP1", "dm"))))
    chat = ev.find("detail/__chat")
    assert chat.get("id") == IP_UID
    assert chat.get("chatroom") == "IP1"
    assert ev.find("detail/marti/dest").get("callsign") == "IP1"


def test_lora_pli_becomes_a_tak_position_under_a_mesh_uid() -> None:
    t = tr()
    ev = _parsed(only(t.from_lora(gw.LoraIn("pli", NODE, "LORA1", point=(1, 2, 3)))))
    assert ev.get("uid") == t.mesh_uid(NODE, "LORA1")
    assert ev.find("detail/contact").get("callsign") == "LORA1"


def test_lora_plain_text_lands_in_the_relayed_room() -> None:
    ev = _parsed(
        only(tr().from_lora(gw.LoraIn("text", NODE, "Meshtastic 9c08", text="app")))
    )
    assert ev.find("detail/__chat").get("id") == ROOM


# --------------------------------------------------------------- wire format


def test_encode_decode_round_trip() -> None:
    pytest.importorskip("meshtastic")
    payload, _port = gw.encode(gw.LoraOut("chat", "^all", "IP1", ROOM, "hi"), GW_UID)
    assert len(payload) <= gw.USABLE_BYTES
    packet = {
        "decoded": {"portnum": "ATAK_PLUGIN", "payload": payload},
        "channel": 3,
        "fromId": NODE,
    }
    m = gw.decode(packet, 3, "!172ab0c8")
    assert (m.kind, m.callsign, m.to, m.text) == ("chat", "IP1", ROOM, "hi")
    assert gw.decode({**packet, "channel": 0}, 3, "!172ab0c8") is None
    stray_dm = {**packet, "channel": 0, "pkiEncrypted": True, "toId": "!someone"}
    assert gw.decode(stray_dm, 3, "!172ab0c8") is None


def test_a_sender_the_radio_does_not_know_yet_keeps_its_own_id() -> None:
    """A swapped-in radio has an empty node list, so the library gives no fromId.

    Bench, 2026-12-28: a remote radio's position reached TAK as "MESHTASTIC-".
    """
    position = {"latitudeI": 388_000_000, "longitudeI": -1_048_000_000}
    unknown = {
        "from": 0x22509C08,
        "fromId": None,
        "channel": 0,
        "decoded": {"portnum": "POSITION_APP", "position": position},
    }
    m = gw.decode(gw.with_sender(unknown), 0, "!926b5c1d", node_positions=True)
    assert m is not None
    assert m.node == "!22509c08"
    assert gw.node_uid(m.node) == "MESHTASTIC-22509C08"
    assert unknown["fromId"] is None  # the library's packet is left as it was


def test_a_known_sender_and_a_packet_without_a_number_are_left_alone() -> None:
    known = {"from": 1, "fromId": NODE}
    assert gw.with_sender(known) == known
    for odd in ({}, {"from": None}, {"from": True}, {"from": -1}, {"from": 1 << 32}):
        assert gw.with_sender(odd) == odd


def test_a_heartbeat_from_a_host_radio_not_known_yet_counts() -> None:
    """Otherwise a standby is deaf to the host after either radio is swapped."""
    key = gw.heartbeat_key(b"k" * 32)
    raw = gw.heartbeat_payload(21, "up", key, "!926b5c1d", 5)
    packet = {
        "from": 0x926B5C1D,
        "fromId": None,
        "channel": 1,
        "decoded": {"portnum": "PRIVATE_APP", "payload": raw},
    }
    assert gw.read_heartbeat(packet, 1, key, {}) is None
    heard = gw.read_heartbeat(gw.with_sender(packet), 1, key, {})
    assert heard is not None
    assert heard["from"] == "!926b5c1d"


def test_an_iphones_chat_over_its_own_radio_keeps_its_sender_and_text() -> None:
    """The shape a real iPhone sent (iTAK, bench 2026-12-28), its ids replaced.

    It is the chat event's own uid, not the sender's, then the messageId: 133
    bytes, where a uid may have 120, so every such chat was refused.
    """
    pytest.importorskip("meshtastic")
    from meshtastic.protobuf import atak_pb2

    uid = "0A1B2C3D-0000-0000-0000-0123456789AB"
    room, mid = "All Chat Rooms", "0B1C2D3E-1111-2222-3333-444455556666"
    t = atak_pb2.TAKPacket()
    t.contact.callsign = "IPHONE"
    t.contact.device_callsign = f"GeoChat.{uid}.{room}.{mid}|{mid}"
    t.chat.message, t.chat.to = "remote 3", room
    assert len(t.contact.device_callsign) == 133
    m = gw.read_takpacket(t.SerializeToString())
    assert m is not None
    assert (m.kind, m.uid, m.message_id) == ("chat", uid, mid)
    assert (m.text, m.to) == ("remote 3", room)


@pytest.mark.parametrize(
    ("carried", "uid"),
    [
        ("ANDROID-0123", "ANDROID-0123"),
        ("GeoChat.ANDROID-0123.Red.7", "ANDROID-0123"),
        ("GeoChat.", ""),
        ("GeoChat", "GeoChat"),
        ("GeoChat..Red.7", ""),
        ("GeoChat.bad uid.Red.7", ""),
    ],
)
def test_the_sender_is_read_out_of_a_chat_events_uid(carried: str, uid: str) -> None:
    assert gw.carried_uid(carried) == uid


def test_a_uid_field_longer_than_a_packet_is_refused() -> None:
    raw = b"u" * (gw.UID_AND_MESSAGE_ID_MAX + 1)
    contact = b"\x12" + bytes([len(raw) & 0x7F | 0x80, len(raw) >> 7]) + raw
    packet = b"\x12" + bytes([len(contact) & 0x7F | 0x80, len(contact) >> 7]) + contact
    with pytest.raises(gw.WireError, match="longer than"):
        gw.read_takpacket(packet)


def test_measured_framing_bound_holds_at_the_budget_edge() -> None:
    """The 12-byte TAK framing constant is an upper bound for any fitting body."""
    pytest.importorskip("meshtastic")
    sender, to = "C" * 20, "D" * 36
    body_len = gw.USABLE_BYTES - gw.TAK_FRAMING_BYTES - len(sender) - len(to)
    out = gw.LoraOut("chat", "^all", sender, to, "z" * body_len)
    payload, _ = gw.encode(out, GW_UID)
    assert len(payload) <= gw.USABLE_BYTES


def test_radio_listener_survives_garbage_collection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pypubsub holds weak references; the receive callback must stay alive."""
    pytest.importorskip("pubsub")
    import gc
    import types
    from types import SimpleNamespace as NS

    from pubsub import pub

    channel = NS(
        index=3,
        role=2,
        settings=NS(
            name="MULE-TEST", psk=bytes(32), module_settings=NS(position_precision=32)
        ),
    )
    node = NS(channels=[channel], localConfig=NS(lora=NS(hop_limit=0)))

    class FakeIface:
        localNode = node
        nodes: dict = {}  # noqa: RUF012 (a fake's class attribute)

        def __init__(self, dev: str) -> None:
            self.dev = dev

        def getMyNodeInfo(self) -> dict:
            return {"user": {"id": "!172ab0c8"}}

    fake = types.ModuleType("meshtastic.serial_interface")
    fake.SerialInterface = FakeIface
    monkeypatch.setitem(sys.modules, "meshtastic.serial_interface", fake)
    if "meshtastic" not in sys.modules:
        monkeypatch.setitem(sys.modules, "meshtastic", types.ModuleType("meshtastic"))
    got: list = []
    inbox = NS(put_nowait=got.append)
    loop = NS(call_soon_threadsafe=lambda fn, item: fn(item))
    args = NS(
        uid=GW_UID,
        room=[ROOM],
        lora_format="text",
        pli_interval=60.0,
        dev="x",
        channel="MULE-TEST",
        allow_primary=False,
        relay_node_positions=False,
    )
    g = gw.Gateway(args)
    g.radio_up(loop, inbox)
    gc.collect()
    packet = {
        "decoded": {"portnum": "TEXT_MESSAGE_APP", "text": "hi"},
        "channel": 3,
        "fromId": NODE,
    }
    pub.sendMessage("meshtastic.receive", packet=packet, interface=FakeIface("x"))
    # A radio on Meshtastic 2.8 is noted, on this channel only (B-19).
    for port, channel, frm in (
        ("ATAK_PLUGIN_V2", 3, "!0000beef"),
        (78, 3, "!0000cafe"),
        (78, 0, "!0000dead"),
    ):
        newer = {"decoded": {"portnum": port}, "channel": channel, "fromId": frm}
        pub.sendMessage("meshtastic.receive", packet=newer, interface=FakeIface("x"))
    # A sender the radio has not heard introduce itself still has its id.
    stranger = {**packet, "from": 0x22509C08, "fromId": None}
    pub.sendMessage("meshtastic.receive", packet=stranger, interface=FakeIface("x"))
    pub.unsubscribe(g.on_rx, "meshtastic.receive")
    assert [(m.node, m.text) for m in got] == [(NODE, "hi"), ("!22509c08", "hi")]
    assert set(g.newer) == {"!0000beef", "!0000cafe"}


def test_the_same_chat_arriving_on_several_sessions_is_relayed_once() -> None:
    """Every proxy session receives room chat; the radio must carry it once."""
    t = tr()
    xml = chat_xml("IP1", IP_UID, ROOM, ROOM, "once")
    assert isinstance(only(t.from_tak(xml, 0)), gw.LoraOut)
    assert t.from_tak(xml, 0) == []


def test_lora_traffic_names_the_remote_euds_own_session() -> None:
    t = tr()
    out = only(t.from_lora(gw.LoraIn("chat", NODE, "LORA1", to=ROOM, text="x")))
    assert isinstance(out, gw.TakOut)
    assert out.via == t.mesh_uid(NODE, "LORA1")
    assert out.callsign == "LORA1"


def test_field_default_relays_all_chat_rooms_both_ways() -> None:
    """The owner's field policy: All Chat Rooms rides LoRa."""
    t = gw.Translator(GW_UID, frozenset({gw.ALL_CHAT}), "tak", 60.0)
    xml = chat_xml("IP1", IP_UID, gw.ALL_CHAT, gw.ALL_CHAT, "team")
    out = only(t.from_tak(xml, 0))
    assert isinstance(out, gw.LoraOut)
    assert (out.dest, out.to) == ("^all", gw.ALL_CHAT)
    m = gw.LoraIn("chat", NODE, "LORA1", gw.ALL_CHAT, "back")
    ev = _parsed(only(t.from_lora(m)))
    assert ev.find("detail/__chat").get("id") == gw.ALL_CHAT


def test_callsigns_that_sanitise_alike_get_distinct_uids() -> None:
    t = tr()
    assert t.mesh_uid(NODE, "A B") != t.mesh_uid(NODE, "A_B")
    long_a, long_b = "X" * 40 + "1", "X" * 40 + "2"
    assert t.mesh_uid(NODE, long_a) != t.mesh_uid(NODE, long_b)


# --------------------------------------------------------------- real uids


def test_ip_side_uid_is_carried_onto_the_air() -> None:
    out = only(tr().from_tak(pli_xml("IP1", IP_UID), 0))
    assert isinstance(out, gw.LoraOut)
    assert out.uid == IP_UID
    chat = only(tr().from_tak(chat_xml("IP1", IP_UID, ROOM, ROOM, "hi"), 0))
    assert chat.uid == IP_UID


def test_remote_euds_keep_their_own_uid_on_this_side() -> None:
    """One identity across bearers: no duplicate contacts, replies by real uid."""
    t = tr()
    m = gw.LoraIn("chat", NODE, "LORA1", to=ROOM, text="hi", uid="ANDROID-abc123")
    out = only(t.from_lora(m))
    assert out.via == "ANDROID-abc123"
    ev = _parsed(out)
    assert ev.find("detail/__chat/chatgrp").get("uid0") == "ANDROID-abc123"
    dm = chat_xml("IP1", IP_UID, "LORA1", "ANDROID-abc123", "back to you")
    back = only(t.from_tak(dm, 0))
    assert (back.dest, back.to) == (NODE, "LORA1")


def test_a_remote_claim_on_a_local_clients_uid_is_refused() -> None:
    t = tr()
    now = gw.SEEN_MESSAGE_TTL_S + 1  # nothing of theirs was on LoRa lately
    t._know(IP_UID, "IP1", ET.Element("event", {"time": "x"}), now)
    m = gw.LoraIn("chat", NODE, "LORA1", to=ROOM, text="spoof", uid=IP_UID)
    out = only(t.from_lora(m, now=now + 1))
    assert out.via == t.mesh_uid(NODE, "LORA1")


def test_a_malformed_carried_uid_falls_back_to_a_minted_one() -> None:
    t = tr()
    m = gw.LoraIn("chat", NODE, "LORA1", to=ROOM, text="x", uid="bad uid<>")
    assert only(t.from_lora(m)).via == t.mesh_uid(NODE, "LORA1")


def test_the_echo_of_a_relayed_real_uid_is_dropped() -> None:
    t = tr()
    t.from_lora(gw.LoraIn("pli", NODE, "LORA1", point=(1, 2, 3), uid="ANDROID-x"))
    assert t.from_tak(pli_xml("LORA1", "ANDROID-x"), 0) == []


def test_a_carried_uid_shrinks_the_chat_budget() -> None:
    t = tr()
    text = "y" * 150
    assert isinstance(only(t._lora_chat("^all", "IP1", ROOM, text)), gw.LoraOut)
    long_uid = "S-1-5-21-" + "1" * 60
    out = t._lora_chat("^all", "IP1", ROOM, text, long_uid)[0]
    assert isinstance(out, gw.Refused)


def test_uid_round_trips_through_the_protobuf() -> None:
    pytest.importorskip("meshtastic")
    out = gw.LoraOut("chat", "^all", "IP1", ROOM, "hi", uid=IP_UID)
    payload, _port = gw.encode(out, GW_UID)
    packet = {
        "decoded": {"portnum": "ATAK_PLUGIN", "payload": payload},
        "channel": 3,
        "fromId": NODE,
    }
    assert gw.decode(packet, 3, "!172ab0c8").uid == IP_UID


# --------------------------------------------------------------- upstream TAKPackets

_DATA = Path(__file__).resolve().parent / "data"
_GOLDEN = {
    p["name"]: p
    for p in json.loads((_DATA / "upstream_takpackets.json").read_text("utf-8"))[
        "packets"
    ]
}
_COMPRESSED = {
    v["text"]: bytes.fromhex(v["hex"])
    for v in json.loads((_DATA / "unishox2_vectors.json").read_text("utf-8"))["vectors"]
}


def _v(n: int) -> bytes:
    out = b""
    while True:
        b, n = n & 0x7F, n >> 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def _f(num: int, data: bytes | int) -> bytes:
    """One protobuf field: an int as a varint, bytes as length-delimited."""
    if isinstance(data, int):
        return _v(num << 3) + _v(data)
    return _v(num << 3 | 2) + _v(len(data)) + data


def _contact(callsign: bytes, uid: bytes = b"") -> bytes:
    return _f(2, _f(1, callsign) + (_f(2, uid) if uid else b""))


def _rx(payload: bytes) -> object:
    packet = {
        "decoded": {"portnum": "ATAK_PLUGIN", "payload": payload},
        "channel": 3,
        "fromId": NODE,
    }
    return gw.decode(packet, 3, "!172ab0c8")


def test_upstream_golden_packets_decode_to_their_sender() -> None:
    for name, p in _GOLDEN.items():
        m = _rx(bytes.fromhex(p["payload_hex"]))
        e = p["expect"]
        assert m is not None, name
        assert (m.kind, m.callsign, m.uid) == (e["kind"], e["callsign"], e["uid"]), name
        if m.kind == "chat":
            assert (m.text, m.to) == (e["text"], e["to"]), name
        else:
            assert m.point == pytest.approx((e["lat"], e["lon"], e["alt"])), name


def test_the_gateways_own_plain_format_still_decodes_without_meshtastic() -> None:
    chat = _f(6, _f(1, b"hi") + _f(2, ROOM.encode()))
    m = _rx(_contact(b"IP1", IP_UID.encode()) + chat)
    got = (m.kind, m.callsign, m.uid, m.to, m.text)
    assert got == ("chat", "IP1", IP_UID, ROOM, "hi")


def test_the_apple_app_s_carried_message_id_is_split_from_the_uid() -> None:
    """Meshtastic-Apple sends "<uid>|<messageId>" in Contact.device_callsign."""
    chat = _f(6, _f(1, b"hi") + _f(2, ROOM.encode()))
    sent = f"{IP_UID}{gw.SMUGGLE_SEPARATOR}msg-456".encode()
    m = _rx(_contact(b"IP1", sent) + chat)
    assert (m.uid, m.message_id, m.text) == (IP_UID, "msg-456", "hi")
    # Its positions carry the bare uid: chat and position are one identity.
    assert _rx(_contact(b"IP1", IP_UID.encode()) + _pli(38.05, -98.15)).uid == IP_UID
    # Anything after the separator that is not an id is dropped, not kept.
    odd = f"{IP_UID}{gw.SMUGGLE_SEPARATOR}not an id!".encode()
    assert (
        _rx(_contact(b"IP1", odd) + chat).uid,
        _rx(_contact(b"IP1", odd) + chat).message_id,
    ) == (IP_UID, "")
    assert _rx(_contact(b"IP1", IP_UID.encode()) + chat).message_id == ""


def test_a_lora_chat_keeps_the_message_id_it_was_sent_with() -> None:
    t = tr()
    m = gw.LoraIn(
        "chat", NODE, "LORA1", to=ROOM, text="x", uid=IP_UID, message_id="m-1"
    )
    chat = _parsed(only(t.from_lora(m))).find("detail/__chat")
    assert chat.get("messageId") == "m-1"
    assert chat.find("chatgrp").get("uid0") == IP_UID
    # The same chat heard again is the same event to ATAK, which drops it.
    again = _parsed(only(tr().from_lora(m)))
    assert again.get("uid") == _parsed(only(tr().from_lora(m))).get("uid")
    # With no carried id each relay mints its own.
    bare = gw.LoraIn("chat", NODE, "LORA1", to=ROOM, text="x", uid=IP_UID)
    first, second = (_parsed(only(tr().from_lora(bare))) for _ in range(2))
    assert first.find("detail/__chat").get("messageId") != second.find(
        "detail/__chat"
    ).get("messageId")


def test_two_senders_reusing_a_message_id_are_both_relayed() -> None:
    """A messageId is the sender's to choose; it never silences someone else."""
    t = tr()
    a = gw.build_geochat("IP1", IP_UID, ROOM, ROOM, "from one", "same-id")
    b = gw.build_geochat("IP2", "ip-eud-2", ROOM, ROOM, "from two", "same-id")
    assert isinstance(only(t.from_tak(a, 0)), gw.LoraOut)
    assert isinstance(only(t.from_tak(b, 0)), gw.LoraOut)
    assert t.from_tak(a, 0) == []  # the first sender's repeat is still dropped


def test_a_plain_string_that_is_not_utf8_is_refused() -> None:
    assert _rx(_contact(b"\xff\xfe") + _f(6, _f(1, b"x") + _f(2, b"R"))) is None


def test_a_compressed_callsign_over_the_upstream_limit_is_refused() -> None:
    chat = _f(6, _f(1, _COMPRESSED["a"]))
    assert _rx(_f(1, 1) + _contact(_COMPRESSED["a" * 300]) + chat) is None


def test_a_callsign_with_control_characters_is_refused() -> None:
    assert _rx(_contact(b"EVIL\x1b[2J") + _f(6, _f(1, b"x") + _f(2, b"R"))) is None


def test_the_last_member_of_the_payload_oneof_wins() -> None:
    lat, lon = (1).to_bytes(4, "little"), (2).to_bytes(4, "little")
    pli = _f(5, b"\x0d" + lat + b"\x15" + lon)
    chat = _f(6, _f(1, b"later") + _f(2, ROOM.encode()))
    assert _rx(_contact(b"C") + pli + chat).kind == "chat"
    assert _rx(_contact(b"C") + chat + pli).kind == "pli"


def test_a_pli_outside_the_globe_is_refused() -> None:
    lat = (95 * 10**7).to_bytes(4, "little", signed=True)
    pli = _f(5, b"\x0d" + lat + b"\x15" + (0).to_bytes(4, "little"))
    assert _rx(_contact(b"C") + pli) is None


def test_random_payloads_never_raise_out_of_decode() -> None:
    rng = random.Random(20261023)  # noqa: S311 (seeded test input, not crypto)
    for _ in range(3000):
        payload = bytes(rng.getrandbits(8) for _ in range(rng.randint(0, 231)))
        m = _rx(payload)
        assert m is None or m.kind in ("chat", "pli")


def test_the_wire_reader_uses_the_upstream_field_numbers() -> None:
    pytest.importorskip("meshtastic")
    from meshtastic.protobuf import atak_pb2

    def num(msg: object, name: str) -> int:
        return msg.DESCRIPTOR.fields_by_name[name].number

    t, c, g, p = atak_pb2.TAKPacket, atak_pb2.Contact, atak_pb2.GeoChat, atak_pb2.PLI
    top = ("is_compressed", "contact", "pli", "chat", "detail")
    assert [num(t, n) for n in top] == [1, 2, 5, 6, 7]
    assert [num(c, n) for n in ("callsign", "device_callsign")] == [1, 2]
    assert [num(g, n) for n in ("message", "to")] == [1, 2]
    assert [num(p, n) for n in ("latitude_i", "longitude_i", "altitude")] == [1, 2, 3]


# --------------------------------------------------------------- bare-text attribution


def _pli_in(node: str, callsign: str, uid: str) -> object:
    return gw.LoraIn("pli", node, callsign, point=(0.0, 0.0, 0.0), uid=uid)


def _text_in(node: str = NODE, text: str = "room text") -> object:
    return gw.LoraIn("text", node, node, text=text)


def test_bare_text_right_after_a_pli_is_attributed_to_that_sender() -> None:
    t = gw.Translator(GW_UID, frozenset({gw.ALL_CHAT}), "tak", 60.0)
    t.from_lora(_pli_in(NODE, "OTS-USER", "ANDROID-ots1"), now=100.0)
    chat = _parsed(only(t.from_lora(_text_in(), now=104.5))).find("detail/__chat")
    assert chat.get("senderCallsign") == "OTS-USER"
    assert chat.find("chatgrp").get("uid0") == "ANDROID-ots1"


def test_bare_text_after_a_stale_pli_keeps_the_radio_name() -> None:
    t = tr()
    t.from_lora(_pli_in(NODE, "OTS-USER", "ANDROID-ots1"), now=100.0)
    later = 100.0 + gw.ATTRIBUTION_WINDOW_S + 1
    ev = _parsed(only(t.from_lora(_text_in(), now=later)))
    assert ev.find("detail/__chat").get("senderCallsign") == NODE


def test_a_node_carrying_several_identities_is_never_attributed() -> None:
    """A MULE radio relays for up to eight EUDs; its text names none of them."""
    t = tr()
    t.from_lora(_pli_in(NODE, "EUD-A", "ANDROID-a"), now=100.0)
    t.from_lora(_pli_in(NODE, "EUD-B", "ANDROID-b"), now=101.0)
    ev = _parsed(only(t.from_lora(_text_in(), now=102.0)))
    assert ev.find("detail/__chat").get("senderCallsign") == NODE


def test_a_rebound_node_stays_unattributed_when_the_first_identity_returns() -> None:
    t = tr()
    t.from_lora(_pli_in(NODE, "EUD-A", "ANDROID-a"), now=100.0)
    t.from_lora(_pli_in(NODE, "FORGED", "ANDROID-f"), now=101.0)
    t.from_lora(_pli_in(NODE, "EUD-A", "ANDROID-a"), now=102.0)
    ev = _parsed(only(t.from_lora(_text_in(), now=103.0)))
    assert ev.find("detail/__chat").get("senderCallsign") == NODE


def test_attributed_text_cannot_take_a_local_client_uid() -> None:
    t = tr()
    t.from_tak(pli_xml("IP1", IP_UID), 9_990.0)  # IP_UID is on Wi-Fi here
    t.sent_uid.clear()  # isolate the claim rule from the echo rule
    t.from_lora(_pli_in(NODE, "IP1", IP_UID), now=10_000.0)
    out = only(t.from_lora(_text_in(), now=10_001.0))
    assert out.via == t.mesh_uid(NODE, "IP1")


def test_the_attribution_map_is_bounded() -> None:
    t = tr()
    for i in range(gw.ATTRIBUTION_MAX_NODES + 50):
        t.from_lora(_pli_in(f"!{i:08x}", f"C{i}", f"ANDROID-{i}"), now=100.0)
    assert len(t.node_seen) == gw.ATTRIBUTION_MAX_NODES
    assert "!00000000" not in t.node_seen


# --------------------------------------------------------------- loop guard


def test_our_own_traffic_coming_back_from_lora_is_refused() -> None:
    """An OpenTAKServer Meshtastic path on the channel re-sends what we sent."""
    t = gw.Translator(GW_UID, frozenset({gw.ALL_CHAT}), "tak", 60.0)
    sent = only(t.from_tak(pli_xml("IP1", IP_UID), time.time()))
    assert isinstance(sent, gw.LoraOut)
    back = only(t.from_lora(_pli_in("!0badf00d", "IP1", IP_UID)))
    assert isinstance(back, gw.Refused)
    assert "echo" in back.reason


# --------------------------------------------------------------- encoded length


def test_an_oversize_position_is_refused_before_transmission() -> None:
    """The chat budget is a pre-check; the encoded payload is the real limit."""
    pytest.importorskip("meshtastic")
    from types import SimpleNamespace as NS

    sent: list = []
    args = NS(uid=GW_UID, room=[ROOM], lora_format="tak", pli_interval=60.0, dev="x")
    g = gw.Gateway(args)
    g.iface = NS(sendData=lambda *a, **k: sent.append((a, k)))
    g.ch = 3
    g.lora_send(gw.LoraOut("pli", "^all", "C" * 150, point=(1, 2, 3), uid="U" * 100))
    assert sent == []
    assert g.stats["refused"] == 1
    g.lora_send(gw.LoraOut("pli", "^all", "IP1", point=(1, 2, 3), uid=IP_UID))
    assert len(sent) == 1


# ------------------------------------------- FTX 2027: channels and radio fixes
# The FTX deployment relays its private primary channel and shows standalone GPS
# radios as markers (docs/experiments/ftx-2027-iec/). These pin both.

PRIVATE_KEY = bytes(range(32))


def test_bench_rule_still_refuses_the_primary_channel_by_default() -> None:
    chans = [(0, 1, "FTX", PRIVATE_KEY)]
    with pytest.raises(SystemExit, match="allow-primary"):
        gw.select_channel(chans, "FTX", allow_primary=False)


def test_primary_channel_accepted_only_with_an_operator_key() -> None:
    assert gw.select_channel([(0, 1, "FTX", PRIVATE_KEY)], "FTX", True) == 0
    for psk in (b"", b"\x01", bytes(8)):  # none, default shorthand, too short
        with pytest.raises(SystemExit, match="default or empty key"):
            gw.select_channel([(0, 1, "FTX", psk)], "FTX", True)


def test_secondary_channel_needs_no_flag_and_must_be_unique() -> None:
    chans = [(0, 1, "LongFast", b"\x01"), (2, 2, "FTX", PRIVATE_KEY)]
    assert gw.select_channel(chans, "FTX", False) == 2
    with pytest.raises(SystemExit, match="exactly once"):
        gw.select_channel([*chans, (3, 2, "FTX", PRIVATE_KEY)], "FTX", False)
    with pytest.raises(SystemExit, match="exactly once"):
        gw.select_channel([(2, 0, "FTX", PRIVATE_KEY)], "FTX", False)  # disabled


def position_packet(lat_i: int, lon_i: int, frm: str = NODE) -> dict:
    return {
        "fromId": frm,
        "channel": 0,
        "decoded": {
            "portnum": "POSITION_APP",
            "position": {"latitudeI": lat_i, "longitudeI": lon_i, "altitude": 430},
        },
        "_user": {"longName": "Tracker 7"},
    }


def test_node_positions_are_ignored_unless_enabled() -> None:
    p = position_packet(380500000, -981500000)
    assert gw.decode(p, 0, "!00000001") is None
    m = gw.decode(p, 0, "!00000001", node_positions=True)
    assert m is not None and (m.kind, m.source, m.callsign) == (
        "pli",
        "node",
        "Tracker 7",
    )
    assert m.point == pytest.approx((38.05, -98.15, 430.0))


def test_a_position_without_a_fix_or_from_itself_is_dropped() -> None:
    assert gw.decode(position_packet(0, 0), 0, "!00000001", True) is None
    assert gw.decode(position_packet(380500000, -981500000), 0, NODE, True) is None


def test_a_radio_fix_becomes_a_marker_not_a_contact() -> None:
    m = gw.decode(position_packet(380500000, -981500000), 0, "!00000001", True)
    out = only(tr().from_lora(m, now=0))
    assert isinstance(out, gw.TakOut) and out.via == ""  # gateway's own session
    ev = ET.fromstring(out.xml)  # noqa: S314 (built by the module under test)
    assert ev.get("uid") == "MESHTASTIC-22509C08"
    assert ev.get("type") == gw.NODE_COT_TYPE
    contact = ev.find("detail/contact")
    assert contact is not None and contact.get("endpoint") is None
    assert ev.find("detail/takv") is None
    assert "radio GPS" in (ev.findtext("detail/remarks") or "")


def test_a_radio_fix_carries_the_time_the_radio_took_it() -> None:
    # CONOPS section 28: a late or rebroadcast fix must not look current.
    from datetime import UTC, datetime

    now = datetime(2027, 1, 20, 12, 0, tzinfo=UTC).timestamp()
    took = now - 120
    assert gw.fix_time({"timestamp": int(took), "time": int(now)}, now) == took
    assert gw.fix_time({"time": int(took)}, now) == took  # no GPS timestamp sent
    assert gw.fix_time({"time": 0}, now) is None  # a radio with no clock
    assert gw.fix_time({"time": int(now + 3600)}, now) is None  # clock far ahead
    assert gw.fix_time({"time": int(now + 30)}, now) == now  # a small step
    pkt = position_packet(380500000, -981500000)
    pkt["decoded"]["position"]["time"] = int(time.time()) - 60
    decoded = gw.decode(pkt, 0, "!00000001", True)
    assert decoded is not None and decoded.fix_at == pkt["decoded"]["position"]["time"]
    m = gw.LoraIn(
        "pli", NODE, "RADIO", point=(38.0, -98.0, 0.0), source="node", fix_at=took
    )
    out = only(tr().from_lora(m, now=now))
    ev = ET.fromstring(out.xml)  # noqa: S314 (built by the module under test)
    assert ev.get("time") == gw.cot_time(at=took)
    assert ev.get("stale") == gw.cot_time(gw.NODE_STALE_S, at=took)
    heard = time.strftime("%H:%M", time.localtime(took))
    assert ev.findtext("detail/remarks").endswith(f"Position last heard {heard}")
    late = gw.LoraIn(
        "pli",
        NODE,
        "RADIO",
        point=(38.0, -98.0, 0.0),
        source="node",
        fix_at=now - gw.NODE_STALE_S,
    )
    assert isinstance(only(tr().from_lora(late, now=now)), gw.Refused)


def test_radio_markers_coming_back_from_the_server_are_echoes() -> None:
    assert tr().is_echo("MESHTASTIC-22509C08")
    assert not tr().is_echo("ANDROID-0123456789ab")


def test_node_uid_matches_the_phone_apps_mesh_to_cot_form() -> None:
    assert gw.node_uid("!0000beef") == "MESHTASTIC-0000BEEF"


def _pli(lat: float, lon: float) -> bytes:
    """TAKPacket.pli (field 5): sfixed32 latitude_i and longitude_i."""
    import struct

    body = (
        bytes([1 << 3 | 5])
        + struct.pack("<i", int(lat * 1e7))
        + bytes([2 << 3 | 5])
        + struct.pack("<i", int(lon * 1e7))
    )
    return _f(5, body)


def test_a_pli_whose_callsign_equals_its_uid_is_still_a_tak_client() -> None:
    # No tracker guess: on firmware 2.7.26 a TAK_TRACKER's TAKPacket fails to
    # encode (PB_VALIDATE_UTF8, FTX verification record), and the heuristic
    # misfired on TAK clients whose callsign equals their uid.
    m = _rx(_contact(b"Tracker7", b"Tracker7") + _pli(38.05, -98.15))
    assert m is not None and (m.kind, m.source) == ("pli", "tak")


def test_a_tak_client_pli_keeps_its_own_identity() -> None:
    m = _rx(_contact(b"ALPHA", b"ANDROID-0123456789ab") + _pli(38.05, -98.15))
    assert m is not None and (m.kind, m.source) == ("pli", "tak")
    out = only(tr().from_lora(m, now=0))
    assert ET.fromstring(out.xml).get("uid") == "ANDROID-0123456789ab"  # noqa: S314


def test_a_manual_position_is_not_labelled_gps() -> None:
    p = position_packet(380500000, -981500000)
    p["decoded"]["position"]["locationSource"] = "LOC_MANUAL"
    m = gw.decode(p, 0, "!00000001", node_positions=True)
    out = only(tr().from_lora(m, now=0))
    ev = ET.fromstring(out.xml)  # noqa: S314 (built by the module under test)
    assert ev.find("detail/precisionlocation").get("geopointsrc") == "USER"
    assert "fixed" in (ev.findtext("detail/remarks") or "")


# ----------------------------------------- FTX 2027: LoRa fallback between nodes
# A node with no TAK server relays ATAK multicast to LoRa, and only while the
# authority's server cannot be reached (INITIAL-CAPABILITY.md section 5).


def test_standby_switches_only_after_consecutive_probes() -> None:
    f = gw.Failover()
    for _ in range(gw.FAILOVER_AFTER - 1):
        assert f.observe(reachable=False) is False
    assert f.observe(reachable=True) is False  # one success resets the count
    for _ in range(gw.FAILOVER_AFTER - 1):
        assert f.observe(reachable=False) is False
    assert f.observe(reachable=False) is True  # HaLow down: relay
    for _ in range(gw.FAILBACK_AFTER - 1):
        assert f.observe(reachable=True) is True
    assert f.observe(reachable=False) is True  # a flap does not fail back
    for _ in range(gw.FAILBACK_AFTER - 1):
        assert f.observe(reachable=True) is True
    assert f.observe(reachable=True) is False  # authority back: stand by


def test_chat_goes_to_the_chat_group_and_everything_else_to_sa() -> None:
    chat = gw.build_geochat("IP1", IP_UID, gw.ALL_CHAT, gw.ALL_CHAT, "hi")
    pli = gw.build_pli("IP1", IP_UID, (1.0, 2.0, 3.0))
    assert gw.multicast_group_for(chat) == gw.CHAT_GROUP
    assert gw.multicast_group_for(pli) == gw.SA_GROUP


def _multicast_gateway(standby: str | None) -> tuple[Any, list, list]:
    from types import SimpleNamespace as NS

    args = NS(
        uid=GW_UID,
        room=[ROOM],
        lora_format="tak",
        pli_interval=60.0,
        dev="x",
        tak="multicast",
        multicast_if="10.77.0.2",
        standby_while_reachable=standby,
    )
    g = gw.Gateway(args)
    on_air: list = []
    to_phones: list = []
    g.lora_send = on_air.append
    g.multicast_send = to_phones.append
    return g, on_air, to_phones


def test_a_standby_gateway_relays_nothing_either_way() -> None:
    g, on_air, to_phones = _multicast_gateway("ots.ftx.lan:8089")
    g.on_multicast(gw.build_pli("IP1", IP_UID, (1.0, 2.0, 3.0)))
    inbox: asyncio.Queue = asyncio.Queue()
    inbox.put_nowait(gw.LoraIn("pli", NODE, "R1", point=(1.0, 2.0, 3.0)))

    async def one() -> None:
        task = asyncio.create_task(g.pump_lora(inbox))
        await asyncio.sleep(0.05)
        task.cancel()

    asyncio.run(one())
    assert on_air == []
    assert to_phones == []
    assert g.stats["standby_dropped"] == 2


def test_an_active_multicast_gateway_relays_both_ways() -> None:
    g, on_air, to_phones = _multicast_gateway("ots.ftx.lan:8089")
    for _ in range(gw.FAILOVER_AFTER):
        g.failover.observe(reachable=False)
    g.on_multicast(gw.build_pli("IP1", IP_UID, (1.0, 2.0, 3.0)))
    assert [o.kind for o in on_air] == ["pli"]
    inbox: asyncio.Queue = asyncio.Queue()
    inbox.put_nowait(gw.LoraIn("pli", NODE, "R1", point=(1.0, 2.0, 3.0)))

    async def one() -> None:
        task = asyncio.create_task(g.pump_lora(inbox))
        await asyncio.sleep(0.05)
        task.cancel()

    asyncio.run(one())
    assert len(to_phones) == 1
    assert b'callsign="R1"' in to_phones[0]


def _active(g: object) -> None:
    for _ in range(gw.FAILOVER_AFTER):
        g.failover.observe(reachable=False)


def _pump(g: object, *items: object) -> None:
    inbox: asyncio.Queue = asyncio.Queue()
    for m in items:
        inbox.put_nowait(m)

    async def run() -> None:
        task = asyncio.create_task(g.pump_lora(inbox))
        await asyncio.sleep(0.05)
        task.cancel()

    asyncio.run(run())


HOST_UID = "ANDROID-host-person"
PHONE_UID = "ANDROID-node-b-phone"


def test_remote_contacts_name_the_gateway_as_their_direct_endpoint() -> None:
    """In multicast mode a phone must send a remote contact's DM to the gateway.

    With the server endpoint ("*:-1:stcp") a phone on a node with no server has
    nowhere to send a reply while HaLow is down.
    """
    g, _, to_phones = _multicast_gateway("ots.ftx.lan:8089")
    _active(g)
    _pump(g, gw.LoraIn("pli", NODE, "HOST1", point=(1.0, 2.0, 3.0), uid=HOST_UID))
    assert len(to_phones) == 1
    assert b'endpoint="10.77.0.2:4242:tcp"' in to_phones[0]
    assert b"stcp" not in to_phones[0]


def test_a_server_mode_gateway_keeps_the_server_endpoint() -> None:
    t = tr()
    out = only(
        t.from_lora(
            gw.LoraIn("pli", NODE, "HOST1", point=(1.0, 2.0, 3.0), uid=HOST_UID)
        )
    )
    assert b'endpoint="*:-1:stcp"' in out.xml


def _phone_sa(endpoint: str) -> bytes:
    xml = gw.build_pli("PHONE1", PHONE_UID, (1.0, 2.0, 3.0), endpoint=endpoint)
    return xml


def test_a_direct_message_from_lora_goes_to_the_one_phone() -> None:
    """A DM for one phone on this node is not put on the shared chat group."""
    g, _, to_phones = _multicast_gateway("ots.ftx.lan:8089")
    _active(g)
    g.on_multicast(_phone_sa("10.77.0.50:4242:tcp"))
    sent: list = []

    async def direct_send(direct: tuple[str, int], xml: bytes) -> bool:
        sent.append((direct, xml))
        return True

    g.direct_send = direct_send
    _pump(
        g, gw.LoraIn("chat", NODE, "HOST1", to="PHONE1", text="just you", uid=HOST_UID)
    )
    assert to_phones == []
    assert len(sent) == 1
    assert sent[0][0] == ("10.77.0.50", 4242)
    assert b"just you" in sent[0][1]
    assert g.stats["direct_out"] == 1


def test_a_direct_message_with_no_phone_endpoint_still_reaches_the_chat_group() -> None:
    g, _, to_phones = _multicast_gateway("ots.ftx.lan:8089")
    _active(g)
    g.on_multicast(_phone_sa(gw.SERVER_ENDPOINT))
    _pump(g, gw.LoraIn("chat", NODE, "HOST1", to="PHONE1", text="hi", uid=HOST_UID))
    assert len(to_phones) == 1
    assert g.stats["direct_fallback"] == 1


def test_a_phone_reply_on_the_direct_port_goes_to_the_remote_node() -> None:
    """The reply path: a phone's DM to a remote contact crosses LoRa to its node."""
    g, on_air, _ = _multicast_gateway("ots.ftx.lan:8089")
    _active(g)
    g.on_multicast(_phone_sa("10.77.0.50:4242:tcp"))
    _pump(g, gw.LoraIn("pli", NODE, "HOST1", point=(1.0, 2.0, 3.0), uid=HOST_UID))
    on_air.clear()
    reply = gw.build_geochat("PHONE1", PHONE_UID, "HOST1", HOST_UID, "back to you")

    async def run() -> None:
        server = await asyncio.start_server(g.on_direct, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        _, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"<?xml version='1.0'?>" + reply)
        await writer.drain()
        writer.close()
        for _ in range(50):
            if on_air:
                break
            await asyncio.sleep(0.01)
        server.close()

    asyncio.run(run())
    out = only(on_air)
    assert (out.kind, out.dest, out.to) == ("chat", NODE, "HOST1")
    assert out.text == "back to you"
    assert g.stats["direct_in"] == 1


def test_a_standby_gateway_relays_nothing_from_the_direct_port() -> None:
    g, on_air, _ = _multicast_gateway("ots.ftx.lan:8089")
    reply = gw.build_geochat("PHONE1", PHONE_UID, "HOST1", HOST_UID, "hi")
    g.from_phone(reply, "direct")
    assert on_air == []
    assert g.stats["standby_dropped"] == 1


def test_only_a_phone_tcp_endpoint_is_a_direct_address() -> None:
    assert gw.parse_endpoint("10.77.0.50:4242:tcp") == ("10.77.0.50", 4242)
    for bad in (
        "*:-1:stcp",
        "10.77.0.50:4242:udp",
        "phone.lan:4242:tcp",
        "0.0.0.0:4242:tcp",
        "239.2.3.1:6969:tcp",
        "10.77.0.50:0:tcp",
        "10.77.0.50:70000:tcp",
        "10.77.0.50:4242",
        "",
    ):
        assert gw.parse_endpoint(bad) is None, bad


def test_protobuf_mesh_datagrams_are_counted_not_guessed_at() -> None:
    g, on_air, _ = _multicast_gateway(None)
    g.on_multicast(b"\xbf\x01\xbf\x12\x00")
    assert on_air == []
    assert g.stats["multicast_protobuf"] == 1


def test_a_gateway_with_no_standby_target_always_relays() -> None:
    g, _, _ = _multicast_gateway(None)
    assert g.relaying() is True


# --- radios refused by the administrator (FTX backlog B-18) ---------------------


def test_a_refused_radio_reaches_nothing_and_others_still_do() -> None:
    t = tr()
    t.refused_nodes = frozenset({NODE})
    for m in (
        gw.LoraIn("chat", NODE, "LORA1", to=ROOM, text="hi"),
        gw.LoraIn("pli", NODE, "LORA1", point=(38.0, -98.0, 0.0)),
        gw.LoraIn("pli", NODE, "RADIO", point=(38.0, -98.0, 0.0), source="node"),
    ):
        got = only(t.from_lora(m))
        assert isinstance(got, gw.Refused)
        assert got.reason == "radio refused by the administrator"
    other = only(t.from_lora(gw.LoraIn("chat", "!0000beef", "L2", to=ROOM, text="x")))
    assert isinstance(other, gw.TakOut)


def test_the_gateway_rereads_the_refused_file_and_writes_who_it_heard(
    tmp_path: Path,
) -> None:
    from types import SimpleNamespace as NS

    refused, heard = tmp_path / "refused.txt", tmp_path / "heard.json"
    args = NS(
        uid=GW_UID,
        room=[ROOM],
        lora_format="tak",
        pli_interval=60.0,
        refused_radios=str(refused),
        heard=str(heard),
    )
    g = gw.Gateway(args)
    g.load_refused()
    assert g.tr.refused_nodes == frozenset()  # no file yet: refuse nothing
    refused.write_text(f"# header\n{NODE}\n!NOTANID\n!0000beef  # lost\n")
    g.load_refused()
    assert g.tr.refused_nodes == frozenset({NODE, "!0000beef"})
    refused.write_text("")
    import os

    os.utime(refused, (time.time() + 5, time.time() + 5))
    g.load_refused()
    assert g.tr.refused_nodes == frozenset()

    now = 10_000.0
    g.tr.node_seen = {
        NODE: ("ALPHA", "uid-a", now - 60, False),
        "!0000beef": ("OLD", "uid-o", now - 2 * gw.HEARD_WINDOW_S, False),
    }
    g.write_heard(now)
    assert json.loads(heard.read_text()) == [
        {"node": NODE, "callsign": "ALPHA", "uid": "uid-a", "last_heard": 9940}
    ]


# --- map pins on port 257 (FTX backlog B-20) -------------------------------------

af = sys.modules["atak_forwarder"]


def pin_xml(uid: str = "pin-1", typ: str = "b-m-p-s-m", lat: str = "38.03") -> bytes:
    return (
        f'<event version="2.0" uid="{uid}" type="{typ}" how="h-g-i-g-o" '
        'time="2026-12-14T19:00:00Z" start="2026-12-14T19:00:00Z" '
        f'stale="2027-12-14T19:00:00Z"><point lat="{lat}" lon="-98.02" '
        'hae="0" ce="9" le="9"/><detail><contact callsign="Rally"/>'
        '<_flow-tags_ TAK-Server-abc="2026-12-14T19:00:00Z"/>'
        "</detail></event>"
    ).encode()


def test_a_pin_from_lora_reaches_the_server_and_people_do_not() -> None:
    t = tr()
    out = only(t.from_lora(gw.LoraIn("cot", NODE, "LORA1", cot=pin_xml())))
    assert isinstance(out, gw.TakOut) and b'uid="pin-1"' in out.xml
    person = gw.build_pli("ALPHA", "uid-a", (1.0, 2.0, 3.0))
    chat = gw.build_geochat("A", "uid-a", ROOM, ROOM, "hi")
    for bad in (person, chat, b"<event", pin_xml(uid="bad uid")):
        assert isinstance(
            only(t.from_lora(gw.LoraIn("cot", NODE, "L", cot=bad))), gw.Refused
        )


def test_a_pin_with_a_contact_address_is_a_pin_and_loses_the_address() -> None:
    """An iPhone's edited pin was refused as a person (bench, 2026-12-28)."""
    address = b'<contact endpoint="0.0.0.0:4242:tcp" callsign='
    sent = pin_xml(typ="b-m-p-s-m").replace(b"<contact callsign=", address)
    assert address in sent
    t = tr()
    out = only(t.from_lora(gw.LoraIn("cot", NODE, "LORA1", cot=sent)))
    assert isinstance(out, gw.TakOut) and b'callsign="Rally"' in out.xml
    assert b"endpoint" not in out.xml  # TAK would list the pin as someone to call
    assert isinstance(only(tr().from_tak(sent, 0)), gw.LoraOut)  # the other way too


def test_a_server_pin_goes_to_lora_once_stripped_and_not_back() -> None:
    t = tr()
    out = only(t.from_tak(pin_xml(), 0))
    assert isinstance(out, gw.LoraOut) and out.kind == "cot" and out.uid == "pin-1"
    assert b"_flow-tags_" not in out.cot and b'callsign="Rally"' in out.cot
    assert t.from_tak(pin_xml(), 10) == []  # unchanged: not sent again
    moved = only(t.from_tak(pin_xml(lat="38.10"), 20))
    assert isinstance(moved, gw.LoraOut)
    # A pin that came in from LoRa is not sent back when the server relays it.
    t.from_lora(gw.LoraIn("cot", NODE, "L", cot=pin_xml(uid="from-radio")), 30)
    assert t.from_tak(pin_xml(uid="from-radio"), 31) == []
    # And a pin this gateway sent, heard again on LoRa, is an echo.
    echo = only(t.from_lora(gw.LoraIn("cot", NODE, "L", cot=pin_xml()), 40))
    assert isinstance(echo, gw.Refused)


def test_a_radios_own_position_is_not_sent_back_to_the_radios() -> None:
    """One came back as six packets to the radio that sent it (bench, 2026-12-28)."""
    uid = gw.NODE_PREFIX + "22509C08"
    marker = gw.build_node_position("Radio", uid, (1.0, 2.0, 3.0), "node")
    assert tr().from_tak(marker, 0) == []


def test_an_edit_nobody_pressed_send_for_stays_off_lora() -> None:
    """BB-82: a noted place takes up to ten of the thirty packets in ten minutes."""
    t = tr()
    edit = pin_xml().replace(b"</detail>", b"<ftx_auto /></detail>")
    assert edit != pin_xml() and t.from_tak(edit, 0) == []
    assert isinstance(only(t.from_tak(pin_xml(), 1)), gw.LoraOut)  # their own Send


def test_friendly_markers_are_pins_and_tak_clients_stay_positions() -> None:
    t = tr()
    marker = only(t.from_tak(pin_xml(uid="m1", typ="a-f-G-U-C"), 0))
    assert isinstance(marker, gw.LoraOut) and marker.kind == "cot"
    person = only(t.from_tak(gw.build_pli("ALPHA", "uid-a", (1.0, 2.0, 3.0)), 0))
    assert isinstance(person, gw.LoraOut) and person.kind == "pli"
    assert t.from_tak(pin_xml(uid="x", typ="t-x-c-t"), 0) == []


def test_pins_stop_at_the_airtime_budget_and_size_limit() -> None:
    t = tr()
    sent, refused, now = 0, 0, 0.0
    for i in range(40):
        got = t.from_tak(pin_xml(uid=f"p{i}"), now)
        sent += isinstance(got[0], gw.LoraOut)
        refused += isinstance(got[0], gw.Refused)
    small = af.packet_count(len(gw.zlib.compress(pin_xml())))
    assert sent == gw.PIN_PACKET_BUDGET // small and refused == 40 - sent
    assert len(t.pin_waiting) == refused  # they wait, they are not lost
    assert len(t.waiting_pins(gw.PIN_WINDOW_S + 1)) == sent
    import hashlib

    noise = "".join(hashlib.sha256(bytes([i])).hexdigest() for i in range(40))
    huge = pin_xml(uid="huge").replace(
        b"</detail>", f"<remarks>{noise}</remarks></detail>".encode()
    )
    assert isinstance(only(tr().from_tak(huge, 0)), gw.Refused)


def test_port_257_packets_are_taken_from_the_channel_only() -> None:
    pkt = {
        "decoded": {"portnum": "ATAK_FORWARDER", "payload": b"\x78\x9c"},
        "channel": 1,
        "fromId": NODE,
        "toId": "^all",
        "_user": {"longName": "ALPHA"},
    }
    got = gw.forwarder_in(pkt, 1, "!00000001")
    assert got == gw.ForwarderIn(NODE, "ALPHA", b"\x78\x9c")
    assert gw.forwarder_in({**pkt, "channel": 0}, 1, "!00000001") is None
    assert gw.forwarder_in({**pkt, "fromId": "!00000001"}, 1, "!00000001") is None


def test_the_gateway_reassembles_acknowledges_and_queues_pins(tmp_path: Path) -> None:
    from types import SimpleNamespace as NS

    args = NS(uid=GW_UID, room=[ROOM], lora_format="tak", pli_interval=60.0)
    g = gw.Gateway(args)
    g.ch = 0
    sent: list = []
    g.iface = NS(sendData=lambda *a, **k: sent.append((a, k)))
    big = pin_xml().replace(
        b"</detail>", b"<remarks>" + bytes(range(65, 91)) * 20 + b"</remarks></detail>"
    )
    payload = bytes([af.TYPE_COT]) + gw.zlib.compress(big, 0)
    packets = af.fountain(payload, af.PLUGIN_BLOCK, iter(range(1, 99)).__next__)
    results = [g.forwarder_in(gw.ForwarderIn(NODE, "ALPHA", p)) for p in packets]
    done = [r for r in results if r is not None]
    assert len(done) == 1 and done[0].kind == "cot" and done[0].cot == big
    ((ack_args, ack_kw),) = sent
    assert ack_kw["destinationId"] == NODE and ack_kw["portNum"] == af.PORT
    assert ack_args[0][6] == af.ACK_COMPLETE
    g.lora_send(gw.LoraOut("cot", "^all", "Rally", uid="pin-1", cot=pin_xml()))
    assert g.forwarder_out.qsize() == 2  # one packet for each app


def test_a_lost_radio_ends_the_gateway_so_systemd_restarts_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The library reports the radio gone and keeps the process alive; in the
    # lab (2026-12-14) the gateway sat dead with no radio for good.
    from types import SimpleNamespace as NS

    exits: list[int] = []
    monkeypatch.setattr(gw.os, "_exit", exits.append)
    gw.radio_lost(NS(_wantExit=False))
    assert exits == [gw.RADIO_LOST_EXIT]
    gw.radio_lost(NS(_wantExit=True))  # the gateway closed it itself
    assert exits == [gw.RADIO_LOST_EXIT]


def test_systemd_notify_messages_reach_the_socket(tmp_path: Path) -> None:
    import socket

    path = str(tmp_path / "notify")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as srv:
        srv.bind(path)
        srv.settimeout(2)
        assert gw.sd_notify("READY=1", {"NOTIFY_SOCKET": path})
        assert srv.recv(64) == b"READY=1"
    assert not gw.sd_notify("READY=1", {})  # not started by systemd


def test_the_gateway_tells_systemd_it_is_ready_then_keeps_pinging(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[str] = []
    monkeypatch.setattr(gw, "sd_notify", sent.append)
    monkeypatch.setattr(gw, "WATCHDOG_PING_S", 0.01)
    g = gw.Gateway.__new__(gw.Gateway)

    async def go() -> None:
        t = asyncio.create_task(g.watchdog())
        await asyncio.sleep(0.05)
        t.cancel()

    asyncio.run(go())
    assert sent[0] == "READY=1"
    assert sent.count("WATCHDOG=1") >= 2


# --- the TAK host's heartbeat (FTX backlog B-26) --------------------------------


def _hb_packet(payload: bytes, channel: int = 1, frm: str = "!host0001") -> dict:
    return {
        "fromId": frm,
        "channel": channel,
        "decoded": {"portnum": "PRIVATE_APP", "payload": payload},
    }


#: A fixed nodes' secret, so expectations are data, not the code's own output.
NODES_KEY = bytes(range(32))
HB_KEY = gw.heartbeat_key(NODES_KEY)


def test_a_heartbeat_round_trips_and_fits_well_inside_a_packet() -> None:
    raw = gw.heartbeat_payload(7, "handover", HB_KEY, "!host0001", 1766080000)
    assert len(raw) <= gw.HEARTBEAT_MAX
    got = gw.read_heartbeat(_hb_packet(raw), 1, HB_KEY, {})
    assert got == {"from": "!host0001", "epoch": 7, "state": "handover"}


def test_the_heartbeat_key_is_not_the_nodes_channel_key() -> None:
    import hashlib
    import hmac

    channel = hmac.new(NODES_KEY, b"ftx-nodes-channel", hashlib.sha256).digest()
    assert HB_KEY != channel and HB_KEY != NODES_KEY and len(HB_KEY) == 32


def test_a_forged_or_altered_heartbeat_is_dropped() -> None:
    """The audit's case: one forged packet must not move the TAK host."""
    good = gw.heartbeat_payload(3, "up", HB_KEY, "!host0001", 10)
    other_key = gw.heartbeat_key(bytes(32))
    for bad in (
        gw.heartbeat_payload(3, "up", other_key, "!host0001", 10),  # wrong key
        good.replace(b'"e":3', b'"e":9'),  # altered takeover number
        good.replace(b'"s":"up"', b'"s":"handover"'),  # altered state
        good[:-2],  # cut tag
        good.rpartition(b" ")[0],  # no tag
        b"FTXHB1 " + b'{"e":1,"s":"up"}',  # the old unsigned format
    ):
        assert gw.read_heartbeat(_hb_packet(bad), 1, HB_KEY, {}) is None, bad


def test_a_replayed_or_misattributed_heartbeat_is_dropped() -> None:
    seen: dict[str, int] = {}
    first = gw.heartbeat_payload(3, "handover", HB_KEY, "!host0001", 10)
    assert gw.read_heartbeat(_hb_packet(first), 1, HB_KEY, seen) is not None
    assert seen == {"!host0001": 10}
    # The same packet again, or an older one, is a replay.
    assert gw.read_heartbeat(_hb_packet(first), 1, HB_KEY, seen) is None
    older = gw.heartbeat_payload(3, "up", HB_KEY, "!host0001", 9)
    assert gw.read_heartbeat(_hb_packet(older), 1, HB_KEY, seen) is None
    # Another radio claiming the host's heartbeat as its own.
    newer = gw.heartbeat_payload(3, "up", HB_KEY, "!host0001", 11)
    assert (
        gw.read_heartbeat(_hb_packet(newer, frm="!evil0002"), 1, HB_KEY, seen) is None
    )
    assert gw.read_heartbeat(_hb_packet(newer), 1, HB_KEY, seen) is not None


def test_only_a_well_formed_heartbeat_on_the_nodes_channel_counts() -> None:
    raw = gw.heartbeat_payload(1, "handover", HB_KEY, "!host0001", 5)
    # The participants' channel (0) never carries a heartbeat that counts.
    assert gw.read_heartbeat(_hb_packet(raw, channel=0), 1, HB_KEY, {}) is None

    def signed(body: bytes) -> bytes:
        return gw.HEARTBEAT_MAGIC + body + b" " + gw._heartbeat_tag(HB_KEY, body)

    for body in (
        b"not json",
        b'{"e":1,"s":"takeover","f":"!host0001","n":5}',
        b'{"e":-1,"s":"up","f":"!host0001","n":5}',
        b'{"e":true,"s":"up","f":"!host0001","n":5}',
        b'{"e":"1","s":"handover","f":"!host0001","n":5}',
        b'{"e":1.5,"s":"up","f":"!host0001","n":5}',
        b'{"e":1e999,"s":"up","f":"!host0001","n":5}',
        b'{"e":1,"s":"up","f":"!host0001","n":0}',
        b'{"e":1,"s":"up","f":"!host0001"}',
        b"x" * 200,
    ):
        assert gw.read_heartbeat(_hb_packet(signed(body)), 1, HB_KEY, {}) is None, body
    text = {"fromId": "!x", "channel": 1, "decoded": {"portnum": "TEXT_MESSAGE_APP"}}
    assert gw.read_heartbeat(text, 1, HB_KEY, {}) is None


def _gw_with_channels(
    tmp_path: Path, channels: list, key: bytes | None = NODES_KEY
) -> gw.Gateway:
    from types import SimpleNamespace as NS

    keyfile = tmp_path / "nodes-key"
    if key is not None:
        keyfile.write_text(base64.b64encode(key).decode() + "\n")
    g = gw.Gateway.__new__(gw.Gateway)
    g.a = NS(
        nodes_channel="ftx-nodes",
        heartbeat_key_file=str(keyfile),
        heartbeat_seq=str(tmp_path / "seq"),
        heartbeat_seen=str(tmp_path / "seen.json"),
        epoch_file=str(tmp_path / "epoch"),
        handover_file=str(tmp_path / "ho"),
    )
    g.ch, g.me = 0, "!host0001"
    # The heartbeat waits for the radio like every other packet (BB-121).
    g.for_radio, g.radio_sent, g.stats = [], -math.inf, {"overflow": 0, "expired": 0}
    g.heartbeat_setup(channels)
    return g


def test_no_nodes_channel_or_key_means_no_heartbeat_either_way(tmp_path: Path) -> None:
    from types import SimpleNamespace as NS

    sent: list = []
    for case, (channels, key) in enumerate(
        (
            ([(0, 1, "exercise")], NODES_KEY),  # a radio with no nodes' channel
            ([(0, 1, "exercise"), (1, 2, "ftx-nodes")], None),  # no key file
            ([(0, 1, "exercise"), (1, 2, "ftx-nodes")], b"short"),  # a bad key
        )
    ):
        (tmp_path / str(case)).mkdir()
        g = _gw_with_channels(tmp_path / str(case), channels, key)
        g.iface = NS(sendData=lambda payload, **kw: sent.append(payload))
        assert g.nodes_ch is None
        g.send_heartbeat("up")
        raw = gw.heartbeat_payload(1, "handover", HB_KEY, "!stby0002", 5)
        assert g.accept_heartbeat(_hb_packet(raw, frm="!stby0002")) is None
    assert sent == []


def test_counters_survive_a_restart_and_a_backward_clock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    channels = [(0, 1, "exercise"), (1, 2, "ftx-nodes")]
    g = _gw_with_channels(tmp_path, channels)
    monkeypatch.setattr(gw.time, "time", lambda: 1000.0)
    assert [g.next_heartbeat_seq() for _ in range(2)] == [1000, 1001]
    monkeypatch.setattr(gw.time, "time", lambda: 5.0)  # a clock set back
    assert _gw_with_channels(tmp_path, channels).next_heartbeat_seq() == 1002
    # The receiver keeps the last counter accepted across its own restart.
    raw = gw.heartbeat_payload(2, "up", HB_KEY, "!stby0002", 50)
    assert g.accept_heartbeat(_hb_packet(raw, frm="!stby0002")) is not None
    again = _gw_with_channels(tmp_path, channels)
    assert again.accept_heartbeat(_hb_packet(raw, frm="!stby0002")) is None


def test_a_heard_heartbeat_is_recorded_for_the_failover_check(tmp_path: Path) -> None:
    from types import SimpleNamespace as NS

    g = gw.Gateway.__new__(gw.Gateway)
    g.a = NS(heartbeat_file=str(tmp_path / "hb.json"))
    before = time.monotonic()
    g.heard_heartbeat({"from": "!host0001", "epoch": 3, "state": "up"})
    got = json.loads((tmp_path / "hb.json").read_text())
    assert (got["epoch"], got["state"]) == (3, "up")
    assert before <= got["heard_monotonic"] <= time.monotonic()


def test_the_host_sends_its_takeover_number_and_hands_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace as NS

    (tmp_path / "epoch").write_text("4\n")
    sent: list = []
    g = _gw_with_channels(tmp_path, [(0, 1, "exercise"), (1, 2, "ftx-nodes")])
    g.iface = NS(sendData=lambda payload, **kw: sent.append((payload, kw)))
    g.send_heartbeat("up")
    assert gw.read_heartbeat(_hb_packet(sent[0][0]), 1, HB_KEY, {})["epoch"] == 4
    assert sent[0][1]["portNum"] == gw.HEARTBEAT_PORT
    assert sent[0][1]["destinationId"] == "^all"
    assert sent[0][1]["channelIndex"] == 1  # the nodes' channel, never 0
    sent.clear()
    (tmp_path / "ho").write_text("")
    naps: list[float] = []

    async def nap(seconds: float) -> None:
        naps.append(seconds)
        if len(naps) == gw.HANDOVER_REPEATS + 2:
            (tmp_path / "ho").unlink()  # called off
        if len(naps) == gw.HANDOVER_REPEATS + 3:
            raise asyncio.CancelledError

    monkeypatch.setattr(gw.asyncio, "sleep", nap)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(g.heartbeat())
    seen: dict[str, int] = {}
    states = [
        gw.read_heartbeat(_hb_packet(p), 1, HB_KEY, seen)["state"] for p, _ in sent
    ]
    # Nothing between the third and the end of the handover, and then "up": a host
    # that is still serving must not sound like a dead one.
    assert states == ["handover"] * 3 + ["up"]


@pytest.mark.parametrize("option", ["gate_failed_file", "address_lost_file"])
def test_a_host_that_serves_nobody_does_not_say_it_is_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, option: str
) -> None:
    """B-37, BB-104: "up" from a host nobody can reach held the standby back."""
    from types import SimpleNamespace as NS

    sent: list = []
    g = _gw_with_channels(tmp_path, [(0, 1, "exercise"), (1, 2, "ftx-nodes")])
    g.iface = NS(sendData=lambda payload, **kw: sent.append(payload))
    failed = tmp_path / "failed"
    failed.write_text("")
    setattr(g.a, option, str(failed))
    naps: list[float] = []

    async def nap(seconds: float) -> None:
        naps.append(seconds)
        if len(naps) == 3:
            assert sent == []  # three looks, and nothing said
            failed.unlink()
        if len(naps) == 4:
            raise asyncio.CancelledError

    monkeypatch.setattr(gw.asyncio, "sleep", nap)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(g.heartbeat())
    assert len(sent) == 1
    assert naps == [gw.FAILED_POLL_S] * 3 + [gw.HEARTBEAT_S]


# The host's clock from the phones' clocks (FTX, Program Owner 2026-12-18) ---


def _phone_position(uid: str, at: float, takv: bool = True) -> bytes:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + ".500Z"
    version = '<takv platform="ATAK-CIV" version="5.2"/>' if takv else ""
    return (
        f'<event version="2.0" uid="{uid}" type="a-f-G-U-C" how="m-g" '
        f'time="{stamp}" start="{stamp}" stale="{stamp}">'
        '<point lat="1" lon="2" hae="0" ce="9" le="9"/>'
        f'<detail>{version}<contact callsign="ALPHA"/></detail></event>'
    ).encode()


def test_a_phones_position_gives_its_clock_offset() -> None:
    now = 1_800_000_000.0
    uid, offset = gw.clock_sample(_phone_position("ANDROID-a", now + 90), now)
    assert uid == "ANDROID-a"
    assert abs(offset - 90.5) < 1e-6


def test_only_a_tak_clients_own_position_gives_a_clock_offset() -> None:
    now = 1_800_000_000.0
    assert gw.clock_sample(_phone_position("m", now, takv=False), now) is None
    marker = _phone_position("ANDROID-a", now).replace(b"a-f-G-U-C", b"a-h-G")
    assert gw.clock_sample(marker, now) is None
    assert gw.clock_sample(b"<event", now) is None
    # BB-63: a test script on the node repeats the node's own clock.
    script = _phone_position("RUN-a", now).replace(b"<takv ", b'<takv device="test" ')
    assert b'device="test"' in script and gw.clock_sample(script, now) is None
    # BB-95: the server sent a gateway its own marker back, with the node's clock.
    own = gw.build_pli("GW-mule-2", "fml-own", (0.0, 0.0, 0.0), "FML bench gateway")
    assert gw.clock_sample(own, now) is None
    naive = _phone_position("ANDROID-a", now).replace(b".500Z", b"")
    assert gw.clock_sample(naive, now) is None


def test_the_gateway_writes_phone_offsets_and_skips_its_own_events(
    tmp_path: Path,
) -> None:
    from types import SimpleNamespace as NS

    out = tmp_path / "clock-samples.json"
    args = NS(
        uid=GW_UID,
        room=[ROOM],
        lora_format="text",
        pli_interval=60.0,
        clock_samples=str(out),
    )
    g = gw.Gateway(args)
    now = 1_800_000_000.0
    own = g.tr.mesh_uid(NODE, "BRAVO")
    g.note_clock(_phone_position(own, now + 500), now)
    assert not out.exists()
    g.note_clock(_phone_position("ANDROID-a", now - 3), now)
    got = json.loads(out.read_text())
    mono = got["ANDROID-a"].pop("mono")
    assert got["ANDROID-a"].pop("recent") == [[-2.5, mono]]
    assert got == {"ANDROID-a": {"offset": -2.5, "at": int(now)}}
    for late in range(20):
        g.note_clock(_phone_position("ANDROID-a", now - late), now)
    kept = g.clock["ANDROID-a"]["recent"]
    assert len(kept) == gw.CLOCK_RECENT and kept[-1][0] == -18.5
    # Without the option, nothing is written.
    quiet = gw.Gateway(
        NS(uid=GW_UID, room=[ROOM], lora_format="text", pli_interval=60.0)
    )
    quiet.note_clock(_phone_position("ANDROID-b", now), now)
    assert quiet.clock == {}


def test_the_heartbeat_names_the_hosts_blocklist_as_the_copy_does(
    tmp_path: Path,
) -> None:
    """Same digest rule in the gateway and in ftx_replica (2026-12-18)."""
    spec = importlib.util.spec_from_file_location(
        "ftx_replica_for_gw", _TOOL.parents[2] / "os/ftx-2027-iec/ftx_replica.py"
    )
    assert spec is not None and spec.loader is not None
    rp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rp)
    blocked = tmp_path / rp.BLOCKED_MAP
    assert gw.blocked_digest(str(blocked)) == rp.blocked_digest(tmp_path)
    blocked.write_text('"alpha" 1;\n"bravo" 1;\n')
    digest = gw.blocked_digest(str(blocked))
    assert digest == rp.blocked_digest(tmp_path)
    assert gw.BLOCKED_DIGEST_HEX == rp.BLOCKED_DIGEST_HEX
    assert gw.blocked_digest(None) is None
    # The largest counter and a long sender still fit, and the digest arrives.
    raw = gw.heartbeat_payload(
        (1 << 31) - 1, "handover", HB_KEY, "!ffffffff", (1 << 53) - 1, digest
    )
    assert len(raw) <= gw.HEARTBEAT_MAX
    got = gw.read_heartbeat(_hb_packet(raw, frm="!ffffffff"), 1, HB_KEY, {})
    assert got is not None and got["blocked"] == digest


def test_a_heartbeat_with_a_malformed_blocklist_digest_is_dropped() -> None:
    for bad in ("short", "0123456789AB", 12, "0123456789az"):
        body = json.dumps(
            {"e": 1, "s": "up", "f": "!host0001", "n": 5, "b": bad},
            separators=(",", ":"),
        ).encode()
        raw = gw.HEARTBEAT_MAGIC + body + b" " + gw._heartbeat_tag(HB_KEY, body)
        assert gw.read_heartbeat(_hb_packet(raw), 1, HB_KEY, {}) is None, bad


# --- bench bugs of 2026-12-18 (BENCH-BUGS-2026-12-18.md) --------------------------


def _pli_at(lat: str, lon: str = "-98.0", uid: str = IP_UID) -> bytes:
    ev = ET.fromstring(pli_xml("IP1", uid))  # noqa: S314 - built by this test
    ev.find("point").set("lat", lat)
    ev.find("point").set("lon", lon)
    return ET.tostring(ev)


@pytest.mark.parametrize("bad", ["nan", "inf", "-inf", "500", "-90.01"])
def test_an_impossible_position_is_refused(bad: str) -> None:
    """BB-9: encode() raised, and the gateway process ended."""
    t = tr()
    for xml in (_pli_at(bad), _pli_at("38.0", bad if bad != "-90.01" else "181")):
        assert isinstance(only(t.from_tak(xml, 1.0)), gw.Refused)
    out = only(t.from_tak(_pli_at("38.0"), 1.0))  # the next good one still goes
    assert not isinstance(out, gw.Refused)
    pytest.importorskip("meshtastic")
    assert gw.encode(out, "gw")[0]


def _bare_gateway() -> object:
    ns = argparse.Namespace(
        uid="gw", room=["All Chat Rooms"], lora_format="tak", pli_interval=60.0
    )
    return gw.Gateway(ns)


def test_one_bad_message_costs_only_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    g = _bare_gateway()
    sent: list = []

    def send(out: object) -> None:
        if not sent:
            sent.append("raised")
            raise OverflowError("value too large")
        sent.append(out)

    monkeypatch.setattr(g, "lora_send", send)
    g.take(_pli_at("38.0", uid="ANDROID-one"), "tak")
    g.take(_pli_at("38.0", uid="ANDROID-two"), "tak")
    assert sent[1].uid == "ANDROID-two"
    assert g.stats["refused"] == 1


def test_setting_the_clock_back_does_not_stop_positions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BB-14: the interval was measured with the time of day."""
    g, sent = _bare_gateway(), []
    monkeypatch.setattr(g, "lora_send", sent.append)
    wall, ticks = [1_000_000.0], [50.0]
    monkeypatch.setattr(gw.time, "time", lambda: wall[0])
    monkeypatch.setattr(gw.time, "monotonic", lambda: ticks[0])
    g.take(_pli_at("38.0"), "tak")
    wall[0] -= 4 * 3600
    ticks[0] += 61
    g.take(_pli_at("38.1"), "tak")
    assert len(sent) == 2


def test_dropped_held_messages_are_counted_and_logged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """BB-20."""
    g, ticks = _bare_gateway(), [0.0]
    monkeypatch.setattr(gw.time, "monotonic", lambda: ticks[0])
    asyncio.run(g.tak_send(b"one"))
    ticks[0] = gw.QUEUE_AGE_S + 1
    asyncio.run(g.tak_send(b"two"))
    assert [d for _t, d in g.pending] == [b"two"]
    assert g.stats["expired"] == 1
    assert "held too long" in capsys.readouterr().out


def test_a_failed_background_task_ends_the_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BB-20: the watchdog alone kept a dead relay looking healthy."""
    exits: list[int] = []
    monkeypatch.setattr(gw.os, "_exit", exits.append)

    async def fails() -> None:
        raise RuntimeError("serial port gone")

    async def finishes() -> None:
        return

    async def run() -> None:
        for coro in (finishes(), fails()):
            task = asyncio.create_task(coro)
            task.add_done_callback(gw.task_ended)
            await asyncio.wait([task])
        await asyncio.sleep(0)

    asyncio.run(run())
    assert exits == [gw.TASK_FAILED_EXIT]


def test_the_sender_of_a_chat_that_is_too_long_is_told() -> None:
    """BB-20."""
    t = tr()
    xml = chat_xml("IP1", IP_UID, ROOM, ROOM, "x" * 400)
    refused, notice = t.from_tak(xml, 1.0)
    assert isinstance(refused, gw.Refused)
    chat = ET.fromstring(notice.xml).find("detail/__chat")  # noqa: S314
    assert (notice.to_uid, chat.get("id")) == (IP_UID, IP_UID)
    # The server sends it back to us too; that must not start a loop.
    assert t.from_tak(notice.xml, 2.0) == []


def test_a_silent_server_connection_is_dropped_by_the_kernel() -> None:
    """BB-20: data to a host that lost power counted as sent for minutes."""
    if not hasattr(socket, "TCP_USER_TIMEOUT"):
        pytest.skip("Linux only")
    with socket.socket() as sock:
        writer = types.SimpleNamespace(get_extra_info=lambda _name: sock)
        gw.lose_silent_server(writer)
        got = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT)
    assert got == gw.SERVER_SILENT_MS


def _busy_gateway(free: int) -> tuple[object, list[bytes]]:
    """Make a gateway whose radio has ``free`` places and fills as it is given more."""
    from types import SimpleNamespace as NS

    g = gw.Gateway(NS(uid=GW_UID, room=[ROOM], lora_format="text", pli_interval=60.0))
    sent: list[bytes] = []
    status = NS(free=free)

    def send(payload: bytes, **_: object) -> None:
        assert status.free > 0, "sendData() would sleep here and stop the gateway"
        status.free -= 1
        sent.append(payload)

    g.iface = NS(queueStatus=status, sendData=send)
    return g, sent


def test_a_full_radio_neither_stops_the_gateway_nor_takes_the_heartbeats_place() -> (
    None
):
    g, sent = _busy_gateway(free=5)
    for i in range(20):
        g.to_radio(100.0, b"chat %d" % i, destinationId="^all")
    assert len(sent) == 5 - gw.RADIO_RESERVE
    assert g.iface.queueStatus.free == gw.RADIO_RESERVE
    # The radio makes room: the rest goes in order.
    g.iface.queueStatus.free = 6
    g.send_held(101.0)
    assert sent == [b"chat %d" % i for i in range(7)]


def test_a_radio_at_its_reserve_is_asked_again_so_it_reports_its_room() -> None:
    g, sent = _busy_gateway(free=gw.RADIO_RESERVE)
    g.radio_sent = 100.0
    g.to_radio(100.1, b"chat", destinationId="^all")
    assert sent == []
    g.send_held(100.0 + gw.RADIO_RETRY_S)
    assert sent == [b"chat"]


def test_chat_the_radio_cannot_carry_in_time_is_dropped_and_counted() -> None:
    g, sent = _busy_gateway(free=0)
    for i in range(gw.QUEUE_MAX + 3):
        g.to_radio(100.0, b"chat %d" % i, destinationId="^all")
    assert len(g.for_radio) == gw.QUEUE_MAX and g.stats["overflow"] == 3
    g.send_held(100.0 + gw.QUEUE_AGE_S)
    assert g.for_radio == [] and g.stats["expired"] == gw.QUEUE_MAX and sent == []


def test_chat_goes_before_positions_and_pins_in_the_radio_and_before_it() -> None:
    """A chat waited 19.5 s behind the pins the radio already held (2026-12-29)."""
    level = pytest.importorskip("meshtastic.protobuf.mesh_pb2").MeshPacket.Priority

    assert (gw.PRIORITY_CHAT, gw.PRIORITY_POSITION, gw.PRIORITY_PIN) == (
        level.HIGH,
        level.DEFAULT,
        level.BACKGROUND,
    )
    g, _ = _busy_gateway(free=0)
    asked: list[int] = []
    g.iface.sendData = lambda _p, priority=None, **_: asked.append(priority)
    g.ch = 0
    fix = (38.0, -98.0, 400.0)
    for i in range(3):
        g.lora_send(gw.LoraOut("pli", "^all", f"P{i}", point=fix, uid=f"u{i}"))
    g.lora_send(gw.LoraOut("chat", "^all", "A", to=ROOM, text="hello", uid="a"))
    assert asked == []
    g.iface.queueStatus.free = 16
    g.send_held(g.for_radio[0][0])
    assert asked == [gw.PRIORITY_CHAT, *[gw.PRIORITY_POSITION] * 3]


def test_a_full_queue_drops_a_position_before_a_chat() -> None:
    g, _ = _busy_gateway(free=0)
    g.to_radio(100.0, b"chat", priority=gw.PRIORITY_CHAT)
    for i in range(gw.QUEUE_MAX):
        g.to_radio(100.0, b"pos %d" % i, priority=gw.PRIORITY_POSITION)
    held = [h[1] for h in g.for_radio]
    assert held[0] == b"chat" and held[1] == b"pos 1" and len(held) == gw.QUEUE_MAX


def test_pins_leave_places_in_the_radio_for_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    g, sent = _busy_gateway(free=16)
    how: list[int] = []
    plain = g.iface.sendData

    def send(payload: bytes, **kw: object) -> None:
        how.append(kw["priority"])
        plain(payload)

    g.iface.sendData, g.ch = send, 0
    monkeypatch.setattr(gw, "FORWARDER_GAP_S", 0.0)
    monkeypatch.setattr(gw, "RADIO_POLL_S", 0.0)

    async def pins() -> None:
        g.forwarder_out = asyncio.PriorityQueue()
        pin = gw.LoraOut("cot", "^all", "Pin")
        for i in range(20):
            g.forwarder_out.put_nowait((pin.rank, i, b"pin %d" % i))
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(g.forwarder_send(), 0.2)

    asyncio.run(pins())
    assert len(sent) == 16 - gw.PIN_LEAVES and set(how) == {gw.PRIORITY_PIN}
    # The report can be old: a pin asks again later, but never from the reserve.
    later = g.radio_sent + gw.RADIO_RETRY_S + 0.01  # a sum of floats can fall short
    assert g.radio_room(later, gw.PIN_LEAVES)
    g.iface.queueStatus.free = gw.RADIO_RESERVE
    assert not g.radio_room(later, gw.PIN_LEAVES) and g.radio_room(later)


def test_the_gateway_lets_go_of_a_phone_that_connects_itself() -> None:
    """BB-50: its session for the phone took half the phone's messages."""

    class Writer:
        closed = False

        def close(self) -> None:
            self.closed = True

    g = _bare_gateway()
    minted = g.tr.mesh_uid(NODE, "ALPHA")  # the phone's uid while it was on LoRa
    for uid, callsign in (("ANDROID-a", "ALPHA"), (minted, "ALPHA"), ("x", "OTHER")):
        g.proxies[uid] = gw.Proxy(uid, NODE, callsign, writer=Writer())
        g.tr.mesh_eud[uid] = (NODE, callsign)
    # This gateway's own position for the phone changes nothing.
    g.release_direct(gw.build_pli("ALPHA", "ANDROID-a", (1.0, 2.0, 0.0)))
    assert not any(p.released for p in g.proxies.values())
    g.release_direct(_phone_position("ANDROID-a", 1_800_000_000.0))
    assert [p.released for p in g.proxies.values()] == [True, True, False]
    assert [p.writer.closed for p in g.proxies.values()] == [True, True, False]
    assert not g.tr.is_echo("ANDROID-a")  # its own traffic counts again
    g.proxies.clear()
    late = gw.TakOut(b"<event/>", "ANDROID-a", "ALPHA")
    assert asyncio.run(g.proxy_send(late)) is False and not g.proxies
    g.direct = {k: t - gw.DIRECT_S for k, t in g.direct.items()}
    assert not g.connected_itself(late)  # silent again: LoRa may speak for it


#: Characters XML 1.0 refuses even as a reference (section 2.2), as a radio's
#: name or a LoRa message can carry them: NUL, bell, vertical tab, escape.
NOT_XML = "\x00\x07\x0b\x1b"


def test_a_lora_message_with_control_characters_still_makes_cot() -> None:
    out = only(
        tr().from_lora(
            gw.LoraIn("text", NODE, f"R{NOT_XML}1", text=f"ok{NOT_XML}then"),
            now=1.0,
            wall=1.0,
        )
    )
    ev = ET.fromstring(out.xml)  # noqa: S314 (built by the module under test)
    assert ev.find("detail/remarks").text == "okthen"
    assert ev.find("detail/__chat").get("senderCallsign") == "R1"


@pytest.mark.parametrize(
    "build",
    [
        lambda s: gw.build_geochat(s, IP_UID, ROOM, ROOM, s),
        lambda s: gw.build_pli(s, IP_UID, (1.0, 2.0, 3.0), remarks=s),
        lambda s: gw.build_node_position(s, IP_UID, (1.0, 2.0, 3.0), "node"),
    ],
)
def test_every_cot_the_gateway_builds_is_well_formed(build: Any) -> None:  # noqa: ANN401
    ET.fromstring(build(f"a{NOT_XML}b\tc\u00e9\U0001f600"))  # noqa: S314


def _sent(text: str) -> list:
    # The shortest room, sender and uid leave the most of the payload for text.
    tiny = gw.Translator(GW_UID, frozenset({"O"}), "tak", 60.0)
    return tiny.from_tak(chat_xml("A", "u1", "O", "O", text), 1.0)


def test_a_chat_the_far_gateway_would_refuse_is_refused_here() -> None:
    """Bug hunt: up to 214 bytes fit the payload, but GeoChat.message is 200."""
    acts = _sent("x" * (gw.MESSAGE_MAX + 1))
    assert any(isinstance(a, gw.Refused) for a in acts)
    assert not any(isinstance(a, gw.LoraOut) for a in acts)


def test_a_chat_the_far_gateway_reads_is_sent() -> None:
    out = only([a for a in _sent("x" * gw.MESSAGE_MAX) if isinstance(a, gw.LoraOut)])
    pytest.importorskip("meshtastic")
    payload, _port = gw.encode(out, GW_UID)
    assert gw.read_takpacket(payload).text == "x" * gw.MESSAGE_MAX


@pytest.mark.parametrize("asked", ["IP1", "IP9"])
def test_a_lora_direct_message_reaches_a_phone_under_its_new_name(asked: str) -> None:
    """Bug hunt: it went out addressed to the name the phone had given up."""
    t = tr()
    t.from_tak(pli_xml("IP1", IP_UID), 0)
    t.from_tak(pli_xml("IP9", IP_UID), 1)  # the phone renames itself
    ev = _parsed(only(t.from_lora(gw.LoraIn("chat", NODE, "LORA1", asked, "dm"))))
    assert ev.find("detail/__chat").get("id") == IP_UID
    assert ev.find("detail/__chat").get("chatroom") == "IP9"
    assert ev.find("detail/marti/dest").get("callsign") == "IP9"


# --- second code hunt -------------------------------------------------------


def _nested_pin(depth: int) -> bytes:
    """Return a pin whose deepest element is ``depth`` down, the event being 1."""
    extra = depth - 3  # event, detail and contact are three
    inner = b"<a>" * extra + b"</a>" * extra
    return pin_xml().replace(
        b'<contact callsign="Rally"/>', b"<contact>" + inner + b"</contact>"
    )


def test_deeply_nested_cot_costs_only_itself_from_either_side() -> None:
    """Bug hunt: a 142-byte LoRa transfer of nested tags ended the gateway.

    Parsing worked; writing the pin out again recursed past Python's limit, and
    RecursionError is not a bad message, so it ended the process.
    """
    deep = _nested_pin(sys.getrecursionlimit() + 10)
    lora = gw.LoraIn("cot", NODE, "LORA1", cot=deep)
    assert isinstance(only(tr().from_lora(lora)), gw.Refused)
    g, sent = _bare_gateway(), []
    g.lora_send = sent.append
    g.take(deep, "tak")
    assert sent == [] and g.stats["refused"] == 1


def test_cot_nested_past_the_limit_is_refused_and_within_it_is_not() -> None:
    ok = gw.LoraIn("cot", NODE, "LORA1", cot=_nested_pin(gw.COT_DEPTH_MAX))
    assert isinstance(only(tr().from_lora(ok)), gw.TakOut)
    deep = gw.LoraIn("cot", NODE, "LORA1", cot=_nested_pin(gw.COT_DEPTH_MAX + 1))
    assert isinstance(only(tr().from_lora(deep)), gw.Refused)
    assert isinstance(only(tr().from_tak(deep.cot, 0)), gw.Refused)


def test_a_recursion_error_is_a_bad_message(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever the depth check misses still costs only its own frame."""
    g, sent = _bare_gateway(), []

    def deep(xml: bytes, now: float) -> list:
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(g.tr, "from_tak", deep)
    g.lora_send = sent.append
    g.take(b"<event/>", "tak")
    assert g.stats["refused"] == 1


def _local_phone_sa(
    uid: str, callsign: str, endpoint: str = "10.77.0.50:4242:tcp"
) -> bytes:
    """Return a phone's own SA as ATAK puts it on the multicast group."""
    return (
        f'<event version="2.0" uid="{uid}" type="a-f-G-U-C" how="m-g">'
        '<point lat="1" lon="2" hae="0" ce="9" le="9"/>'
        f'<detail><contact callsign="{callsign}" endpoint="{endpoint}"/>'
        '<takv platform="ATAK-CIV" device="x" os="1" version="5.2"/></detail></event>'
    ).encode()


def test_a_lora_claim_on_a_local_phones_uid_ends_when_the_phone_is_heard() -> None:
    """Bug hunt: a radio that sent first under a phone's uid silenced the phone.

    In multicast mode the claimed uid counted as a remote EUD from then on, so
    the real phone's own SA and chat were dropped as echoes for good.
    """
    g, on_air, to_phones = _multicast_gateway(None)
    claim = gw.LoraIn(
        "pli", "!0badbad0", "PHONE1", point=(1.0, 2.0, 3.0), uid=PHONE_UID
    )
    _pump(g, claim)
    g.on_multicast(_local_phone_sa(PHONE_UID, "PHONE1"))
    assert [(o.kind, o.uid) for o in on_air] == [("pli", PHONE_UID)]
    to_phones.clear()
    fake = gw.LoraIn("chat", "!0badbad0", "PHONE1", to=ROOM, text="fake", uid=PHONE_UID)
    _pump(g, fake)  # refused at first: this gateway just sent that uid to LoRa
    g.tr.sent_uid.clear()  # SEEN_MESSAGE_TTL_S later
    _pump(g, fake)
    sent = ET.fromstring(only(to_phones))  # noqa: S314 (built by the module under test)
    sender = sent.find("detail/__chat/chatgrp").get("uid0")
    assert sender != PHONE_UID and sender.startswith(gw.MESH_PREFIX)


def test_a_local_phone_with_the_same_name_keeps_a_remote_euds_session() -> None:
    """Bug hunt: a phone here that shared a remote EUD's name let it go.

    A remote EUD that carried its own uid is told apart by that uid; only one
    with a minted uid, which has nothing but its name, is matched by name.
    """
    g = _bare_gateway()
    minted = g.tr.mesh_uid(NODE, "MEDIC")
    for uid in ("ANDROID-remote-1", minted):
        g.tr.mesh_eud[uid] = (NODE, "MEDIC")
        g.proxies[uid] = gw.Proxy(uid, NODE, "MEDIC")
    g.release_direct(_local_phone_sa("ANDROID-local-9", "MEDIC", gw.SERVER_ENDPOINT))
    assert not g.proxies["ANDROID-remote-1"].released
    assert not g.connected_itself(gw.TakOut(b"", "ANDROID-remote-1", "MEDIC"))
    assert g.proxies[minted].released
    assert g.connected_itself(gw.TakOut(b"", minted, "MEDIC"))


#: A wall clock for the heartbeat tests, in the exercise's era.
HB_NOW = 1_800_000_000.0


def test_a_forged_far_future_counter_holds_the_host_off_only_briefly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bug hunt: one heartbeat at 2**53 - 1 refused the real host's for good.

    Anyone with the nodes' key can make one; the real host's counter is its
    clock, so it never caught up.
    """
    clock = [HB_NOW]
    monkeypatch.setattr(gw.time, "time", lambda: clock[0])
    seen: dict[str, int] = {}
    forged = gw.heartbeat_payload(7, "up", HB_KEY, "!host0001", (1 << 53) - 1)
    assert gw.read_heartbeat(_hb_packet(forged), 1, HB_KEY, seen) is not None
    clock[0] += gw.HEARTBEAT_AHEAD_S + 1
    real = gw.heartbeat_payload(7, "up", HB_KEY, "!host0001", int(clock[0]))
    assert gw.read_heartbeat(_hb_packet(real), 1, HB_KEY, seen) is not None
    # A counter within the bound still refuses its own replay.
    assert gw.read_heartbeat(_hb_packet(real), 1, HB_KEY, seen) is None


def test_a_counter_file_set_far_ahead_is_brought_back_on_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gw.time, "time", lambda: HB_NOW)
    (tmp_path / "seen.json").write_text(json.dumps({"!host0002": (1 << 53) - 1}))
    g = _gw_with_channels(tmp_path, [(0, 1, "exercise"), (1, 2, "ftx-nodes")])
    later = int(HB_NOW + gw.HEARTBEAT_AHEAD_S) + 1
    real = gw.heartbeat_payload(7, "up", HB_KEY, "!host0002", later)
    assert g.accept_heartbeat(_hb_packet(real, frm="!host0002")) is not None


def test_every_per_uid_table_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bug hunt: 20,000 spoofed positions kept 20,000 entries in each table."""
    monkeypatch.setattr(gw, "UID_TABLE_MAX", 8)
    t = tr()
    n = 3 * gw.UID_TABLE_MAX
    for i in range(n):
        endpoint = f"10.77.1.{i + 1}:4242:tcp"
        t.from_tak(
            gw.build_pli(f"cs{i}", f"spoof-{i}", (1.0, 2.0, 3.0), "", endpoint), 0
        )
        t.from_tak(chat_xml(f"cs{i}", f"spoof-{i}", ROOM, ROOM, "hi"), 0)
        t.from_tak(pin_xml(uid=f"pin-{i}"), i * gw.PIN_WINDOW_S)
        point = (1.0, 2.0, 3.0)
        t.from_lora(gw.LoraIn("pli", NODE, f"R{i}", point=point, uid=f"far-{i}"), 0, 0)
        t.from_lora(gw.LoraIn("cot", NODE, "R", cot=pin_xml(uid=f"lora-pin-{i}")), 0, 0)
    tables = (
        t.roster,
        t.callsign_key,
        t.current_callsign,
        t.endpoints,
        t.last_pli,
        t.sent_uid,
        t.seen_chat,
        t.mesh_eud,
        t.pin_seen,
        t.heard_here,
    )
    assert [len(table) for table in tables] == [gw.UID_TABLE_MAX] * len(tables)
    assert f"spoof-{n - 1}" in t.roster and "spoof-0" not in t.roster


def test_positions_from_every_sender_share_one_airtime_budget() -> None:
    """Bug hunt: each spoofed uid got its own position on the air."""
    t = tr()
    acts = [
        only(t.from_tak(pli_xml(f"cs{i}", f"uid-{i}"), 0))
        for i in range(gw.PLI_BUDGET + 3)
    ]
    assert all(isinstance(a, gw.LoraOut) for a in acts[: gw.PLI_BUDGET])
    assert all(isinstance(a, gw.Refused) for a in acts[gw.PLI_BUDGET :])
    late = only(t.from_tak(pli_xml("cs-late", "uid-late"), t.pli_interval_s))
    assert isinstance(late, gw.LoraOut)


@pytest.mark.parametrize("sends_per_interval", [1, 6])
def test_every_phone_over_the_airtime_budget_gets_a_turn(
    sends_per_interval: int,
) -> None:
    """Codex review: phones sending in a steady order starved the last ones."""
    t = tr()
    uids = [f"uid-{i}" for i in range(gw.PLI_BUDGET + 5)]
    intervals = 10
    sent: dict[str, list[float]] = {uid: [] for uid in uids}
    for n in range(intervals * sends_per_interval):
        for i, uid in enumerate(uids):
            now = n * t.pli_interval_s / sends_per_interval + i / 8
            acts = t.from_tak(pli_xml(uid, uid), now)
            sent[uid] += [now for a in acts if isinstance(a, gw.LoraOut)]
    fair = intervals * gw.PLI_BUDGET / len(uids)
    assert min(len(times) for times in sent.values()) >= fair / 2
    every = sorted(at for times in sent.values() for at in times)
    assert len(every) >= intervals * gw.PLI_BUDGET / 2  # the air is not left idle
    for start in every:
        inside = [at for at in every if start <= at < start + t.pli_interval_s]
        assert len(inside) <= gw.PLI_BUDGET


def _shared(phones: int, radios: int = 0, now: float = 0.0) -> gw.Translator:
    """Return a gateway with the FTX's spacing that has heard these people."""
    t = gw.Translator("own", frozenset({"All Chat Rooms"}), "tak", 60.0)
    t.pli_spacing_s = 12.0
    for i in range(phones):
        t.from_tak(pli_xml(f"cs{i}", f"uid-{i}"), now)
    for i in range(radios):
        t.from_lora(gw.LoraIn("text", f"!0000000{i}", f"radio{i}", text="hi"), now)
    return t


@pytest.mark.parametrize(
    ("phones", "radios", "every"),
    [(1, 0, 60), (5, 0, 60), (10, 0, 120), (16, 0, 192), (16, 4, 288), (90, 0, 600)],
)
def test_more_people_and_lora_only_people_slow_the_positions(
    phones: int, radios: int, every: float
) -> None:
    """Program Owner, 2026-12-27: often for a few, less often for many."""
    assert _shared(phones, radios).pli_every(0.0) == every


def test_one_position_waits_for_the_shared_interval() -> None:
    t = _shared(16, 4)
    assert t.from_tak(pli_xml("cs0", "uid-0"), 287) == []
    assert isinstance(only(t.from_tak(pli_xml("cs0", "uid-0"), 288)), gw.LoraOut)


def test_a_person_on_wifi_with_a_radio_is_not_lora_only() -> None:
    t = _shared(10)
    t.from_lora(gw.LoraIn("pli", "!0000000a", "cs1", uid="uid-1", point=(1, 1, 0)), 1)
    assert t.pli_every(1.0) == 120


def test_one_radio_counts_once_whatever_it_sends() -> None:
    t = _shared(10)
    me = {"node": "!0000000a", "callsign": "solo"}
    t.from_lora(gw.LoraIn("text", text="hi", **me), 1)
    t.from_lora(gw.LoraIn("pli", uid="uid-solo", point=(1, 1, 0), **me), 2)
    t.from_lora(gw.LoraIn("text", text="again", **me), 3)
    t.from_lora(gw.LoraIn("pli", source="gps", point=(1, 1, 0), **me), 4)
    assert t.pli_every(5.0) == 144


def test_people_who_left_give_their_airtime_back() -> None:
    t = _shared(16, 4)
    assert t.pli_every(gw.PHONE_COUNTS_S + 1) == 96  # the radios still count
    assert t.pli_every(gw.RADIO_COUNTS_S + 1) == 60


def test_without_a_spacing_the_interval_is_fixed() -> None:
    t = _shared(40, 4)
    t.pli_spacing_s = 0.0
    assert t.pli_every(0.0) == t.pli_interval_s


def test_the_shared_budget_holds_the_same_airtime_at_every_size() -> None:
    for phones in (5, 25, 40):
        t = _shared(0)
        sent = [
            now
            for now in range(1800)
            for i in range(phones)
            if now % 10 == i % 10
            for act in t.from_tak(pli_xml(f"cs{i}", f"uid-{i}"), now)
            if isinstance(act, gw.LoraOut)
        ]
        window = gw.PLI_BUDGET * t.pli_spacing_s
        for start in sent:
            inside = [at for at in sent if start <= at < start + window]
            assert len(inside) <= gw.PLI_BUDGET
        assert len(sent) >= 1800 / t.pli_spacing_s / 2  # the air is not left idle


def test_phones_that_left_the_queue_hold_no_airtime_for_long() -> None:
    t = tr()
    for i in range(4 * gw.PLI_BUDGET):  # sent once each, then gone
        t.from_tak(pli_xml(f"cs{i}", f"gone-{i}"), 0)
    # A budget later half of it is still first come, first served.
    now = t.pli_interval_s
    acts = [
        only(t.from_tak(pli_xml(f"cs{i}", f"here-{i}"), now))
        for i in range(gw.PLI_BUDGET)
    ]
    first_come = gw.PLI_BUDGET - gw.PLI_RESERVED
    assert all(isinstance(a, gw.LoraOut) for a in acts[:first_come])
    assert all(isinstance(a, gw.Refused) for a in acts[first_come:])
    # And once the waits are stale, all of it is.
    now = gw.PLI_WAIT_INTERVALS * t.pli_interval_s
    acts = [
        only(t.from_tak(pli_xml(f"cs{i}", f"next-{i}"), now + t.pli_interval_s))
        for i in range(gw.PLI_BUDGET)
    ]
    assert all(isinstance(a, gw.LoraOut) for a in acts)
    assert len(t.pli_waiting) == 0


def test_the_gateways_own_per_phone_tables_are_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gw, "UID_TABLE_MAX", 8)
    g = _bare_gateway()
    g.a.clock_samples = str(tmp_path / "clock-samples.json")
    now = 1_800_000_000.0
    for i in range(3 * gw.UID_TABLE_MAX):
        g.release_direct(_local_phone_sa(f"ANDROID-{i}", f"cs{i}"))
        g.note_clock(_phone_position(f"ANDROID-{i}", now), now)
    assert len(g.direct) == gw.UID_TABLE_MAX and len(g.clock) == gw.UID_TABLE_MAX


@pytest.mark.parametrize("loopback", ["127.0.0.1", "127.8.9.10"])
def test_a_phone_cannot_point_direct_messages_at_the_gateways_own_host(
    loopback: str,
) -> None:
    """Bug hunt: an SA naming a loopback endpoint made the gateway connect there.

    Any device on the access network can send an SA, so it could have the
    gateway write LoRa traffic into a service that listens only on its own
    host. A phone is never on the gateway's loopback.
    """
    assert gw.parse_endpoint(f"{loopback}:6379:tcp") is None
    g, _, to_phones = _multicast_gateway(None)
    g.on_multicast(_local_phone_sa(PHONE_UID, "PHONE1", f"{loopback}:6379:tcp"))
    sent: list = []

    async def direct_send(direct: tuple[str, int], xml: bytes) -> bool:
        sent.append(direct)
        return True

    g.direct_send = direct_send
    _pump(g, gw.LoraIn("chat", NODE, "HOST1", to="PHONE1", text="hi", uid=HOST_UID))
    assert sent == [] and len(to_phones) == 1


def test_a_lab_twin_on_loopback_still_reaches_its_played_phone() -> None:
    """dm-twin.py runs the access network on loopback; its phone is there."""
    assert gw.parse_endpoint("127.0.0.1:6379:tcp", loopback=True) == ("127.0.0.1", 6379)
    g, _, _ = _multicast_gateway(None)
    lab = gw.Gateway(argparse.Namespace(**{**vars(g.a), "multicast_if": "127.0.0.1"}))
    lab.lora_send = [].append
    lab.on_multicast(_local_phone_sa(PHONE_UID, "PHONE1", "127.0.0.1:6379:tcp"))
    assert lab.tr.endpoints[PHONE_UID] == ("127.0.0.1", 6379)


class _QuietWriter:
    """A server connection's writer that takes everything and says nothing."""

    def write(self, data: bytes) -> None:
        pass

    async def drain(self) -> None:
        pass

    def get_extra_info(self, name: str) -> None:
        return None

    def close(self) -> None:
        pass


#: A small stream limit for the test reader; PyTAK's is asyncio's default.
READ_LIMIT = 1024


@pytest.mark.parametrize("chunk", [None, READ_LIMIT // 2])
def test_an_event_over_the_read_limit_costs_only_itself(
    monkeypatch: pytest.MonkeyPatch, chunk: int | None
) -> None:
    """Bug hunt: one event over the stream limit ended the server session.

    readuntil() raised LimitOverrunError, which dropped the connection, and the
    same event came again after the reconnect. ``chunk`` None has the whole
    event in the buffer at once; otherwise it arrives in pieces.
    """
    g, taken = _bare_gateway(), []
    g.a.host, g.a.callsign = "tak.field", "GW"
    monkeypatch.setattr(g, "take", lambda xml, source: taken.append(xml))
    big = pin_xml(uid="big").replace(
        b"<detail>", b"<detail><remarks>" + b"x" * (3 * READ_LIMIT) + b"</remarks>"
    )
    data = big + pin_xml(uid="after")

    async def run() -> None:
        reader = asyncio.StreamReader(limit=READ_LIMIT)

        async def connect() -> tuple:
            return reader, _QuietWriter()

        async def feed() -> None:
            step = chunk or len(data)
            for i in range(0, len(data), step):
                reader.feed_data(data[i : i + step])
                await asyncio.sleep(0)
            reader.feed_eof()

        g.connect = connect
        feeder = asyncio.create_task(feed())
        with pytest.raises(ConnectionError):
            await g.session()
        await feeder

    asyncio.run(run())
    assert len(taken) == 1 and b'uid="after"' in taken[0]
    assert g.stats["refused"] == 1


def test_a_proxy_session_reads_past_an_event_over_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    g, taken = _bare_gateway(), []
    p = gw.Proxy("ANDROID-far-1", NODE, "FAR1", last_used=time.monotonic())

    def take(xml: bytes, source: str) -> None:
        taken.append(xml)
        p.released = True  # done: end the session

    monkeypatch.setattr(g, "take", take)
    big = pin_xml(uid="big").replace(b"<detail>", b"<detail>" + b" " * 3 * READ_LIMIT)
    real_sleep = asyncio.sleep

    async def no_wait(delay: float, *args: object) -> None:
        await real_sleep(0)

    monkeypatch.setattr(gw.asyncio, "sleep", no_wait)

    async def run() -> None:
        reader = asyncio.StreamReader(limit=READ_LIMIT)
        reader.feed_data(big + pin_xml(uid="after"))
        readers = [reader]

        async def connect() -> tuple:
            if not readers:
                p.released = True
                raise OSError("no server")
            return readers.pop(), _QuietWriter()

        g.connect = connect
        await asyncio.wait_for(g.proxy_loop(p), 5)

    asyncio.run(run())
    assert len(taken) == 1 and b'uid="after"' in taken[0]


def test_reconnect_waits_double_up_to_a_cap() -> None:
    """Bug hunt: every session retried a server that was down every 2 s."""
    waits = [gw.reconnect_delay(n) for n in range(1, 12)]
    assert waits[0] == gw.RECONNECT_FIRST_S
    for before, after in itertools.pairwise(waits):
        assert after == min(2 * before, gw.RECONNECT_MAX_S)
    assert waits[-1] == gw.RECONNECT_MAX_S
    assert gw.reconnect_delay(10**6) == gw.RECONNECT_MAX_S  # no overflow


def test_the_server_session_backs_off_and_starts_over_once_connected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    g = _bare_gateway()
    calls, waits = [0], []

    async def session() -> None:
        calls[0] += 1
        if calls[0] == 5:  # connects, then the server goes away
            g.stats["connects"] += 1
            raise ConnectionError("server closed")
        raise OSError("connection refused")

    async def sleep(delay: float, *args: object) -> None:
        waits.append(delay)
        if len(waits) == 7:
            raise asyncio.CancelledError

    monkeypatch.setattr(g, "session", session)
    monkeypatch.setattr(gw.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(g.tak_loop())
    first = gw.RECONNECT_FIRST_S
    assert waits == [gw.reconnect_delay(n) for n in (1, 2, 3, 4, 1, 2, 3)]
    assert waits[:2] == [first, 2 * first]


def test_a_proxy_session_backs_off_too(monkeypatch: pytest.MonkeyPatch) -> None:
    g, waits = _bare_gateway(), []
    p = gw.Proxy("ANDROID-far-1", NODE, "FAR1", last_used=time.monotonic())

    tries = [0]

    async def connect() -> tuple:
        tries[0] += 1
        if tries[0] != 4:
            raise OSError("connection refused")
        reader = asyncio.StreamReader()
        reader.feed_eof()  # connects, then the server goes away
        return reader, _QuietWriter()

    async def sleep(delay: float, *args: object) -> None:
        waits.append(delay)
        p.released = len(waits) == 6

    g.connect = connect
    monkeypatch.setattr(gw.asyncio, "sleep", sleep)
    asyncio.run(g.proxy_loop(p))
    assert waits == [gw.reconnect_delay(n) for n in (1, 2, 3, 1, 2, 3)]
    assert waits[1] == 2 * gw.RECONNECT_FIRST_S


def _without_message_id(xml: bytes) -> bytes:
    ev = ET.fromstring(xml)  # noqa: S314 (built by the module under test)
    del ev.find("detail/__chat").attrib["messageId"]
    return ET.tostring(ev)


def test_a_chat_without_a_message_id_is_relayed_once() -> None:
    """Bug hunt: a chat with no messageId went on the air once per session.

    The server gives a room chat to the gateway's own session and to every one
    it holds for someone behind another node; only the messageId told them
    apart. Not every TAK client sends one.
    """
    t = tr()
    xml = _without_message_id(chat_xml("IP1", IP_UID, ROOM, ROOM, "once"))
    assert isinstance(only(t.from_tak(xml, 0)), gw.LoraOut)
    assert t.from_tak(xml, 0) == []
    other = _without_message_id(chat_xml("IP1", IP_UID, ROOM, ROOM, "twice"))
    assert isinstance(only(t.from_tak(other, 0)), gw.LoraOut)


# Where the nodes are, by the phones near them (Program Owner, 2026-12-21) -----


def _node(box: str, *phones: tuple[str, int], name: str = "mule-1") -> dict:
    return {"id": box, "node": name, "phones": list(phones)}


def test_a_node_is_shown_at_its_strongest_phone() -> None:
    fixes = {
        "A": ("ALPHA", (1.0, 2.0, 0.0), 90.0),
        "B": ("BRAVO", (3.0, 4.0, 0.0), 95.0),
    }
    near = [_node("x", ("NO-GPS", -30), ("B", -45), ("A", -60))]
    got = gw.place_nodes({}, near, fixes, 100.0, 1_800_000_000.0)["x"]
    assert got["point"] == [3.0, 4.0, 0.0] and got["live"] and got["phone"] == "BRAVO"
    xml = gw.build_node_place("x", got, {"mule-1"})
    assert b'callsign="mule-1"' in xml and b"BRAVO" in xml and b"-45 dBm" in xml
    # Not a contact, so nobody can message it, and never taken for a phone.
    assert b"endpoint" not in xml and gw.own_position(xml) is None


def test_a_node_is_drawn_beside_its_phone_not_under_it() -> None:
    """BB-80: on the same spot, the person's marker hides the node's."""
    for lat in (0.0, 60.0, -75.0):
        place = {"name": "m", "point": [lat, 179.99999, 7.0], "phone": "A", "dbm": -40}
        place |= {"at": 0, "live": True, "here": True}
        xml = gw.build_node_place("x", place, set())
        point = gw.parse_cot(xml).find("point")
        assert float(point.get("lat")) == lat and -180 <= float(point.get("lon")) < 180
        east = (float(point.get("lon")) - 179.99999) % 360
        assert east * 111_320 * math.cos(math.radians(lat)) == pytest.approx(5, abs=0.1)
        assert b"5 m east" in xml
        assert place["point"] == [lat, 179.99999, 7.0]  # the true place is kept


def test_a_node_with_no_phone_stays_where_it_was_last() -> None:
    fixes = {"A": ("ALPHA", (1.0, 2.0, 0.0), 90.0)}
    first = gw.place_nodes({}, [_node("x", ("A", -40))], fixes, 100.0, 1000.0)
    gone = gw.place_nodes(first, [_node("x")], fixes, 9000.0, 9900.0)
    assert gone["x"]["point"] == [1.0, 2.0, 0.0] and not gone["x"]["live"]
    assert b"Last known" in gw.build_node_place("x", gone["x"], set())
    # A phone whose position is old does not place it either.
    old = gw.place_nodes(first, [_node("x", ("A", -40))], fixes, 9000.0, 9900.0)
    assert not old["x"]["live"]


def test_the_last_person_to_walk_away_does_not_take_a_node_along() -> None:
    close = {"A": ("ALPHA", (1.0, 2.0, 0.0), 90.0)}
    first = gw.place_nodes({}, [_node("x", ("A", -40))], close, 100.0, 1000.0)
    away = {"A": ("ALPHA", (1.5, 2.5, 0.0), 190.0)}
    got = gw.place_nodes(first, [_node("x", ("A", -82))], away, 200.0, 1100.0)
    assert got["x"]["point"] == [1.0, 2.0, 0.0] and not got["x"]["live"]
    # With nothing better known, a faint phone is still better than nothing.
    got = gw.place_nodes({}, [_node("x", ("A", -82))], away, 200.0, 1100.0)
    assert got["x"]["point"] == [1.5, 2.5, 0.0]


def test_a_phone_far_from_everyone_does_not_take_a_node_along() -> None:
    """B-68: a test phone with a made-up position put a node in another state."""
    here = {
        "A": ("ALPHA", (39.2, -98.4, 0.0), 90.0),
        "B": ("BRAVO", (39.3, -98.3, 0.0), 90.0),
    }
    first = gw.place_nodes({}, [_node("x", ("A", -40))], here, 100.0, 1000.0)
    fixes = here | {"C": ("CHARLIE", (39.24, -123.15, 0.0), 95.0)}
    got = gw.place_nodes(first, [_node("x", ("C", -30))], fixes, 100.0, 1001.0)
    assert got["x"]["point"] == [39.2, -98.4, 0.0] and not got["x"]["live"]
    # The next strongest phone still counts, on a node that had no place too.
    got = gw.place_nodes({}, [_node("x", ("C", -30), ("B", -60))], fixes, 100.0, 1001.0)
    assert got["x"]["phone"] == "BRAVO" and got["x"]["live"]
    # Without a place at all, nothing is made up.
    got = gw.place_nodes({}, [_node("x", ("C", -30))], fixes, 100.0, 1001.0)
    assert "point" not in got["x"]


def test_a_far_phone_is_believed_when_there_is_too_little_to_compare() -> None:
    fixes = {
        "A": ("ALPHA", (39.2, -98.4, 0.0), 90.0),
        "C": ("CHARLIE", (39.24, -123.15, 0.0), 95.0),
    }
    got = gw.place_nodes({}, [_node("x", ("C", -30))], fixes, 100.0, 1001.0)
    assert got["x"]["phone"] == "CHARLIE"
    # A team of two at the far edge has each other.
    fixes |= {
        "D": ("DELTA", (39.25, -123.1, 0.0), 95.0),
        "E": ("ECHO", (39.2, -98.41, 0.0), 95.0),
    }
    got = gw.place_nodes({}, [_node("x", ("C", -30))], fixes, 100.0, 1001.0)
    assert got["x"]["phone"] == "CHARLIE"


def test_a_lost_host_keeps_its_own_place_after_a_takeover() -> None:
    fixes = {
        "A": ("ALPHA", (1.0, 2.0, 0.0), 90.0),
        "B": ("BRAVO", (3.0, 4.0, 0.0), 90.0),
    }
    near = [_node("x", ("A", -40)), _node("y", ("B", -40), name="mule-2")]
    before = gw.place_nodes({}, near, fixes, 100.0, 1000.0)
    after = gw.place_nodes(before, [_node("y", ("B", -40))], fixes, 130.0, 1030.0)
    assert after["x"]["point"] == [1.0, 2.0, 0.0] and after["y"]["name"] == "mule-1"
    lost = gw.build_node_place("x", after["x"], {"mule-1"})
    assert b'callsign="mule-1 (lost)"' in lost and b"cannot reach" in lost


def test_a_phone_without_a_fix_places_nothing() -> None:
    good = _phone_position("ANDROID-a", 1_800_000_000.0)
    assert gw.phone_fix(good) == ("ANDROID-a", "ALPHA", (1.0, 2.0, 0.0))
    for a, b in (
        (b'lat="1" lon="2"', b'lat="0.0" lon="0.0"'),
        (b'lat="1"', b'lat="nan"'),
        (b'lat="1"', b'lat="x"'),
        (b"a-f-G-U-C", b"a-h-G"),
    ):
        assert gw.phone_fix(good.replace(a, b)) is None


def test_itaks_unknown_accuracy_is_still_a_position() -> None:
    """BB-76: iTAK 27.2.1 on a real iPhone says ce 9999999 every time."""
    good = _phone_position("ANDROID-a", 1_800_000_000.0)
    itak = good.replace(b'ce="9"', b'ce="9999999.0"')
    assert itak != good and gw.phone_fix(itak) == gw.phone_fix(good)


def test_the_gateway_places_nodes_and_remembers_them(tmp_path: Path) -> None:
    from types import SimpleNamespace as NS

    near, kept = tmp_path / "near.json", tmp_path / "places.json"
    args = NS(
        uid=GW_UID,
        room=[ROOM],
        lora_format="text",
        pli_interval=60.0,
        phones_near=str(near),
        node_places=str(kept),
    )
    g = gw.Gateway(args)
    assert g.update_places(50.0, 1000.0) == []  # nothing measured yet
    g.note_fix(_phone_position("ANDROID-a", 1_800_000_000.0), 90.0)
    # A user heard over LoRa is not on anyone's Wi-Fi.
    g.note_fix(_phone_position(g.tr.mesh_uid(NODE, "BRAVO"), 1_800_000_000.0), 90.0)
    assert set(g.fixes) == {"ANDROID-a"}
    near.write_text(
        json.dumps({"mono": 95.0, "nodes": [_node("x", ("ANDROID-a", -40))]})
    )
    (xml,) = g.update_places(100.0, 1000.0)
    assert b'lat="1.0000000"' in xml and b'lon="2.0000449"' in xml
    assert json.loads(kept.read_text())["x"]["live"]
    (xml,) = g.update_places(900.0, 1800.0)  # the measuring stopped
    assert b"Last known" in xml


def test_the_nodes_own_markers_never_go_to_lora() -> None:
    place = {"name": "mule-1", "point": [1.0, 2.0, 0.0], "phone": "ALPHA", "dbm": -40}
    xml = gw.build_node_place(
        "x", {**place, "at": 0, "live": True, "here": True}, set()
    )
    tr = gw.Translator(GW_UID, frozenset([ROOM]), "tak", 60.0)
    assert tr.from_tak(xml, 100.0) == []
    # Anyone else's marker of the same kind still does.
    assert tr.from_tak(xml.replace(b"fml-mule-x", b"PIN-1"), 100.0) != []


# --------------------------------------------------- leaving Wi-Fi for LoRa (BB-84)


def test_a_person_who_leaves_wifi_stays_one_dot_on_lora() -> None:
    """Their own radio carries on under the uid their phone had on Wi-Fi."""
    t = tr()
    assert isinstance(only(t.from_tak(pli_xml("IP1", IP_UID), 0)), gw.LoraOut)
    m = gw.LoraIn("pli", NODE, "IP1", point=(1, 2, 3), uid=IP_UID)
    # Still on Wi-Fi: the radio repeats what the phone says itself.
    early = only(t.from_lora(m, now=gw.LOCAL_SILENT_S - 1))
    assert isinstance(early, gw.Refused)
    later = only(t.from_lora(m, now=gw.LOCAL_SILENT_S + 1))
    assert isinstance(later, gw.TakOut) and later.via == IP_UID
    # The server's copy of it is an echo, not the phone back on Wi-Fi.
    assert t.from_tak(later.xml, gw.LOCAL_SILENT_S + 2) == []
    again = only(t.from_lora(m, now=gw.LOCAL_SILENT_S + 60))
    assert again.via == IP_UID


def test_a_person_back_on_wifi_is_theirs_again() -> None:
    t = tr()
    t.from_tak(pli_xml("IP1", IP_UID), 0)
    m = gw.LoraIn("pli", NODE, "IP1", point=(1, 2, 3), uid=IP_UID)
    gone = gw.LOCAL_SILENT_S + 1
    assert only(t.from_lora(m, now=gone)).via == IP_UID
    t.mesh_eud.pop(IP_UID)  # release_direct: the phone is heard on the server
    back = pli_xml("IP1", IP_UID).replace(b'time="20', b'time="30')
    t.from_tak(back, gone + 5)
    # The radio may not speak for them now: an echo, or a second name.
    out = only(t.from_lora(m, now=gone + 10))
    assert isinstance(out, gw.Refused) or out.via != IP_UID


# ------------------------------------------------------------- edited pins (BB-85)


def noted(note: str, minute: int = 0, uid: str = "pin-1") -> bytes:
    """One pin with a note, as its author sent it at this minute."""
    return (
        pin_xml(uid=uid)
        .replace(b"T19:00:00Z", f"T19:{minute:02d}:00Z".encode())
        .replace(b"</detail>", f"<remarks>{note}</remarks></detail>".encode())
    )


def lora_pin(t: gw.Translator, xml: bytes, now: float) -> object:
    return only(t.from_lora(gw.LoraIn("cot", NODE, "L", cot=xml), now))


def test_an_edited_pin_crosses_both_ways_and_a_repeat_does_not() -> None:
    t = tr()
    assert isinstance(only(t.from_tak(noted("one"), 0)), gw.LoraOut)
    # A LoRa user edits it, seconds later: it reaches the server.
    assert isinstance(lora_pin(t, noted("two", 1), 60), gw.TakOut)
    assert t.from_tak(noted("two", 1), 61) == []  # the server's copy of it
    # Edited again on Wi-Fi: it reaches LoRa.
    assert isinstance(only(t.from_tak(noted("three", 2), 120)), gw.LoraOut)
    for repeat in (noted("one"), noted("two", 1), noted("three", 2)):
        assert isinstance(lora_pin(t, repeat, 130), gw.Refused)
        assert t.from_tak(repeat, 131) == []
    # Put back as it was first: a new version, not a repeat.
    assert isinstance(only(t.from_tak(noted("one", 3), 180)), gw.LoraOut)


def test_a_pin_the_server_wrote_out_differently_is_still_a_repeat() -> None:
    t = tr()
    lora_pin(t, noted("two"), 0)
    ev = gw.parse_cot(noted("two"))
    point = ev.find("point")
    back = dict(reversed(list(point.attrib.items())))
    point.attrib.clear()
    point.attrib.update(back)
    ev.find("detail").text = "\n  "
    assert t.from_tak(gw.ET.tostring(ev), 1) == []


def test_a_pin_over_the_budget_waits_and_only_its_newest_version_goes() -> None:
    t = tr()
    n = 0
    while isinstance(only(t.from_tak(noted("x", uid=f"p{n}"), 0)), gw.LoraOut):
        n += 1
    assert t.waiting_pins(1) == []  # no airtime yet
    t.from_tak(noted("old", 1, "late"), 2)
    t.from_tak(noted("other", 1, "third"), 3)
    t.from_tak(noted("new", 2, "late"), 4)
    out = t.waiting_pins(gw.PIN_WINDOW_S + 1)
    assert [o.uid for o in out] == [f"p{n}", "late", "third"]
    assert b"new" in out[1].cot
    assert t.waiting_pins(gw.PIN_WINDOW_S + 2) == []
    # Sent once: the same version again is a repeat.
    assert t.from_tak(noted("new", 2, "late"), gw.PIN_WINDOW_S + 3) == []


def test_a_waiting_pin_expires_or_gives_way_to_a_newer_one_from_lora() -> None:
    t = tr()
    t.pin_times = [(0, gw.PIN_PACKET_BUDGET)]
    t.from_tak(noted("a", 1, "a"), 0)
    t.from_tak(noted("b", 1, "b"), 0)
    assert isinstance(lora_pin(t, noted("b2", 2, "b"), 1), gw.TakOut)
    assert set(t.pin_waiting) == {"a"}
    assert t.waiting_pins(gw.PIN_WAIT_S + 1) == [] and not t.pin_waiting


def test_pins_can_be_sent_in_the_iphone_form_only() -> None:
    """The same airtime then carries about twice as many."""
    assert only(tr().from_tak(noted("n"), 0)).apps == af.BOTH_APPS
    t = gw.Translator(GW_UID, frozenset({ROOM}), pin_apps=("ios",))
    out = only(t.from_tak(noted("n"), 0))
    ids = iter(range(1, 99)).__next__
    packets = af.outbound(out.cot, ids, out.apps)
    assert len(packets) == 1 and packets[0][0] == af.TYPE_COT
    size = len(gw.zlib.compress(out.cot))
    assert af.packet_count(size, out.apps) == 1 == t.pin_times[0][1]
    assert af.packet_count(size) == 2


def test_the_iphone_only_file_switches_the_form_of_pins(tmp_path: Path) -> None:
    flag = tmp_path / "pins-iphone-only"
    args = types.SimpleNamespace(
        uid=GW_UID,
        room=[ROOM],
        lora_format="tak",
        pli_interval=60.0,
        pins_iphone_only=str(flag),
    )
    g = gw.Gateway(args)
    g.take(noted("n"), "tak")
    assert g.forwarder_out.qsize() == 2
    flag.touch()
    g.take(noted("n", 1, "pin-2"), "tak")
    assert g.forwarder_out.qsize() == 3


def test_a_pin_and_its_edit_cross_from_the_host_to_a_cut_off_node() -> None:
    """In fallback both gateways relay: the host's and the cut-off node's.

    A pin shared on the server reaches a phone on the other node's Wi-Fi, and
    one that phone shares reaches the server.
    """
    host, cut_off = tr(), tr()

    def over(src: gw.Translator, dst: gw.Translator, xml: bytes, t: float) -> object:
        sent = only(src.from_tak(xml, t))
        assert isinstance(sent, gw.LoraOut)
        rx, got = af.Receiver(), []
        for p in af.outbound(sent.cot, lambda: random.getrandbits(24), sent.apps):
            whole = rx.add(p, NODE, t)
            got += [whole.xml] if whole.xml else []
        # It arrives once for each app's form; only the first is relayed.
        first, *rest = [
            only(dst.from_lora(gw.LoraIn("cot", NODE, "L", cot=x), t)) for x in got
        ]
        assert all(isinstance(x, gw.Refused) for x in rest)
        return first

    for i, note in enumerate(("one", "two", "three")):
        down = over(host, cut_off, noted(note, i), 60.0 * i)
        assert isinstance(down, gw.TakOut) and note.encode() in down.xml
        up = over(cut_off, host, noted(note, i, "theirs"), 60.0 * i)
        assert isinstance(up, gw.TakOut) and note.encode() in up.xml


def test_a_radio_with_the_newer_tak_format_is_listed(tmp_path: Path) -> None:
    """B-19: its messages are not read, and nothing said so."""
    from types import SimpleNamespace as NS

    g = gw.Gateway.__new__(gw.Gateway)
    g.a, g.newer = NS(heard=str(tmp_path / "heard.json")), {}
    g.tr = gw.Translator(GW_UID, frozenset({ROOM}))
    g.tr.node_seen = {NODE: ("Ann", "u1", time.monotonic(), False)}
    g.note_newer("!0000beef", {"longName": "Eve"})
    g.note_newer(NODE, {})
    g.note_newer("", {})
    g.write_heard()
    rows = {r["node"]: r for r in json.loads((tmp_path / "heard.json").read_text())}
    assert set(rows) == {NODE, "!0000beef"}
    assert rows["!0000beef"]["callsign"] == "Eve" and rows["!0000beef"]["newer"] is True
    assert rows[NODE]["callsign"] == "Ann" and rows[NODE]["newer"] is True
    g.newer = {}
    g.write_heard()
    assert "newer" not in (tmp_path / "heard.json").read_text()


def _phone(uid: str, north: float, second: int) -> bytes:
    """Return a phone's own position, this many metres north of a fixed place."""
    at = f"2026-12-29T19:{second // 60:02d}:{second % 60:02d}Z"
    return (
        f'<event version="2.0" uid="{uid}" type="a-f-G-U-C" how="m-g" time="{at}" '
        f'start="{at}" stale="{at}"><point lat="{38.03 + north / 111_320}" '
        'lon="-98.02" hae="440" ce="9" le="9"/><detail><takv platform="ATAK-CIV"/>'
        f'<contact callsign="{uid.upper()}" endpoint="*:-1:stcp"/></detail></event>'
    ).encode()


def test_a_team_goes_out_as_one_marker_and_a_walker_as_himself(tmp_path: Path) -> None:
    setting, near = tmp_path / "team.json", tmp_path / "phones.json"
    people = [f"p{n}" for n in range(6)]
    args = types.SimpleNamespace(
        uid=GW_UID,
        room=[ROOM],
        lora_format="tak",
        pli_interval=60.0,
        team_marker=str(setting),
        phones_near=str(near),
    )
    g = gw.Gateway(args)

    def minute(n: int, walker: float) -> list[str]:
        node = {"id": "aaa", "node": "mule-1", "phones": [[p, -50] for p in people]}
        near.write_text(json.dumps({"mono": 60.0 * n, "nodes": [node]}))
        g.load_teams(60.0 * n)
        out = []
        for i, p in enumerate(people):
            north = walker if p == "p5" else float(i)
            for x in g.tr.from_tak(_phone(p, north, 60 * n + i), 60.0 * n + i):
                if isinstance(x, gw.LoraOut):
                    out.append(x.callsign)
        return out

    assert minute(1, 0) == [p.upper() for p in people]  # not chosen: everyone
    setting.write_text('{"on": true, "name": "Fire Team", "leave_m": 20}')
    minute(2, 0)
    assert minute(4, 0) == ["Fire Team 1 (6)"]
    minute(6, 80)
    minute(8, 80)  # the second far reading: from here on they stand apart
    assert sorted(minute(10, 80)) == ["Fire Team 1 (5)", "P5"]
    setting.unlink()
    assert len(minute(12, 0)) == len(people)


def test_a_team_marker_that_comes_back_is_an_echo() -> None:
    assert gw.Translator(GW_UID, frozenset()).is_echo(gw.team_marker.UID_PREFIX + "aaa")


def test_a_repeated_position_keeps_the_time_it_was_heard() -> None:
    """BB-114: a radio silent for 13 minutes was shown as current."""
    g = _bare_gateway()
    p = gw.Proxy("ANDROID-far-1", NODE, "FAR1")
    g.proxies[p.uid] = p
    p.ready.set()

    class Writer:
        def write(self, _data: bytes) -> None:
            pass

        async def drain(self) -> None:
            pass

    p.writer = Writer()
    here = (39.5, -98.5, 1900.0)
    asyncio.run(g.proxy_send(gw.TakOut(b"<event/>", p.uid, p.callsign, here)))
    p.heard -= 780
    # A chat keeps the session open. It says nothing about where they are.
    asyncio.run(g.proxy_send(gw.TakOut(b"<event/>", p.uid, p.callsign)))
    ev = gw.parse_cot(g.proxy_sa(p))
    heard = time.time() - 780
    assert ev.get("time") == ev.get("start")
    assert abs(_epoch(ev.get("time")) - heard) < 5
    assert abs(_epoch(ev.get("stale")) - heard - gw.PROXY_IDLE_S) < 5
    said = time.strftime("%H:%M", time.localtime(heard))
    assert ev.findtext("detail/remarks") == f"via LoRa. Position last heard {said}"
    # One never heard has no time to give, and a new position is still new.
    unknown = gw.parse_cot(g.proxy_sa(gw.Proxy("ANDROID-far-2", NODE, "FAR2")))
    assert abs(_epoch(unknown.get("time")) - time.time()) < 5


def test_the_mules_send_their_own_pins_over_lora() -> None:
    """B-68: the mules were on the Wi-Fi map only, and went stale off it."""
    t = tr()
    place = {"name": "mule-1", "here": True, "live": True, "at": 1_800_000_000}
    place |= {"point": [39.5, -98.5, 1900.0], "phone": "Example", "dbm": -60}
    markers = [gw.build_node_place(box, place, set()) for box in ("980280", "129b03")]
    # Nobody has been heard yet: they may hear the mule before it hears them.
    pins = t.mule_pins(markers, 1000.0)
    assert [(p.kind, p.dest, p.uid) for p in pins] == [
        ("cot", "^all", "fml-mule-980280"),
        ("cot", "^all", "fml-mule-129b03"),
    ]
    ev = gw.parse_cot(pins[0].cot)
    assert ev.find("detail/contact").get("callsign") == "mule-1"
    assert re.fullmatch(r"Near a phone \d\d:\d\d", ev.findtext("detail/remarks"))
    old = gw.build_node_place("129b03", {**place, "live": False, "here": False}, set())
    small = gw.small_mule_pin(gw.parse_cot(old))
    said = time.strftime("%H:%M", time.localtime(place["at"]))
    assert gw.parse_cot(small).findtext("detail/remarks") == f"Last known {said}"
    for body in (small, pins[0].cot):  # one packet for each kind of app
        assert gw.atak_forwarder.packet_count(len(zlib.compress(body))) == 2
    left = _epoch(ev.get("stale")) - time.time()
    assert gw.MULE_PIN_S * 2 < left <= gw.NODE_STALE_S
    assert t.mule_pins(markers, 1000.0 + gw.MULE_PIN_S - 1) == []
    # Behind a pin that waits, and never from what is kept for the others.
    later = 1000.0 + gw.MULE_PIN_S
    t.pin_waiting["x"] = (later, pins[0])
    assert t.mule_pins(markers, later) == []
    t.pin_waiting.clear()
    t.pin_times = [(later, gw.PIN_PACKET_BUDGET - gw.CATCH_UP_RESERVE)]
    assert t.mule_pins(markers, later) == []
    t.pin_times = []
    assert len(t.mule_pins(markers, later)) == len(markers)


def test_a_mule_that_moves_or_someone_new_out_there_brings_the_pins_sooner() -> None:
    """B-70: hourly when still (Program Owner, 2026-12-29), else in 10 minutes."""
    t = tr()

    def pins(lat: float, now: float) -> int:
        place = {"name": "mule-1", "here": True, "live": True, "at": 1_800_000_000}
        place |= {"point": [lat, -98.5, 1900.0], "phone": "Example", "dbm": -60}
        return len(t.mule_pins([gw.build_node_place("980280", place, set())], now))

    soon = gw.MULE_PIN_SOON_S
    assert pins(38.5, 0.0) == 1
    assert pins(38.5005, soon) == 0  # 56 m
    assert pins(38.501, soon - 1) == 0  # 111 m, too soon
    assert pins(38.501, soon) == 1
    radio = gw.LoraIn("text", "!0000000a", "solo", text="hi")
    t.from_lora(radio, soon + 10)
    assert pins(38.501, 2 * soon - 1) == 0
    assert pins(38.501, 2 * soon) == 1
    t.from_lora(radio, 2 * soon + 10)  # heard again: nothing new
    assert pins(38.501, 3 * soon) == 0
    assert pins(38.501, 2 * soon + gw.MULE_PIN_S) == 1


def _epoch(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def test_the_gateways_own_position_is_for_the_server_only() -> None:
    g = gw.Gateway.__new__(gw.Gateway)
    g.a = types.SimpleNamespace(callsign="GW-mule-2", uid="GW-UID")
    ev = gw.parse_cot(g.announce())
    assert [d.attrib for d in ev.iter("dest")] == [{"uid": "GW-UID"}]
    # What makes the server take it for a client is still there.
    assert ev.find("detail/contact") is not None and ev.find("detail/takv") is not None


def test_every_twin_builds_its_gateway_as_the_node_does() -> None:
    """A twin's gateway made without __init__ lacks the state added since (BB-181).

    failover-twin.py sent its first heartbeat into a gateway with no radio queue,
    and failed on GitHub once the queue came in with the radio's thread.
    """
    twins = sorted((_TOOL.parents[1] / "ftx-2027-iec").glob("*.py"))
    assert twins
    bypass = [
        f"{t.name}:{n}"
        for t in twins
        for n, line in enumerate(t.read_text("utf-8").splitlines(), 1)
        if "Gateway.__new__" in line
    ]
    assert bypass == []
