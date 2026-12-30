"""Tests for people off the Wi-Fi with their own radio (FTX backlog B-53, B-54).

The rules are in test/bench/remote_users.py; the gateway that uses them is
test/bench/fml-lora-gw.py, driven here with no radio and no socket.
"""

from __future__ import annotations

import asyncio
import importlib.util
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_BENCH = Path(__file__).resolve().parents[2] / "test" / "bench"
_SPEC = importlib.util.spec_from_file_location("gw_remote", _BENCH / "fml-lora-gw.py")
assert _SPEC is not None and _SPEC.loader is not None
gw = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = gw
_SPEC.loader.exec_module(gw)
ru = gw.remote_users

ROOM = gw.ALL_CHAT
ME, NODE, OTHER = "!172ab0c8", "!22509c08", "!0000beef"
ALPHA, BRAVO = "uid-alpha", "uid-bravo"
PHONE = "0A1B2C3D-0000-0000-0000-0123456789AB"
POINT = (1.0, 2.0, 3.0)


def gateway() -> object:
    return gw.Translator("gw", frozenset({ROOM}), "tak", 60.0)


def pin(uid: str, typ: str = "b-m-p-s-m", contact: str = "", note: str = "") -> bytes:
    return (
        f'<event version="2.0" uid="{uid}" type="{typ}" how="h-g-i-g-o" '
        'time="2026-12-28T19:00:00Z" start="2026-12-28T19:00:00Z" '
        'stale="2027-12-28T19:00:00Z"><point lat="1" lon="2" hae="0" ce="9" le="9"/>'
        f'<detail><contact callsign="{uid}"{contact}/><remarks>{note}</remarks>'
        "</detail></event>"
    ).encode()


def deleted(uid: str) -> bytes:
    return (
        '<event version="2.0" uid="x" type="t-x-d-d" how="m-g" '
        'time="2026-12-28T19:00:00Z" start="2026-12-28T19:00:00Z" '
        'stale="2027-12-28T19:00:00Z"><point lat="0" lon="0" hae="0" ce="9" le="9"/>'
        f'<detail><link uid="{uid}" relation="p-p" type="none"/></detail></event>'
    ).encode()


def seen_on_wifi(t: object, uid: str, name: str, now: float = 0.0) -> None:
    t.from_tak(gw.build_pli(name, uid, POINT), now)


def by_radio(now: float, uid: str = PHONE) -> tuple:
    return gw.LoraIn("pli", NODE, "EXAMPLE", point=POINT, uid=uid), now


def write_to(t: object, sender: str, uid: str, to_uid: str, text: str) -> list:
    return t.from_tak(gw.build_geochat(sender, uid, "Radio", to_uid, text), 0)


def radio_says(text: str, direct: bool = False, node: str = NODE) -> object:
    return gw.LoraIn("text", node, "Radio", text=text, direct=direct)


def plain_radio(t: object) -> str:
    """Return the uid TAK sees for a radio that has said hello on the channel."""
    (hello,) = t.from_lora(radio_says("hello"), 0)
    return hello.via


# ---- messages to and from someone with only a radio (B-53) ------------------


def test_a_tak_user_writes_to_a_plain_radio_in_text_it_can_show() -> None:
    """In TAK's own format the Meshtastic app shows nothing."""
    t = gateway()
    seen_on_wifi(t, ALPHA, "ALPHA")
    (out,) = write_to(t, "ALPHA", ALPHA, plain_radio(t), "where are you?")
    assert (out.kind, out.dest, out.text) == ("text", NODE, "where are you?")


def test_a_radio_with_a_tak_app_still_gets_the_tak_format() -> None:
    t = gateway()
    t.from_lora(*by_radio(0))
    (out,) = write_to(t, "ALPHA", ALPHA, PHONE, "hi")
    assert (out.kind, out.dest) == ("chat", NODE)


def test_a_direct_reply_goes_to_the_one_who_wrote_and_not_to_everyone() -> None:
    t = gateway()
    seen_on_wifi(t, ALPHA, "ALPHA")
    write_to(t, "ALPHA", ALPHA, plain_radio(t), "where are you?")
    (out,) = t.from_lora(radio_says("by the creek", direct=True))
    assert isinstance(out, gw.TakOut) and out.to_uid == ALPHA
    assert b"by the creek" in out.xml and ROOM.encode() not in out.xml


