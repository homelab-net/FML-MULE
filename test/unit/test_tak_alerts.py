"""Emergency alerts over LoRa: raised once, cancelled for good, ahead of the rest."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_fml_lora_gw import GW_UID, NODE, ROOM, gw, pin_xml

ta = gw.tak_alerts


UID = "ANDROID-0123456789abcdef-9-1-1"
RAISE, CANCEL = "b-a-o-tbl", "b-a-o-can"


def alert(
    typ: str = RAISE,
    second: int = 0,
    uid: str = UID,
    lat: str = "38.03",
    more: str = "",
) -> bytes:
    """Return an alert as TAK sends it: a raise has a type, its end has cancel."""
    how = 'cancel="true"' if typ == CANCEL else 'type="911 Alert"'
    at = f"2026-12-29T19:00:{second:02d}.123Z"
    return (
        f'<event version="2.0" uid="{uid}" type="{typ}" how="m-g" time="{at}" '
        f'start="{at}" stale="2026-12-29T19:10:00.000Z"><point lat="{lat}" '
        'lon="-98.02" hae="439" ce="9" le="9"/><detail>'
        f'<link uid="{uid[:-6]}" type="a-f-G-U-C" relation="p-p"/>'
        f'<contact callsign="BRAVO-Alert"/><emergency {how}>BRAVO</emergency>{more}'
        "<_flow-tags_ x='1'/></detail></event>"
    ).encode()


#: What ATAK 5.5.1 sent for a 911 Alert and its end, once each and with a stale time
#: of 10 s, on an Android emulator (SIMULATED, 2026-12-29). The number in the uid is
#: the emulator's: ATAK builds the uid from the phone's own number. Place and device
#: changed.
ATAK_HEAD = (
    '<?xml version="1.0" encoding="utf-8"?>\n<event access="Undefined" how="m-g" '
    'stale="2026-12-29T09:5{0}.571Z" start="2026-12-29T09:5{1}.571Z" '
    'time="2026-12-29T09:5{1}.571Z" type="{2}" uid="15551234567-9-1-1" version="2.0">'
    '<point ce="5.0" hae="-29.376" lat="38.03" le="9999999.0" lon="-98.02"/><detail>'
)
ATAK_RAISE = (
    ATAK_HEAD.format("1:32", "1:22", RAISE)
    + '<link relation="p-p" type="a-f-G-U-C" uid="ANDROID-0123456789abcdef"/>'
    '<contact callsign="rescue1-Alert"/><emergency type="911 Alert">rescue1'
    "</emergency></detail></event>"
).encode()
ATAK_CANCEL = (
    ATAK_HEAD.format("2:27", "2:17", CANCEL)
    + '<emergency cancel="true">rescue1</emergency></detail></event>'
).encode()


ITAK_HEAD = (
    b'<event version="2.0" uid="D5-9-1-1" type="b-a-o-opn" how="m-g"'
    b' time="2026-12-30T19:47:22Z" start="2026-12-30T19:47:22Z"'
    b' stale="2026-12-31T01:49:22Z"><point lat="39.2" lon="-98.4" hae="0.0"'
    b' ce="0.0" le="0.0"/><detail><contact callsign="ALPHA.In Contact-Alert"/>'
)
ITAK_RAISE = ITAK_HEAD + (
    b'<emergency type="In Contact">ALPHA</emergency></detail></event>'
)
ITAK_CANCEL = ITAK_HEAD + b'<emergency cancel="true">ALPHA</emergency></detail></event>'


def translator() -> object:
    """Return a gateway's decisions."""
    return gw.Translator(own_uid=GW_UID, rooms=frozenset({ROOM}))


def heard(t: object, xml: bytes, now: float) -> list:
    """Give a gateway an alert from LoRa; return what goes on to TAK."""
    out = t.from_lora(gw.LoraIn("cot", NODE, "BRAVO", cot=xml), now)
    return [x for x in out if isinstance(x, gw.TakOut)]


def sent(t: object, xml: bytes, now: float) -> list:
    """Give a gateway an alert from TAK; return what goes on the air at once."""
    return [x for x in t.from_tak(xml, now) if isinstance(x, gw.LoraOut)]


def test_an_alert_crosses_with_its_name_and_place() -> None:
    here, there = translator(), translator()
    (out,) = sent(here, alert(), 0)
    assert out.urgent
    (got,) = heard(there, out.cot, 1)
    ev = gw.parse_cot(got.xml)
    assert (ev.get("type"), ev.get("uid")) == (RAISE, UID)
    assert ev.find("point").get("lat") == "38.03"
    assert ev.find("detail/contact").get("callsign") == "BRAVO-Alert"
    assert ev.find("detail/emergency").text == "BRAVO"


