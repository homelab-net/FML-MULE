"""Rules for people off the Wi-Fi with their own radio (FTX backlog B-53, B-54).

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). The LoRa gateway
(fml-lora-gw.py) imports this. It holds no radio and no socket: Replies says who
a direct message to a mule's radio is for, and CatchUp says which pins someone who
has just left the Wi-Fi has missed. Times are monotonic seconds.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: How long a reply finds the TAK user who wrote to that radio.
REPLY_WINDOW_S = 3600.0
#: Someone not heard on LoRa for this long has just gone remote, or come back.
AWAY_S = 1800.0
#: Pins older than this are not sent again (sprint plan, 2026-12-28).
CATCH_UP_AGE_S = 7200.0
#: At most this many pins for one person who leaves (the same plan).
CATCH_UP_PINS = 10
#: Pins remembered for this, the oldest going first.
PINS_KEPT = 64
#: One "not delivered" answer to a radio in this time, so two radios that answer
#: each other do not go on for ever.
NOTICE_EVERY_S = 60.0
RADIOS_KEPT = 256

NOBODY = "Not delivered: nobody on TAK wrote to you in the last hour. Use the channel."
GONE = "Not delivered: that person is not on TAK now. Use the channel."
STANDBY = "Not delivered: this mule is the standby. Use the channel."


@dataclass(frozen=True)
class Reply:
    """Where a direct message goes; without a uid, notice says why it does not."""

    uid: str = ""
    text: str = ""
    notice: str = ""


@dataclass
class Replies:
    """Which TAK users wrote to each radio, so its answer finds the right one."""

    # node -> {uid: (callsign, when)}
    wrote: dict[str, dict[str, tuple[str, float]]] = field(default_factory=dict)
    noticed: dict[str, float] = field(default_factory=dict)

    def sent(self, node: str, uid: str, callsign: str, now: float) -> None:
        """Note that a TAK user wrote to this radio."""
        if not uid:
            return
        people = {**self._recent(node, now), uid: (callsign, now)}
        self.wrote.pop(node, None)
        self.wrote[node] = people
        while len(self.wrote) > RADIOS_KEPT:
            self.wrote.pop(next(iter(self.wrote)))

    def _recent(self, node: str, now: float) -> dict[str, tuple[str, float]]:
        people = self.wrote.get(node, {})
        return {u: p for u, p in people.items() if now - p[1] < REPLY_WINDOW_S}

    def route(self, node: str, text: str, now: float) -> Reply:
        """Say who a radio's direct message is for, never by guessing.

        With one writer it is theirs. With more, the message has to begin with a
        name and a colon, as the messages to that radio do.
        """
        people = self._recent(node, now)
        name, colon, rest = text.partition(":")
        if colon and rest.strip():
            wanted = name.strip().casefold()
            named = [u for u, p in people.items() if p[0].casefold() == wanted]
            if len(named) == 1:
                return Reply(named[0], rest.strip())
        if len(people) == 1:
            return Reply(next(iter(people)), text)
        if not people:
            return Reply(notice=NOBODY)
        names = ", ".join(sorted(p[0] for p in people.values()))[:80]
        return Reply(
            notice=f"Not delivered. Begin with a name and a colon. Names: {names}"
        )

    def may_notify(self, node: str, now: float) -> bool:
        """Whether this radio can be answered now; note it if so."""
        last = self.noticed.get(node)
        if last is not None and now - last < NOTICE_EVERY_S:
            return False
        self.noticed.pop(node, None)
        self.noticed[node] = now
        while len(self.noticed) > RADIOS_KEPT:
            self.noticed.pop(next(iter(self.noticed)))
        return True


@dataclass
class CatchUp:
    """The newest pins, and those waiting to go out again for someone who left."""

    pins: dict[str, tuple[float, Any]] = field(default_factory=dict)
    again: dict[str, float] = field(default_factory=dict)  # uid -> last sent again
    queue: list[str] = field(default_factory=list)

    def note(self, uid: str, pin: object, now: float) -> None:
        """Remember a pin's newest version; it has just gone out, or is about to."""
        self.forget(uid)
        self.pins[uid] = (now, pin)
        while len(self.pins) > PINS_KEPT:
            self.forget(next(iter(self.pins)))

    def forget(self, uid: str) -> None:
        """Drop a pin that was deleted or replaced."""
        self.pins.pop(uid, None)
        self.again.pop(uid, None)
        self.queue = [u for u in self.queue if u != uid]

    def left(self, last_wifi: float | None, now: float) -> int:
        """Queue what someone missed since they were on the Wi-Fi; say how many."""
        since = now - CATCH_UP_AGE_S
        if last_wifi is not None:
            since = max(since, last_wifi)
        newest = sorted(self.pins, key=lambda u: self.pins[u][0], reverse=True)
        missed = [
            u
            for u in newest
            if self.pins[u][0] >= since and self.again.get(u, since - 1) < since
        ][:CATCH_UP_PINS]
        added = [u for u in missed if u not in self.queue]
        self.queue = [*self.queue, *added]
        return len(added)

    def peek(self) -> Any:  # noqa: ANN401
        """Return the next pin to send again, or None."""
        return self.pins[self.queue[0]][1] if self.queue else None

    def took(self, now: float) -> None:
        """Note that the pin from peek() went out."""
        uid, *self.queue = self.queue
        self.again[uid] = now