def test_with_two_writers_the_reply_has_to_name_one() -> None:
    t = gateway()
    for name, uid in (("ALPHA", ALPHA), ("BRAVO", BRAVO)):
        seen_on_wifi(t, uid, name)
        write_to(t, name, uid, plain_radio(t), "status?")
    (unclear,) = t.from_lora(radio_says("fine", direct=True))
    assert (unclear.kind, unclear.dest) == ("text", NODE)
    assert "ALPHA, BRAVO" in unclear.text
    (named,) = t.from_lora(radio_says("bravo: fine", direct=True))
    assert named.to_uid == BRAVO and b">fine<" in named.xml


def test_a_direct_message_for_nobody_is_answered_once_a_minute() -> None:
    t = gateway()
    (first,) = t.from_lora(radio_says("anyone?", direct=True), 100)
    assert (first.kind, first.dest, first.text) == ("text", NODE, ru.NOBODY)
    (again,) = t.from_lora(radio_says("anyone?", direct=True), 130)
    assert isinstance(again, gw.Refused)
    assert isinstance(t.from_lora(radio_says("?", direct=True), 161)[0], gw.LoraOut)


def test_a_reply_after_an_hour_or_to_someone_gone_is_not_delivered() -> None:
    r = ru.Replies()
    r.sent(NODE, ALPHA, "ALPHA", 0)
    assert r.route(NODE, "hi", ru.REPLY_WINDOW_S - 1).uid == ALPHA
    assert r.route(NODE, "hi", ru.REPLY_WINDOW_S).notice == ru.NOBODY
    t = gateway()  # ALPHA wrote and was never seen on this side
    write_to(t, "ALPHA", ALPHA, plain_radio(t), "hi")
    t.roster.clear()
    (out,) = t.from_lora(radio_says("hi", direct=True))
    assert (out.kind, out.text) == ("text", ru.GONE)


def test_a_colon_in_a_message_to_one_person_is_only_a_colon() -> None:
    r = ru.Replies()
    r.sent(NODE, ALPHA, "ALPHA", 0)
    assert r.route(NODE, "ETA: 5 min", 1) == ru.Reply(ALPHA, "ETA: 5 min")
    assert r.route(OTHER, "hi", 1).uid == ""  # another radio's writers are not its


@pytest.mark.parametrize(("to", "pki"), [(ME, True), (ME, False), ("^all", False)])
def test_decode_tells_a_direct_text_from_one_on_the_channel(to: str, pki: bool) -> None:
    packet = {
        "fromId": NODE,
        "toId": to,
        "channel": 0,
        "pkiEncrypted": pki,
        "decoded": {"portnum": "TEXT_MESSAGE_APP", "text": "hi"},
    }
    m = gw.decode(packet, 0, ME)
    assert m is not None and m.direct == (to == ME)


# ---- friendly markers -------------------------------------------------------


def test_a_friendly_marker_from_an_iphones_radio_is_a_marker() -> None:
    """The app writes the same address on every event it passes on."""
    app = f' endpoint="{gw.APP_ENDPOINT}"'
    marker = pin("m-1", "a-f-G-U-C", app)
    (out,) = gateway().from_lora(gw.LoraIn("cot", NODE, "L", cot=marker))
    assert isinstance(out, gw.TakOut) and b"endpoint" not in out.xml


def test_a_person_is_still_refused_as_a_marker() -> None:
    app = f' endpoint="{gw.APP_ENDPOINT}"'
    other = pin("m-1", "a-f-G-U-C", ' endpoint="10.77.0.50:4242:tcp"')
    t = gateway()
    seen_on_wifi(t, ALPHA, "ALPHA")
    for bad in (other, pin(ALPHA, "a-f-G-U-C", app), gw.build_pli("A", "u", POINT)):
        (out,) = t.from_lora(gw.LoraIn("cot", NODE, "L", cot=bad))
        assert isinstance(out, gw.Refused)


# ---- pins missed by someone who left (B-54) ---------------------------------