def test_what_atak_really_sends_crosses_and_ends() -> None:
    here, there = translator(), translator()
    (out,) = sent(here, ATAK_RAISE, 0)
    (got,) = heard(there, out.cot, 60)  # only the last sending arrived
    ev = gw.parse_cot(got.xml)
    assert ev.get("uid") == "15551234567-9-1-1" and ev.get("type") == RAISE
    assert ev.find("detail/link").get("uid") == "ANDROID-0123456789abcdef"
    assert ev.find("detail/emergency").text == "rescue1"
    (stop,) = sent(here, ATAK_CANCEL, 55)
    (end,) = heard(there, stop.cot, 61)
    assert ta.is_cancel(gw.parse_cot(end.xml))


def test_what_itak_really_sends_crosses_and_ends() -> None:
    # iTAK 2.12.3, 2026-12-30: the end keeps the type and the TIME of the raise.
    here, there = translator(), translator()
    raised = sent(here, ITAK_RAISE, 0) + here.alerts.ready(15)
    ended = sent(here, ITAK_CANCEL, 20) + here.alerts.ready(35)
    assert len(raised) == len(ended) == 2
    shown = [heard(there, out.cot, 21 + n) for n, out in enumerate(raised + ended)]
    assert [len(x) for x in shown] == [1, 0, 1, 0]
    assert b'cancel="true"' in shown[2][0].xml
    # A raise that comes late does not open it again; the next emergency does.
    assert heard(there, raised[0].cot, 40) == []
    again = ITAK_RAISE.replace(b"19:47:22", b"19:49:54")
    assert len(heard(there, again, 50)) == 1


def test_each_state_is_sent_three_times_and_shown_once() -> None:
    here, there = translator(), translator()
    out = sent(here, alert(), 0)
    for now in range(1, 200):
        out += here.alerts.ready(now)
    assert len(out) == 1 + len(ta.AGAIN_S)
    assert len([x for o in out for x in heard(there, o.cot, 5)]) == 1


def test_a_cancel_replaces_the_repeats_and_a_late_raise_cannot_undo_it() -> None:
    here, there = translator(), translator()
    (first,) = sent(here, alert(), 0)
    (stop,) = sent(here, alert(CANCEL, 5), 5)
    later = [o for now in range(6, 200) for o in here.alerts.ready(now)]
    assert later and all(b"cancel" in o.cot for o in later)
    assert len(heard(there, stop.cot, 6)) == 1
    assert heard(there, first.cot, 7) == []  # a repeat that was held up
    assert len(heard(there, alert(RAISE, 30), 30)) == 1  # raised again


def test_a_phone_that_keeps_repeating_does_not_fill_the_air() -> None:
    t = translator()
    out = []
    for now in range(300):
        out += sent(t, alert(second=now % 60, lat=f"38.{now:03d}"), now)
        out += t.alerts.ready(now)
    assert len(out) <= 1 + len(ta.AGAIN_S) + 300 // ta.KEEP_S
    assert b'lat="38.0' in out[1].cot and out[1].cot != out[0].cot  # the newest place


def test_an_alert_from_lora_is_not_sent_back() -> None:
    t = translator()
    assert heard(t, alert(), 0)
    assert sent(t, alert(), 1) == [] and t.alerts.ready(100) == []


def test_an_iphones_contact_address_does_not_lose_its_alert() -> None:
    # The Meshtastic app put this address on an iPhone's pins (bench, 2026-12-28).
    address = b'callsign="BRAVO-Alert" endpoint="0.0.0.0:4242:tcp"'
    xml = alert().replace(b'callsign="BRAVO-Alert"', address)
    (got,) = heard(translator(), xml, 0)
    assert "endpoint" not in gw.parse_cot(got.xml).find("detail/contact").attrib


def test_an_alert_with_much_attached_still_fits() -> None:
    more = "<remarks>" + " ".join(str(n * 7919) for n in range(900)) + "</remarks>"
    (out,) = sent(translator(), alert(more=more), 0)
    assert len(gw.zlib.compress(out.cot)) <= gw.PIN_MAX_ZLIB
    assert b"BRAVO-Alert" in out.cot


def test_alerts_do_not_wait_for_the_pins_airtime() -> None:
    t = translator()
    for n in range(60):
        t.from_tak(pin_xml(f"pin-{n}"), 0)
    assert t.pin_waiting
    assert len(sent(t, alert(), 0)) == 1


def test_made_up_alerts_have_an_end_but_none_is_lost() -> None:
    t = translator()
    uids = [f"ANDROID-{n:016x}-9-1-1" for n in range(100)]
    now_out = [o for u in uids for o in sent(t, alert(uid=u), 0)]
    assert 0 < len(now_out) < 100
    names = {o.uid for o in now_out}
    for now in range(1, 7200, 5):
        names |= {o.uid for o in t.alerts.ready(now)}
    assert names == set(uids)


