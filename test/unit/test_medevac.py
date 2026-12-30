"""Medevac requests over LoRa: one message and the pin, and nothing cut in silence."""

from __future__ import annotations

import asyncio
import sys
import zlib
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_fml_lora_gw import GW_UID, NODE, ROOM, gw, pin_xml

mv = gw.medevac
UID = "0b5a1c1e-6a52-4c0f-9d3c-2f6f0c1d7a11"
MEDIC = "ANDROID-0123456789abcdef"
#: The attributes as MedicalDetailHandler.java writes them (ATAK-CIV source).
LINES = (
    'casevac="false" title="MED.29.180000" freq="35.50" urgent="2" routine="1" '
    'hoist="true" litter="1" ambulatory="2" security="0" hlz_marking="2" '
    'us_military="1" us_civilian="2" terrain_slope="true" terrain_slope_dir="N"'
)


def request(
    lines: str = LINES, second: int = 0, inside: str = "", note: str = ""
) -> bytes:
    """Return a 9-line as ATAK sends it."""
    at = f"2026-12-29T19:00:{second:02d}.123Z"
    return (
        f'<event version="2.0" uid="{UID}" type="b-r-f-h-c" how="h-g-i-g-o" '
        f'time="{at}" start="{at}" stale="2026-12-30T19:00:00.000Z">'
        '<point lat="39.2" lon="-98.4" hae="439" ce="9" le="9"/><detail>'
        f'<status readiness="true"/><link uid="{MEDIC}" type="a-f-G-U-C" '
        'parent_callsign="DOC" relation="p-p" production_time="x"/>'
        f'<contact callsign="MED.29.180000"/><remarks>{note}</remarks><archive/>'
        f'<_flow-tags_ AndroidMedicalLine="{at}"/><_medevac_ {lines}>{inside}'
        "</_medevac_></detail></event>"
    ).encode()


#: What ATAK 5.5.1 sent for a filled-in 9-line, on an Android emulator (SIMULATED,
#: 2026-12-29). Place, device and name changed.
ATAK_REQUEST = (
    b'<event version="2.0" uid="6f5ccdc9-65ff-46de-88ec-cf8892ac9107" type="b-r-f-h-c" '
    b'time="2026-12-30T01:17:39.392Z" start="2026-12-30T01:17:39.392Z" '
    b'stale="2027-12-30T01:17:39.392Z" how="h-g-i-g-o" access="Undefined">'
    b'<point lat="39.2" lon="-98.4" hae="9999999.0" ce="9999999.0" le="9999999.0"/>'
    b'<detail><status readiness="false"/><archive/><precisionlocation altsrc="???"/>'
    b'<contact callsign="DOC"/><archive/><creator uid="ANDROID-0123456789abcdef" '
    b'callsign="DOC" time="2026-12-30T01:13:27.273Z" type="a-f-G-U-C"/>'
    b'<color argb="-1"/><link uid="ANDROID-0123456789abcdef" '
    b'production_time="2026-12-30T01:13:27.273Z" type="a-f-G-U-C" '
    b'parent_callsign="DOC" relation="p-p"/><_medevac_ terrain_rough="true" '
    b'nonus_civilian="2" us_civilian="2" freq="0.0" convenience="1" '
    b'zone_prot_selection="0" title="MED.29.181327" priority="1" epw="2" hoist="true" '
    b'us_military="1" nonus_military="2" medline_remarks="broken leg" security="0" '
    b'routine="1" equipment_other="true" urgent_surgical="1" hlz_marking="2" '
    b'terrain_slope="true" casevac="false" urgent="2" terrain_slope_dir="N" '
    b'equipment_detail="jaws" child="1"/></detail></event>'
)


def translator(form: str = "tak") -> object:
    """Return a gateway's decisions."""
    return gw.Translator(own_uid=GW_UID, rooms=frozenset({ROOM}), lora_format=form)


def split(actions: list) -> tuple[list, list, list]:
    """Return the messages and pins for LoRa, and what TAK users are told."""
    lora = [a for a in actions if isinstance(a, gw.LoraOut)]
    return (
        [a for a in lora if a.kind in ("chat", "text")],
        [a for a in lora if a.kind == "cot"],
        [a for a in actions if isinstance(a, gw.TakOut)],
    )


