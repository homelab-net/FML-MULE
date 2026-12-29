"""One LoRa marker for the people on one node's Wi-Fi (FTX B-48).

People on one node are close together, so over LoRa the node can say where "Fire Team 1"
is instead of sending each of them. Someone who walks away gets their own marker again.

A pure state machine, as the gateway's Translator is. The design and its limits are in
docs/experiments/ftx-2027-iec/TEAM-MARKER-DESIGN.md.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from statistics import median
from typing import Any

Point = tuple[float, float, float]

METRES_PER_DEGREE = 111_320.0
#: Metres from the middle of the team at which someone gets their own marker, and at
#: which they are back in it. The gap keeps a person at the edge from flickering.
#: 30 m is the Program Owner's (2026-12-28). In simulation 20 m is too tight for phones
#: that are 10 m off (team_marker_noise.py).
DISTANCES = {20: 12.0, 30: 20.0, 50: 35.0}
DEFAULT_LEAVE_M = 30
#: Readings in a row past the limit before someone leaves: one bad fix is not a walk.
IN_A_ROW = 2
#: Someone who has gone in or out of the team stays there this long (Program Owner,
#: 2026-12-28)...
COOL_DOWN_S = 300.0
#: ...unless they are this many times the limit away: that is a walk, and it must show.
CLEARLY_GONE = 2
#: A position older than this places nobody. A still phone reports every 3 minutes.
FIX_S = 600.0
#: Who is on which node is measured every 30 s (ftx_where.py). Older says nothing, and
#: then everyone has their own marker.
NEAR_S = 100.0
#: A team is at least this many. One person is that person.
TEAM_MIN = 2
UID_PREFIX = "fml-team-"
DEFAULT_NAME = "Fire Team"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,19}")


@dataclass(frozen=True)
class Choice:
    """What the administrator chose."""

    on: bool = False
    name: str = DEFAULT_NAME
    leave_m: int = DEFAULT_LEAVE_M


def read_choice(text: str) -> Choice:
    """Read the setting. Anything that is not one means off: nobody is hidden."""
    try:
        got = json.loads(text)
        choice = Choice(got["on"] is True, str(got["name"]), int(got["leave_m"]))
    except (ValueError, KeyError, TypeError):
        return Choice()
    if not NAME.fullmatch(choice.name) or choice.leave_m not in DISTANCES:
        return Choice()
    return choice


@dataclass(frozen=True)
class Person:
    """One phone: where it is, on which node, and whether it stands apart."""

    box: str = ""
    point: Point | None = None
    at: float = -math.inf
    stamp: str = ""  # the event's own time, to tell a new reading from a repeat
    far: int = 0
    apart: bool = False
    changed: float = -math.inf  # when they last went in or out


def metres(a: Point, b: Point) -> float:
    """Return the ground distance between two near points."""
    north = (a[0] - b[0]) * METRES_PER_DEGREE
    turn = (a[1] - b[1] + 180) % 360 - 180
    return math.hypot(north, turn * METRES_PER_DEGREE * math.cos(math.radians(a[0])))


@dataclass
class Teams:
    """Who is in which node's team, and where that team is."""

    choice: Choice = field(default_factory=Choice)
    people: dict[str, Person] = field(default_factory=dict)
    numbers: dict[str, str] = field(default_factory=dict)  # box -> its team's number
    near_at: float = -math.inf

    def note_near(
        self, nodes: Iterable[tuple[str, str, Iterable[str]]], at: float
    ) -> None:
        """Take in which phones are on which node: (box, node name, phone uids)."""
        self.near_at = at
        now_on = {}
        for box, name, uids in nodes:
            number = re.search(r"(\d+)$", name)
            self.numbers[box] = number[1] if number else name
            for uid in uids:
                now_on.setdefault(uid, box)  # each node lists its strongest first
        for uid in {*self.people, *now_on}:
            old, box = self.people.get(uid, Person()), now_on.get(uid, "")
            if box != old.box:  # another node, so another team: start again
                self.people[uid] = replace(old, box=box, far=0, apart=False)

    def _team(self, box: str, now: float) -> list[Point]:
        return [
            p.point
            for p in self.people.values()
            if p.box == box and not p.apart and p.point and now - p.at < FIX_S
        ]

    def _middle(self, box: str, now: float) -> Point | None:
        """Return a team's middle. A median: one person far off does not pull it."""
        points = self._team(box, now)
        if not points:
            return None
        first = points[0]
        # Around the first point, so a team on the 180th meridian stays together.
        east = median((p[1] - first[1] + 180) % 360 - 180 for p in points)
        return (
            median(p[0] for p in points),
            (first[1] + east + 180) % 360 - 180,
            median(p[2] for p in points),
        )

    def read(self, uid: str, point: Point, stamp: str, now: float) -> None:
        """Take in one position, and decide whether this person stands apart."""
        old = self.people.get(uid, Person())
        if stamp and stamp == old.stamp:
            return  # the server gave the last event again
        new = replace(old, point=point, at=now, stamp=stamp)
        self.people[uid] = new
        middle = self._middle(new.box, now) if new.box else None
        if middle is None:
            return
        away = metres(point, middle)
        settled = now - old.changed >= COOL_DOWN_S
        if old.apart:
            if settled and away <= DISTANCES[self.choice.leave_m]:
                self.people[uid] = replace(new, apart=False, far=0, changed=now)
            return
        limit = self.choice.leave_m * (1 if settled else CLEARLY_GONE)
        far = new.far + 1 if away > limit else 0
        self.people[uid] = replace(new, far=far)
        if far >= IN_A_ROW:
            self.people[uid] = replace(new, far=far, apart=True, changed=now)

    def team_of(self, uid: str, now: float) -> str | None:
        """Return the node whose team marker stands for this person, or None."""
        person = self.people.get(uid)
        if not self.choice.on or person is None or not person.box or person.apart:
            return None
        if now - self.near_at >= NEAR_S or len(self._team(person.box, now)) < TEAM_MIN:
            return None
        return person.box

    def marker(self, box: str, now: float) -> tuple[str, str, Point] | None:
        """Return a team's marker as (uid, name, point)."""
        middle = self._middle(box, now)
        if middle is None:
            return None
        count = len(self._team(box, now))
        name = f"{self.choice.name} {self.numbers.get(box, '')}".strip()
        return UID_PREFIX + box, f"{name} ({count})", middle

    def markers(self, uids: Iterable[str], now: float) -> int:
        """Return how many markers stand for these people, for the shared interval."""
        return len({self.team_of(uid, now) or uid for uid in uids})


def near_nodes(got: dict[str, Any]) -> list[tuple[str, str, list[str]]]:
    """Read ftx_where.py's list of nodes and their phones for note_near()."""
    return [
        (str(n["id"]), str(n["node"]), [str(uid) for uid, _dbm in n["phones"]])
        for n in got["nodes"]
    ]
