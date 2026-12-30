"""Medevac requests from TAK over LoRa: one short message and the pin itself.

ATAK's 9-line is a CoT marker of type ``b-r-f-h-c`` with a ``_medevac_`` detail
(MedicalDetailHandler.java, ATAK-CIV source). It goes behind emergencies and ahead
of chat, once. A LoRa packet is small, so a long one loses its remarks first, and
both sides are told: a request that is shortened without a word is worse than none.

A pure state machine, as the gateway's Translator is: no radio, no clock of its own.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Generic, TypeVar

TYPE = "b-r-f-h-c"
DETAIL = "_medevac_"
#: A changed request goes again, but not sooner than this after the last one.
AGAIN_S = 30.0
#: Packets in WINDOW_S. One request takes up to 11, so this is five of them, about
#: 15 % of the channel at LongFast. It stops only a flood; the rest wait their turn.
WINDOW_S = 600.0
PACKETS_MAX = 55
#: Put at the end of the message when something did not fit.
ON_THE_PIN = " (MORE ON THE PIN)"
ASK = " (NOT ALL FITTED: ASK)"
TOO_LONG = (
    "Your medevac request went over the radio link without: {}. Send that in a chat."
)
#: Details the pin keeps. ATAK draws the marker from its type.
KEEP_DETAIL = ("link", "contact", "remarks", DETAIL)

#: Line 6 and line 7 are places in ATAK's lists (res/values/arrays.xml and
#: strings.xml), so 0 is a real answer: no enemy, and panels.
SECURITY = ("no enemy", "possible enemy", "enemy, caution", "enemy, need escort")
MARKING = ("panels", "pyro", "smoke", "not marked", "other")
COUNTS = {
    # ATAK 5.5.1 has the second and the last, which the published source does not.
    "3": (
        ("urgent", "urgent"),
        ("urgent_surgical", "urgent surgical"),
        ("priority", "priority"),
        ("routine", "routine"),
        ("convenience", "convenience"),
    ),
    "5": (("litter", "litter"), ("ambulatory", "walking")),
    "8": (
        ("us_military", "coalition mil"),
        ("us_civilian", "coalition civ"),
        ("nonus_military", "other mil"),
        ("nonus_civilian", "other civ"),
        ("epw", "detainee"),
        ("child", "child"),
    ),
}
FLAGS = {
    "4": (
        ("equipment_none", "none"),
        ("hoist", "hoist"),
        ("extraction_equipment", "extraction"),
        ("ventilator", "ventilator"),
        ("equipment_other", "other"),
    ),
    "9": (
        ("terrain_none", "flat"),
        ("terrain_slope", "slope"),
        ("terrain_rough", "rough"),
        ("terrain_loose", "loose"),
        ("terrain_other", "other"),
    ),
}
#: Free text that says more about a line.
MORE = {"4": "equipment_detail", "7": "hlz_other", "9": "terrain_other_detail"}
#: Read elsewhere, or nothing a person asked for. Any other name goes in as it is, so
#: a field that a later app adds is seen and not lost.
LANDING = ("hlz_remarks", "obstacles", "friendlies", "enemy", "marked_by")
SEEN = {
    *(name for pairs in (*COUNTS.values(), *FLAGS.values()) for name, _word in pairs),
    *MORE.values(),
    *("casevac", "title", "freq", "security", "hlz_marking", "medline_remarks"),
    *("terrain_slope_dir", "zone_prot_selection", "zone_prot_marker"),
    *("zone_protected_coord", "winds_are_from", *LANDING),
}
#: ATAK's frequency when nobody set one.
NO_FREQ = ("", "0", "0.0")

Out = TypeVar("Out")


def is_medevac(typ: str) -> bool:
    """Whether a CoT type is a medevac request."""
    return typ == TYPE or typ.startswith(f"{TYPE}-")


def _choice(value: str | None, words: tuple[str, ...]) -> str:
    """Return the words for a place in a list, or what an app wrote instead."""
    if value is None:
        return ""
    if value.isdecimal():
        return words[int(value)] if int(value) < len(words) else f"code {value}"
    return " ".join(value.split())


def _lines(med: ET.Element) -> dict[str, str]:
    """Return what each line of the request says; a line with nothing is left out."""
    said: dict[str, list[str]] = {n: [] for n in "3456789"}
    for line, counts in COUNTS.items():
        for name, word in counts:
            number = med.get(name, "").strip()
            if number not in ("", "0"):
                said[line].append(f"{number} {word}")
    for line, flags in FLAGS.items():
        said[line] += [word for name, word in flags if med.get(name) == "true"]
    if med.get("terrain_slope") == "true" and med.get("terrain_slope_dir"):
        said["9"][said["9"].index("slope")] = f"slope {med.get('terrain_slope_dir')}"
    said["6"].append(_choice(med.get("security"), SECURITY))
    said["7"].append(_choice(med.get("hlz_marking"), MARKING))
    for line, name in MORE.items():
        said[line].append(" ".join(med.get(name, "").split()))
    return {n: text for n, w in said.items() if (text := ", ".join(filter(None, w)))}


def _note(ev: ET.Element) -> str:
    med = ev.find(f"detail/{DETAIL}")
    own = med.get("medline_remarks", "") if med is not None else ""
    new = [
        f"{name} {value}"
        for name, value in (med.attrib.items() if med is not None else ())
        if name not in SEEN and value not in ("", "0", "false")
    ]
    words = (own, ev.findtext("detail/remarks") or "", ", ".join(new))
    return " ".join(" ".join(words).split())


def message(
    ev: ET.Element, fits: Callable[[str], bool], *, on_pin: bool
) -> tuple[str, list[str]]:
    """Return the request as one message, and what had to be left out of it.

    The place comes first, then the lines. What goes first when there is no room is
    what a helicopter can still ask for: the remarks, then lines 9, 8, 4 and 7.
    ``on_pin`` says that the pin has everything.
    """
    point, med = ev.find("point"), ev.find(f"detail/{DETAIL}")
    med = ET.Element(DETAIL) if med is None else med
    place = "place unknown"
    if point is not None:
        lat, lon = float(point.get("lat", "0")), float(point.get("lon", "0"))
        place = f"{lat:.5f},{lon:.5f}"
    freq = " ".join(med.get("freq", "").split())
    parts = {"1": f"MEDEVAC {place}", "2": "" if freq in NO_FREQ else f"2: {freq}"}
    parts |= {n: f"{n}: {text}" for n, text in _lines(med).items()}
    parts["note"] = _note(ev)
    left_out: list[str] = []

    def whole() -> str:
        text = ". ".join(p for p in parts.values() if p)
        return text + (ASK if not on_pin else ON_THE_PIN if left_out else "")

    for name in ("note", "9", "8", "4", "7", "2", "6", "5"):
        if fits(whole()):
            break
        if parts.get(name):
            left_out.append("the remarks" if name == "note" else f"line {name}")
            parts[name] = ""
    return whole(), left_out


def slim(
    ev: ET.Element, fits: Callable[[ET.Element], bool]
) -> tuple[ET.Element, list[str]]:
    """Return the pin with what matters, and what did not fit on it either."""
    small = ET.Element("event", dict(ev.attrib))
    if (point := ev.find("point")) is not None:
        small.append(point)
    detail = ET.SubElement(small, "detail")
    for name in KEEP_DETAIL:
        for part in ev.findall(f"detail/{name}")[:1]:
            kept = ET.fromstring(ET.tostring(part))  # noqa: S314 (parsed already)
            kept.tail = None
            detail.append(kept)
    med = detail.find(DETAIL)
    left_out: list[str] = []
    if med is not None:
        for name in [n for n, v in med.attrib.items() if v in ("", "false")]:
            del med.attrib[name]
        if not fits(small) and (mist := med.find("zMistsMap")) is not None:
            med.remove(mist)
            left_out.append("the patients' ZMIST")
        if not fits(small) and any(n in med.attrib for n in LANDING):
            for name in LANDING:
                med.attrib.pop(name, None)
            left_out.append("the landing zone notes")
    if not fits(small) and _note(small):
        for part in detail.findall("remarks"):
            detail.remove(part)
        if med is not None:
            med.attrib.pop("medline_remarks", None)
        left_out.append("the remarks")
    return small, left_out


@dataclass(frozen=True)
class Waiting(Generic[Out]):
    """One request that has not gone out yet."""

    outs: tuple[Out, ...]
    packets: int


@dataclass
class Medevacs(Generic[Out]):
    """The requests to put on the air, oldest first, each version once."""

    waiting: dict[str, Waiting[Out]] = field(default_factory=dict)
    sent: dict[str, float] = field(default_factory=dict)
    times: list[tuple[float, int]] = field(default_factory=list)

    def add(self, uid: str, outs: tuple[Out, ...], packets: int) -> None:
        """Note a request, or its newer version, which keeps its place."""
        self.waiting[uid] = Waiting(outs, packets)

    def ready(self, now: float) -> list[Out]:
        """Return what goes on the air now. The rest waits, and is never dropped."""
        self.times = [(t, n) for t, n in self.times if now - t < WINDOW_S]
        self.sent = {u: t for u, t in self.sent.items() if now - t < AGAIN_S}
        used = sum(n for _t, n in self.times)
        go: list[Out] = []
        for uid, item in list(self.waiting.items()):
            if uid in self.sent:
                continue
            if used and used + item.packets > PACKETS_MAX:
                break
            del self.waiting[uid]
            self.sent[uid] = now
            self.times.append((now, item.packets))
            used += item.packets
            go += item.outs
        return go
