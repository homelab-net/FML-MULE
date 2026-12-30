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


#: How long each sender's packets are counted, as the channel figure is averaged.
SENDER_WINDOW_S = REPORT_S
#: A sender is named on the administrator's page from this part of the channel, in
#: percent. One iPhone took 45 % on the bench (2026-12-30), when BUSY begins at 15 for
#: everyone together. A judgement.
SENDER_PART_AT = 10.0
#: And never below this many packets in the window: more than one a minute, which the
#: cards give people on a radio as the most, so a phone at that rate is not named
#: however busy others make the channel. A judgement.
SENDER_PACKETS_AT = 6
#: Senders remembered at most, so made-up radios cannot fill the memory.
SENDERS_MAX = 256


@dataclass(frozen=True)
class Sender:
    """One sender heard lately, and how much of the channel is theirs."""

    node: str
    name: str
    packets: int
    positions: int
    minutes: int
    part: float | None  # percent of the channel, when the radio reports its use


@dataclass
class Senders:
    """The packets each radio was heard sending on the channel lately.

    The radio reports how busy the channel is, not who makes it so. Each sender's
    part is that figure shared out by the packets heard from each. It leaves out
    packets this node's radio did not hear, and each radio that repeats them.
    """

    heard: dict[str, list[tuple[float, bool]]] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)

    def note(self, node: str, name: str, position: bool, now: float) -> None:
        """Count one packet heard from ``node``; ``position`` if it was one."""
        kept = [h for h in self.heard.pop(node, []) if now - h[0] <= SENDER_WINDOW_S]
        self.heard[node] = [*kept, (now, position)]  # the newest sender goes last
        if name:
            self.names[node] = name
        while len(self.heard) > SENDERS_MAX:
            self.names.pop(next(iter(self.heard)), None)
            self.heard.pop(next(iter(self.heard)))

    def lately(self, now: float, percent: float | None) -> list[Sender]:
        """Return each sender heard in the window, the busiest first."""
        counts = {
            node: [h for h in heard if now - h[0] <= SENDER_WINDOW_S]
            for node, heard in self.heard.items()
        }
        counts = {node: heard for node, heard in counts.items() if heard}
        total = sum(len(heard) for heard in counts.values())
        out = [
            Sender(
                node,
                self.names.get(node, ""),
                len(heard),
                sum(1 for _t, position in heard if position),
                max(1, round((now - heard[0][0]) / 60)),
                None if percent is None else percent * len(heard) / total,
            )
            for node, heard in counts.items()
        ]
        return sorted(out, key=lambda s: -s.packets)

    def filling(self, now: float, percent: float | None) -> list[Sender]:
        """Return the senders who fill the channel, the busiest first."""
        return [
            s
            for s in self.lately(now, percent)
            if s.packets >= SENDER_PACKETS_AT
            and (s.part is None or s.part >= SENDER_PART_AT)
        ]
