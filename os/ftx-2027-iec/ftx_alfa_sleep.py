"""Decide when the ALFA radio may sleep to save power (backlog B-46).

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). A stretch goal of the Program
Owner, 2026-12-25. RULES ONLY: nothing calls this, no unit runs it, and it turns no
radio on or off. What sleeping saves has not been measured.

The ALFA link is far faster than HaLow but reaches less far. Once its mesh is out of
reach it only listens for nodes it cannot hear. So it sleeps while HaLow carries the
traffic, and wakes to look again after 1, 2, 5 and then every 10 minutes, or sooner
when the HaLow signal rises. Two sleeping radios never find each other, so a node
that wakes asks the others over HaLow to wake too.

Every doubt keeps the radio on: a reading that failed, HaLow down, or the feature
off. A sleeping ALFA must never be why two nodes lose each other.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

#: How long the ALFA link must be down, with HaLow up, before the radio sleeps. A
#: radio that woke to look again gets the same time to find a node.
QUIET_S = 60.0
#: The waits before each look, in seconds; the last one repeats.
WAITS_S = (60.0, 120.0, 300.0, 600.0)
#: How long a waking node asks the others. Shorter than QUIET_S, so that a node
#: whose look has just failed is not woken again by one that began a moment later.
ASK_S = 10.0
#: A HaLow signal this much stronger than when the radio went to sleep, for this
#: long, is a reason to look early. Chosen, not measured: set both from the range
#: walk (O-26).
RISE_DB = 6.0
RISE_S = 10.0


@dataclass(frozen=True)
class Reading:
    """What a node sees now; None for whatever could not be read."""

    now: float  # seconds on a clock that never goes back
    alfa_up: bool | None  # some node is a peer over the ALFA link
    halow_up: bool | None  # some node is a peer over HaLow
    halow_dbm: float | None = None  # the strongest peer over HaLow
    asked: bool = False  # another node asks for the ALFA radios to wake


@dataclass(frozen=True)
class State:
    """What a node remembers between readings. The radio starts awake."""

    asleep: bool = False
    since: float | None = None  # when it fell asleep, or began to be unused
    looks: int = 0  # looks since the ALFA link was last up
    slept_dbm: float | None = None  # the HaLow signal when it fell asleep
    risen_since: float | None = None
    ask_until: float | None = None

    def asks(self, now: float) -> bool:
        """Return whether this node asks the others to wake their radios."""
        return self.ask_until is not None and now < self.ask_until


def decide(state: State, reading: Reading, *, enabled: bool = False) -> State:
    """Return the next state; ``asleep`` in it is what the radio should do."""
    if not enabled:
        return State()
    return _asleep(state, reading) if state.asleep else _awake(state, reading)


def _awake(state: State, r: Reading) -> State:
    """Sleep once only HaLow has worked for QUIET_S without a break."""
    if r.alfa_up is True:
        return State()
    if r.alfa_up is None or r.halow_up is not True:
        return replace(state, since=None)
    if state.since is None:
        return replace(state, since=r.now)
    if r.now - state.since < QUIET_S:
        return state
    return State(asleep=True, since=r.now, looks=state.looks, slept_dbm=r.halow_dbm)


def _asleep(state: State, r: Reading) -> State:
    """Wake when HaLow fails, another node asks, the signal rises or it is time."""
    if r.halow_up is not True:
        return State(looks=state.looks)
    if r.asked:
        return State(since=r.now, looks=state.looks + 1)
    risen_since = _risen_since(state, r)
    risen = risen_since is not None and r.now - risen_since >= RISE_S
    wait = WAITS_S[min(state.looks, len(WAITS_S) - 1)]
    if risen or state.since is None or r.now - state.since >= wait:
        return State(since=r.now, looks=state.looks + 1, ask_until=r.now + ASK_S)
    return replace(state, risen_since=risen_since)


def _risen_since(state: State, r: Reading) -> float | None:
    """Return since when the HaLow signal is clearly stronger, or None if it is not."""
    if r.halow_dbm is None or state.slept_dbm is None:
        return None
    if r.halow_dbm - state.slept_dbm < RISE_DB:
        return None
    return r.now if state.risen_since is None else state.risen_since