@pytest.mark.parametrize("bad", [b'time="soon"', b'time=""'])
def test_an_alert_without_a_usable_time_from_lora_is_refused(bad: bytes) -> None:
    xml = alert().replace(b'time="2026-12-29T19:00:00.123Z"', bad, 1)
    assert heard(translator(), xml, 0) == []


def test_an_alert_whose_phone_has_no_usable_time_still_goes() -> None:
    xml = alert().replace(b'time="2026-12-29T19:00:00.123Z"', b'time="soon"', 1)
    here, there = translator(), translator()
    (out,) = sent(here, xml, 0)
    assert len(heard(there, out.cot, 1)) == 1


def test_a_clock_put_back_does_not_silence_a_person_for_long() -> None:
    t = translator()
    sent(t, alert(CANCEL, 50), 0)
    assert len(sent(t, alert(RAISE, 10), ta.FORGET_S + 1)) == 1


def test_a_geofence_or_other_alarm_is_not_an_emergency() -> None:
    assert sent(translator(), alert("b-a-g"), 0) == []


def test_an_alert_passes_waiting_pins_and_uses_the_radios_reserve() -> None:
    g = gw.Gateway(NS(uid=GW_UID, room=[ROOM], lora_format="tak", pli_interval=60.0))
    g.ch = 0
    on_air: list = []
    # Only the reserve is left, and it was used a moment ago.
    g.iface = NS(
        sendData=lambda p, **k: on_air.append((p, k)),
        queueStatus=NS(free=gw.RADIO_RESERVE),
    )
    g.radio_sent = gw.time.monotonic()

    async def run() -> None:
        for n in range(5):
            g.lora_send(gw.LoraOut("cot", "^all", "Pin", uid=f"p{n}", cot=pin_xml()))
        task = asyncio.create_task(g.forwarder_send())
        await asyncio.sleep(0.05)
        assert not on_air  # a pin leaves the reserve alone
        (out,) = sent(g.tr, alert(), 0)
        g.lora_send(out)
        await asyncio.sleep(gw.RADIO_POLL_S * 2)
        task.cancel()

    asyncio.run(run())
    ((_, how), *_) = on_air
    assert how["priority"] == gw.ALERT_PRIORITY


def test_the_cancel_takes_the_place_of_what_still_waits() -> None:
    g = gw.Gateway(NS(uid=GW_UID, room=[ROOM], lora_format="tak", pli_interval=60.0))

    def waiting(xml: bytes) -> set[bytes]:
        (out,) = sent(g.tr, xml, 0)
        g.lora_send(out)
        return {item[2] for item in g.forwarder_out._queue}

    g.lora_send(gw.LoraOut("cot", "^all", "Pin", uid="p", cot=pin_xml()))
    others = waiting(alert(uid="other-9-1-1"))
    raised = waiting(alert()) - others
    after = waiting(alert(CANCEL, 1))
    assert raised
    assert others <= after  # the pin and the other person's emergency still wait
    assert not raised & after
    assert after - others  # the cancel


def test_only_an_emergency_takes_the_last_free_place_at_once() -> None:
    g = gw.Gateway(NS(uid=GW_UID, room=[ROOM], lora_format="tak", pli_interval=60.0))
    g.radio_sent, g.iface = 0.0, NS(queueStatus=NS(free=1))
    assert g.radio_room(gw.RADIO_RETRY_S, 0)
    assert not g.radio_room(gw.RADIO_RETRY_S)
    assert g.radio_room(gw.LAST_PLACE_S)  # an old report must not stop it for good
    g.iface.queueStatus.free = 0
    assert not g.radio_room(gw.LAST_PLACE_S, 0)


def test_the_radio_sends_an_emergency_then_chat_then_positions_then_pins() -> None:
    order = (
        gw.ALERT_PRIORITY,
        gw.PRIORITY_CHAT,
        gw.PRIORITY_POSITION,
        gw.PRIORITY_PIN,
    )
    assert list(order) == sorted(set(order), reverse=True)
    # And each leaves more of the radio's places to those ahead of it.
    assert 0 < gw.RADIO_RESERVE < gw.PIN_LEAVES


# The answer to an emergency from LoRa (FINAL-SPRINT.md, part 1) ----------------


def answers(actions: list) -> list:
    """Return the answers among what a gateway does with one message."""
    return [a for a in actions if isinstance(a, gw.LoraOut) and a.answer]


def from_radio(t: object, xml: bytes, now: float) -> list:
    """Give a gateway what an iPhone's own radio sends; return all it does."""
    return t.from_lora(gw.LoraIn("cot", NODE, "ALPHA radio", cot=xml), now)