def test_a_request_goes_as_one_message_and_its_pin() -> None:
    (chat,), (pin,), told = split(translator().from_tak(request(), 0))
    assert chat.text == (
        "MEDEVAC 39.20000,-98.40000. 2: 35.50. 3: 2 urgent, 1 routine. 4: hoist. "
        "5: 1 litter, 2 walking. 6: no enemy. 7: smoke. 8: 1 coalition mil, "
        "2 coalition civ. "
        "9: slope N"
    )
    assert (chat.callsign, chat.uid, chat.to) == ("DOC", MEDIC, ROOM)
    med = gw.parse_cot(pin.cot).find("detail/_medevac_")
    assert med.get("security") == "0"  # ATAK reads it as a number
    assert med.get("urgent") == "2"
    assert not told


def test_what_atak_really_sends_goes_whole_on_the_pin() -> None:
    (chat,), (pin,), told = split(translator().from_tak(ATAK_REQUEST, 0))
    assert "3: 2 urgent, 1 urgent surgical, 1 priority" in chat.text
    assert "2: " not in chat.text.split("3: ")[0]  # no frequency was set
    assert chat.text.endswith(mv.ON_THE_PIN) and not told
    med = gw.parse_cot(pin.cot).find("detail/_medevac_")
    assert med.get("medline_remarks") == "broken leg" and med.get("child") == "1"
    assert gw.cot_packets(pin) <= 10
    text, left_out = mv.message(
        gw.parse_cot(ATAK_REQUEST), lambda _t: True, on_pin=True
    )
    assert "4: hoist, other, jaws" in text and "9: slope N, rough" in text
    assert text.endswith("broken leg") and not left_out


def test_a_field_this_program_does_not_know_is_shown_by_its_name() -> None:
    (chat,), _, _ = split(translator().from_tak(request(LINES + ' blood="O"'), 0))
    assert chat.text.endswith("blood O")


def test_it_is_sent_once_and_a_change_goes_after_a_pause() -> None:
    t = translator()
    assert t.from_tak(request(), 0)
    assert not t.from_tak(request(), 1)  # the server gives it back
    assert not t.from_tak(request(second=5), 5)  # the same words, sent again
    changed = LINES.replace('urgent="2"', 'urgent="3"')
    assert not split(t.from_tak(request(changed, 9), 9))[0]
    assert not t.medevacs.ready(mv.AGAIN_S - 1)
    chat, pin = t.medevacs.ready(mv.AGAIN_S)
    assert "3 urgent" in chat.text and pin.kind == "cot"


def test_a_long_message_says_that_the_rest_is_on_the_pin() -> None:
    pytest.importorskip("meshtastic")  # it counts real packets
    note = "Two hikers fell by the east gully, one with a broken leg. " * 2
    chats, pins, told = split(translator().from_tak(request(note=note), 0))
    assert chats[0].text.endswith(mv.ON_THE_PIN)
    assert "3: 2 urgent" in chats[0].text
    assert len(gw.encode(chats[0], GW_UID)[0]) <= gw.USABLE_BYTES
    assert "east gully" in pins[0].cot.decode()
    assert not told


def test_what_fits_nowhere_is_told_to_both_sides() -> None:
    words = " ".join(str(n * 7919 % 100003) for n in range(150))
    mist = f'<zMistsMap><zMist title="1" z="{words}" m="" i="" s="" t=""/></zMistsMap>'
    t = translator()
    chats, (pin,), (told,) = split(t.from_tak(request(inside=mist), 0))
    assert chats[0].text.endswith(mv.ASK)
    assert len(zlib.compress(pin.cot)) <= gw.PIN_MAX_ZLIB
    assert told.to_uid == MEDIC and b"ZMIST" in told.xml
    chats, (pin,), (told,) = split(translator().from_tak(request(note=words), 0))
    assert chats[0].text.endswith(mv.ASK) and b"the remarks" in told.xml


def test_the_plain_text_form_says_that_there_is_no_pin() -> None:
    chats, pins, (told,) = split(translator("text").from_tak(request(), 0))
    assert chats[0].kind == "text" and chats[0].text.endswith(mv.ASK)
    assert not pins and b"the pin" in told.xml


