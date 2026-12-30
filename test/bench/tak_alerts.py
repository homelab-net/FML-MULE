"""Emergency alerts between TAK and LoRa: when to send one, and which one is newest.

TAK raises an alert as CoT ``b-a-o-...`` with ``<emergency type="...">`` and ends it
with ``<emergency cancel="true">``, under one uid (OpenTAKServer 1.8.4, cot_parser.py
``parse_alert`` and models/Alert.py). Pins may wait for airtime. An alert may not, and
nobody acknowledges a LoRa broadcast, so each state is sent more than once.

A pure state machine, as the gateway's Translator is: no radio, no clock of its own.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Generic, TypeVar

#: Emergencies a person raises. Geofence alarms are ``b-a-g`` and stay on their side.
TYPE_PREFIX = "b-a-o-"
CANCEL_TYPE = "b-a-o-can"
#: Seconds after the first sending at which the newest version goes again. Three
#: sendings, spread so that one burst of interference does not take them all.
AGAIN_S = (15.0, 60.0)
#: A phone that goes on repeating its alert, perhaps from a new place, is sent on
#: this often. ATAK's own alert takes six packets for both apps, its end two; ATAK
#: 5.5.1 sends each once, so this is for apps that repeat (emulator, 2026-12-29).
KEEP_S = 120.0
#: An alert last heard of this long ago no longer decides what is older. It bounds
#: how long a phone whose clock was put back could be taken for a late repeat.
FORGET_S = 600.0
#: Alert packets in WINDOW_S: a first sending may use all, a repeat only half. At
#: LongFast a full packet is about 1.6 s on air, so 60 are 16 % of the channel. It
#: only stops a flood of made-up alerts, and a first sending waits; it is never lost.
WINDOW_S = 600.0
PACKETS_MAX = 60
#: The details an alert needs on the air. Anything else could make it too large.
KEEP_DETAIL = ("link", "contact", "emergency")

Out = TypeVar("Out")


@dataclass(frozen=True)
class Alert(Generic[Out]):
    """The newest state of one alert."""

    cancel: bool
    when: float  # the event's own time
    at: float  # when it was last heard of here
    out: Out | None = None  # None when it came from LoRa
    due: tuple[float, ...] = ()
    sent: float | None = None


def is_alert(typ: str) -> bool:
    """Whether a CoT type is an emergency a person raised or ended."""
    return typ.startswith(TYPE_PREFIX)


def is_cancel(ev: ET.Element) -> bool:
    """Whether this alert ends an emergency."""
    emergency = ev.find("detail/emergency")
    said = emergency is not None and emergency.get("cancel", "").lower() == "true"
    return said or ev.get("type") == CANCEL_TYPE


#: What ATAK and iTAK add to the person's callsign in an alert's contact.
ALERT_SUFFIX = "-Alert"


def person(ev: ET.Element) -> str:
    """Return the callsign of the person who raised the alert, or "".

    ATAK 5.5.1 and iTAK 2.12.3 both put it as the text of ``<emergency>``; the
    contact holds it with "-Alert" and, in iTAK, the kind ("ALPHA.In
    Contact-Alert"), so it is read only when the text is missing.
    """
    emergency = ev.find("detail/emergency")
    said = (emergency.text or "").strip() if emergency is not None else ""
    if said:
        return said
    contact = ev.find("detail/contact")
    name = contact.get("callsign", "") if contact is not None else ""
    return name.removesuffix(ALERT_SUFFIX).split(".", 1)[0].strip()


def event_time(ev: ET.Element) -> float | None:
    """Return the event's own time, or None if it has none that can be read."""
    try:
        return datetime.fromisoformat(ev.get("time", "")).timestamp()
    except (ValueError, OverflowError):
        return None


def slim(ev: ET.Element) -> ET.Element:
    """Return the alert with its name, place and kind only, so it always fits."""
    small = ET.Element("event", dict(ev.attrib))
    point = ev.find("point")
    if point is not None:
        small.append(point)
    detail = ET.SubElement(small, "detail")
    for name in KEEP_DETAIL:
        detail.extend(ev.findall(f"detail/{name}")[:1])
    return small


@dataclass
class Alerts(Generic[Out]):
    """The alerts of the last few minutes, from both sides."""

    packets: Callable[[Out], int]
    known: dict[str, Alert[Out]] = field(default_factory=dict)
    times: list[tuple[float, int]] = field(default_factory=list)

    def _newest(self, uid: str, now: float) -> Alert[Out] | None:
        known = self.known.get(uid)
        if known is not None and not known.due and now - known.at >= FORGET_S:
            del self.known[uid]
            return None
        return known

    def from_lora(self, uid: str, cancel: bool, when: float, now: float) -> bool:
        """Note an alert heard on LoRa. Return whether it is news for this side."""
        known = self._newest(uid, now)
        if known is not None:
            # iTAK 2.12.3 ends an alert with the time it was raised at, not the time
            # it ended (Program Owner's iPhone, 2026-12-30).
            ends = cancel and not known.cancel and when == known.when
            if when <= known.when and not ends:
                return False
        self.known[uid] = Alert(cancel, when, now)
        return True

    def from_tak(
        self, uid: str, cancel: bool, when: float, out: Out, now: float
    ) -> None:
        """Note an alert from this side. ready() says when it goes on the air."""
        known = self._newest(uid, now)
        if known is None or known.cancel != cancel:
            if known is not None and known.cancel and when <= known.when:
                return  # the raise it ended, relayed again
            due = (now, *(now + s for s in AGAIN_S))
            self.known[uid] = Alert(cancel, when, now, out, due)
            return
        if when == known.when:
            return  # the server gave back what this gateway brought, or sent it twice
        due = known.due
        if not due and (known.sent is None or now - known.sent >= KEEP_S):
            due = (now,)
        self.known[uid] = replace(known, when=when, at=now, out=out, due=due)

    def ready(self, now: float) -> list[Out]:
        """Return the alerts to put on the air now, first sendings first."""
        self.times = [(t, n) for t, n in self.times if now - t < WINDOW_S]
        used = sum(n for _t, n in self.times)
        waiting = [(u, a) for u, a in self.known.items() if a.due and a.due[0] <= now]
        go = []
        for uid, alert in sorted(waiting, key=lambda x: x[1].sent is not None):
            if alert.out is None:
                continue
            first = alert.sent is None
            size = self.packets(alert.out)
            fits = used + size <= (PACKETS_MAX if first else PACKETS_MAX // 2)
            if first and not fits:
                continue  # it waits, and goes as soon as there is room
            left = tuple(t for t in alert.due if t > now)
            if fits:
                go.append(alert.out)
                self.times.append((now, size))
                used += size
            sent = now if fits else alert.sent
            self.known[uid] = replace(alert, due=left, sent=sent)
        return go