def test_itaks_emergency_and_its_end_are_each_answered_once() -> None:
    t = translator()
    t.own_name = "mule-1"
    raised = from_radio(t, ITAK_RAISE, 1)
    (answer,) = answers(raised)
    assert len([a for a in raised if isinstance(a, gw.TakOut)]) == 1  # it is raised
    assert (answer.kind, answer.dest, answer.to) == ("chat", NODE, "ALPHA")
    assert (
        answer.text == "mule-1 received your emergency. This is not a promise of help."
    )
    assert gw.priority_of(answer) == gw.PRIORITY_ANSWER
    assert answers(from_radio(t, ITAK_RAISE, 2)) == []  # heard again: no second
    ended = from_radio(t, ITAK_CANCEL, 30)
    assert ta.is_cancel(gw.parse_cot(ended[0].xml))  # it is ended
    (end,) = answers(ended)
    assert (
        end.text == "mule-1 received the end of your emergency." and end.to == "ALPHA"
    )
    assert answers(from_radio(t, ITAK_CANCEL, 31)) == []
    # The next emergency from the same phone is answered again.
    again = ITAK_RAISE.replace(b"19:47:22", b"19:49:54")
    assert len(answers(from_radio(t, again, 60))) == 1


def test_atak_emergency_is_answered_by_the_persons_callsign() -> None:
    t = translator()
    (answer,) = answers(from_radio(t, ATAK_RAISE, 1))
    assert answer.to == "rescue1" and answer.text.startswith(t.own_name)
    assert ta.person(gw.parse_cot(ITAK_RAISE)) == "ALPHA"
    bare = gw.parse_cot(ITAK_RAISE)
    bare.find("detail/emergency").text = None
    assert ta.person(bare) == "ALPHA"  # from "ALPHA.In Contact-Alert"


def test_an_emergency_from_tak_gets_no_answer_on_lora() -> None:
    assert answers(translator().from_tak(ITAK_RAISE, 0)) == []


def test_the_answer_goes_behind_emergencies_and_ahead_of_chat() -> None:
    pytest.importorskip("meshtastic")  # encode() needs it (BB-170)
    assert gw.ALERT_PRIORITY > gw.PRIORITY_ANSWER > gw.PRIORITY_MEDEVAC
    assert gw.PRIORITY_MEDEVAC > gw.PRIORITY_CHAT
    g = gw.Gateway(NS(uid=GW_UID, room=[ROOM], lora_format="tak", pli_interval=60.0))
    asked: list[int] = []
    status = NS(free=0)
    g.iface = NS(
        queueStatus=status, sendData=lambda _p, priority, **_: asked.append(priority)
    )
    g.ch = 0
    g.lora_send(gw.LoraOut("chat", "^all", "BRAVO", to=ROOM, text="hello", uid="b"))
    (answer,) = answers(from_radio(g.tr, ITAK_RAISE, 1))
    g.lora_send(answer)
    status.free = 16
    g.send_held(g.for_radio[0][0])
    assert asked == [gw.PRIORITY_ANSWER, gw.PRIORITY_CHAT]
    assert len(gw.encode(answer, GW_UID)[0]) <= gw.USABLE_BYTES


def test_a_node_that_relayed_it_gives_the_answer_to_the_phone() -> None:
    """The emergency came from a phone on the other node's Wi-Fi, by its radio."""
    there = translator()
    there.from_tak(gw.build_pli("ALPHA", "ALPHA-uid", (39.2, -98.4, 0.0)), 0)
    (answer,) = answers(from_radio(translator(), ITAK_RAISE, 1))
    told = there.from_lora(
        gw.LoraIn("chat", "!0000beef", answer.callsign, to=answer.to, text=answer.text),
        2,
    )
    (chat,) = [a for a in told if isinstance(a, gw.TakOut)]
    assert chat.to_uid == "ALPHA-uid" and b"not a promise of help" in chat.xml


def test_the_log_marks_an_answer_so_the_validation_can_count_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """BB-171: V-17 counts answers in the journal; a chat is not an answer."""
    pytest.importorskip("meshtastic")
    g = gw.Gateway(NS(uid=GW_UID, room=[ROOM], lora_format="tak", pli_interval=60.0))
    g.iface = NS(queueStatus=NS(free=16), sendData=lambda *_a, **_k: None)
    g.ch = 0
    (answer,) = answers(from_radio(g.tr, ITAK_RAISE, 1))
    capsys.readouterr()
    g.lora_send(gw.LoraOut("chat", "^all", "BRAVO", to=ROOM, text="hello", uid="b"))
    g.lora_send(answer)
    sent = [
        json.loads(line)
        for line in capsys.readouterr().out.splitlines()
        if '"tak->lora"' in line
    ]
    assert [r.get("answer", False) for r in sent] == [False, True]