def test_the_far_node_shows_it_and_does_not_send_it_back() -> None:
    _, (pin,), _ = split(translator().from_tak(request(), 0))
    far = translator()
    (shown,) = far.from_lora(gw.LoraIn("cot", NODE, "DOC", cot=pin.cot), 0)
    assert isinstance(shown, gw.TakOut)
    assert not far.from_tak(shown.xml, 1)


def test_a_flood_waits_and_none_is_lost() -> None:
    q = mv.Medevacs()
    for n in range(12):
        q.add(f"u{n}", (n,), 11)
    first = q.ready(0)
    assert first == [0, 1, 2, 3, 4]
    assert q.ready(mv.WINDOW_S) == [5, 6, 7, 8, 9]
    assert q.ready(2 * mv.WINDOW_S) == [10, 11]


@pytest.mark.parametrize(
    ("lines", "says"),
    [
        ('security="3"', "6: enemy, need escort"),
        ('security="9"', "6: code 9"),
        ('security="Troops near"', "6: Troops near"),
        ('hlz_marking="4" hlz_other="VS-17"', "7: other, VS-17"),
        ('urgent="0" priority="1"', "3: 1 priority"),
        ("", "MEDEVAC 39.20000,-98.40000"),
    ],
)
def test_each_line_is_put_into_words(lines: str, says: str) -> None:
    text = mv.message(gw.parse_cot(request(lines)), lambda _t: True, on_pin=True)[0]
    assert text.endswith(says)


def gateway(on_air: list, free: int) -> object:
    """Return a gateway whose radio has this many free places."""
    g = gw.Gateway(NS(uid=GW_UID, room=[ROOM], lora_format="tak", pli_interval=60.0))
    g.ch = 0
    g.iface = NS(
        sendData=lambda p, **k: on_air.append(k["priority"]),
        queueStatus=NS(free=free),
    )
    g.radio_sent = gw.time.monotonic()
    return g


def test_it_goes_ahead_of_chat_and_pins_and_behind_an_emergency() -> None:
    pytest.importorskip("meshtastic")  # it counts real packets
    on_air: list = []
    g = gateway(on_air, free=0)
    chats, pins, _ = split(g.tr.from_tak(request(), 0))
    alarm = gw.LoraOut("cot", "^all", "A", uid="a", cot=pin_xml(), urgent=True)
    g.lora_send(gw.LoraOut("chat", "^all", "BOB", to=ROOM, text="hi", uid="b"))
    g.lora_send(gw.LoraOut("cot", "^all", "Pin", uid="p", cot=pin_xml()))
    for out in (*chats, *pins, alarm):
        g.lora_send(out)
    g.iface.queueStatus.free = 16
    g.send_held(gw.time.monotonic())
    assert on_air == [gw.PRIORITY_MEDEVAC, gw.PRIORITY_CHAT]
    ranks = []
    while not g.forwarder_out.empty():
        ranks.append(g.forwarder_out.get_nowait()[0])
    assert ranks == sorted(ranks) and set(ranks) == {0, 1, 2}


def test_a_full_radio_never_makes_it_too_old_or_pushes_it_out() -> None:
    pytest.importorskip("meshtastic")  # it counts real packets
    on_air: list = []
    g = gateway(on_air, free=0)
    g.lora_send(split(g.tr.from_tak(request(), 0))[0][0])
    for n in range(gw.QUEUE_MAX + 3):
        g.lora_send(gw.LoraOut("chat", "^all", "BOB", to=ROOM, text=str(n), uid="b"))
    g.send_held(gw.time.monotonic() + 2 * gw.QUEUE_AGE_S)
    assert [gw.urgency(h) for h in g.for_radio] == [gw.PRIORITY_MEDEVAC]


def test_its_pin_takes_places_that_pins_must_leave() -> None:
    on_air: list = []
    g = gateway(on_air, free=gw.PIN_LEAVES)

    async def run() -> None:
        g.lora_send(gw.LoraOut("cot", "^all", "Pin", uid="p", cot=pin_xml()))
        task = asyncio.create_task(g.forwarder_send())
        await asyncio.sleep(0.05)
        assert not on_air
        g.lora_send(split(g.tr.from_tak(request(), 0))[1][0])
        await asyncio.sleep(gw.RADIO_POLL_S * 2)
        task.cancel()

    asyncio.run(run())
    assert on_air and set(on_air) == {gw.PRIORITY_MEDEVAC}