def test_someone_who_goes_remote_gets_the_pins_they_missed() -> None:
    t = gateway()
    seen_on_wifi(t, PHONE, "EXAMPLE", 100)
    t.from_tak(pin("before"), 50)
    t.from_tak(pin("after-1"), 200)
    t.from_tak(pin("after-2"), 300)
    assert t.waiting_pins(301) == []
    t.from_lora(*by_radio(1000))
    assert [p.uid for p in t.waiting_pins(1001)] == ["after-2", "after-1"]
    t.from_lora(*by_radio(1060))
    assert t.waiting_pins(1061) == []  # still away: once is enough


def test_someone_never_on_the_wifi_gets_two_hours_and_ten_pins() -> None:
    c = ru.CatchUp()
    c.note("old", "old", 0)
    for i in range(12):
        c.note(f"p{i}", i, 1000 + i)
    assert c.left(None, ru.CATCH_UP_AGE_S + 1) == ru.CATCH_UP_PINS
    assert c.queue[0] == "p11" and "old" not in c.queue and "p1" not in c.queue


def test_a_second_person_who_leaves_later_gets_them_too() -> None:
    c = ru.CatchUp()
    c.note("p", "p", 100)
    assert c.left(None, 200) == 1
    c.took(210)
    assert c.left(205, 300) == 0  # had it on the Wi-Fi
    assert c.left(90, 300) == 0  # it went out again after they left
    c.again["p"] = 80
    assert c.left(90, 300) == 1


def test_new_pins_go_before_missed_ones_and_keep_some_airtime() -> None:
    t = gateway()
    for i in range(10):
        body = pin(f"p{i}", note=random.Random(i).randbytes(60).hex())  # noqa: S311
        t.catch_up.note(
            f"p{i}", gw.LoraOut("cot", "^all", "x", uid=f"p{i}", cot=body), 0
        )
    t.from_lora(*by_radio(10))
    first = t.waiting_pins(11)
    used = sum(n for _, n in t.pin_times)
    assert first and used <= gw.PIN_PACKET_BUDGET - gw.CATCH_UP_RESERVE
    (new,) = t.from_tak(pin("new"), 12)
    assert isinstance(new, gw.LoraOut)  # room was kept for it
    later = t.waiting_pins(12 + gw.PIN_WINDOW_S)
    assert later and not {p.uid for p in later} & {p.uid for p in first}


def test_a_deleted_pin_is_not_sent_again() -> None:
    t = gateway()
    t.from_tak(pin("gone"), 1)
    t.from_tak(pin("kept"), 2)
    assert t.from_tak(deleted("gone"), 3) == []
    t.from_lora(*by_radio(10))
    assert [p.uid for p in t.waiting_pins(11)] == ["kept"]


def test_an_edit_replaces_the_version_waiting_to_go_again() -> None:
    t = gateway()
    t.from_tak(pin("p", note="old"), 1)
    t.from_lora(*by_radio(10))
    t.from_tak(pin("p", note="new"), 11)
    assert t.catch_up.queue == []  # the edit has just gone to everyone
    assert b"new" in t.catch_up.pins["p"][1].cot


def test_a_pin_from_one_remote_user_reaches_the_next_one_to_leave() -> None:
    t = gateway()
    t.from_lora(gw.LoraIn("cot", OTHER, "L", cot=pin("theirs")), 1)
    t.from_lora(*by_radio(10))
    assert [p.uid for p in t.waiting_pins(11)] == ["theirs"]


# ---- the gateway itself -----------------------------------------------------


def test_a_standby_tells_the_sender_and_a_notice_carries_no_name() -> None:
    """A reply to the standby's radio vanished with no word (bench, 2026-12-28)."""
    pytest.importorskip("meshtastic")
    g = gw.Gateway(
        SimpleNamespace(uid="gw", room=[ROOM], lora_format="tak", pli_interval=60.0)
    )
    sent: list[gw.LoraOut] = []
    g.lora_send = sent.append
    g.relaying = lambda: False

    async def run() -> None:
        inbox: asyncio.Queue = asyncio.Queue()
        for m in (radio_says("hi", direct=True), radio_says("hi")):
            inbox.put_nowait(m)
        task = asyncio.create_task(g.pump_lora(inbox))
        await asyncio.sleep(0.05)
        task.cancel()

    asyncio.run(run())
    assert [(o.dest, o.text) for o in sent] == [(NODE, ru.STANDBY)]
    assert g.stats["standby_dropped"] == 2
    assert gw.encode(sent[0], "gw")[0] == ru.STANDBY.encode()
