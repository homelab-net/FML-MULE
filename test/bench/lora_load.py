"""How busy the LoRa channel is, and what is cut back first when it fills.

The radio reports its channel use every minute (firmware 2.7.26, DeviceTelemetry.h,
sendToPhoneIntervalMs), other people's radios included. The gateway slows what it
sends as that figure rises, and as people and mules join (Program Owner, 2026-12-29).

What goes first, and what is cut, in order of rank:

1. Emergencies: never cut.
2. Chat: never cut.
3. People's positions: half as often when BUSY, a quarter as often when FULL.
4. A mule that moves: its short form when BUSY, half as often when FULL.
5. Pins, a mule's own marker among them: wait while FULL.

A pure state machine, as the gateway's Translator is: no radio, no clock of its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field

CALM, BUSY, FULL = 0, 1, 2
#: Channel use, in percent, at which each begins. At 25 the firmware holds back a
#: radio's own position (airtime.h, polite_channel_util_percent), so remote people
#: on a radio alone would leave the map: cut back well before. 15 is a judgement.
BUSY_AT, FULL_AT = 15.0, 25.0
#: It ends this far below where it began, so that it does not flip each minute.
EASE = 5.0
#: Reports averaged, one a minute, and how long one counts.
REPORTS, REPORT_S = 5, 330.0
#: Mules and people on radio only that make it BUSY whatever the figure: with this
#: many, the first burst comes before the average shows it. A judgement.
CROWD = 8


@dataclass
class Load:
    """The channel use reported lately, and the level it has reached."""

    reports: list[tuple[float, float]] = field(default_factory=list)
    reached: int = CALM

    def report(self, percent: float, now: float) -> None:
        """Take one report of channel use; what cannot be a percentage is ignored."""
        if 0.0 <= percent <= 100.0:
            self.reports = [*self.reports[-(REPORTS - 1) :], (now, percent)]

    def percent(self, now: float) -> float | None:
        """Return the average channel use lately; None when nothing was reported."""
        fresh = [p for at, p in self.reports if now - at <= REPORT_S]
        return sum(fresh) / len(fresh) if fresh else None

    def level(self, now: float, crowd: int = 0) -> int:
        """Return CALM, BUSY or FULL."""
        use = self.percent(now)
        if use is None:
            self.reached = CALM
        elif use >= FULL_AT:
            self.reached = FULL
        elif use >= BUSY_AT:
            keep = self.reached == FULL and use > FULL_AT - EASE
            self.reached = FULL if keep else BUSY
        elif use <= BUSY_AT - EASE:
            self.reached = CALM
        else:
            self.reached = min(self.reached, BUSY)
        return max(self.reached, BUSY if crowd > CROWD else CALM)
