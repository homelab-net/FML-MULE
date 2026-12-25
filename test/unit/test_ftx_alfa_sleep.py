"""Tests for os/ftx-2027-iec/ftx_alfa_sleep.py: when the ALFA radio may sleep."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ftx_alfa_sleep", ROOT / "os" / "ftx-2027-iec" / "ftx_alfa_sleep.py"
)
assert _spec and _spec.loader
a = importlib.util.module_from_spec(_spec)
sys.modules["ftx_alfa_sleep"] = a
_spec.loader.exec_module(a)


def far(now: float, dbm: float | None = -80.0, *, asked: bool = False) -> a.Reading:
    """Return a reading with the ALFA mesh out of reach and HaLow working."""
    return a.Reading(now, alfa_up=False, halow_up=True, halow_dbm=dbm, asked=asked)


def run(
    seconds: int,
    see: Callable[[int], a.Reading] = far,
    state: a.State | None = None,
    start: int = 0,
) -> tuple[a.State, list[tuple[int, bool]]]:
    """Read once a second; return the last state and each change of the radio."""
    state = state or a.State()
    changes = []
    for now in range(start, start + seconds):
        after = a.decide(state, see(now), enabled=True)
        if after.asleep != state.asleep:
            changes.append((now, after.asleep))
        state = after
    return state, changes


def asleep(dbm: float | None = -80.0) -> a.State:
    """Return a node whose radio fell asleep at 60 s."""
    state, changes = run(61, lambda t: far(t, dbm))
    assert changes == [(60, True)]
    return state


def test_it_is_off_unless_someone_turns_it_on() -> None:
    state = a.State()
    for now in range(3600):
        state = a.decide(state, far(now))
        assert not state.asleep


def test_turning_it_off_wakes_a_sleeping_radio() -> None:
    assert not a.decide(asleep(), far(61), enabled=False).asleep


def test_it_looks_again_after_1_2_5_and_then_every_10_minutes() -> None:
    _, changes = run(60 * 40)
    slept = [t for t, is_asleep in changes if is_asleep]
    woke = [t for t, is_asleep in changes if not is_asleep]
    assert [w - s for s, w in zip(slept, woke, strict=False)] == [
        60,
        120,
        300,
        600,
        600,
    ]
    assert [s - w for w, s in zip(woke, slept[1:], strict=False)] == [60] * 5


@pytest.mark.parametrize(
    ("alfa_up", "halow_up"),
    [(True, True), (True, False), (False, False), (None, True), (False, None)],
)
def test_it_stays_awake_unless_only_halow_is_known_to_work(
    alfa_up: bool | None, halow_up: bool | None
) -> None:
    _, changes = run(600, lambda t: a.Reading(t, alfa_up, halow_up))
    assert changes == []


@pytest.mark.parametrize(
    "blip",
    [a.Reading(50, True, True), a.Reading(50, False, False), a.Reading(50, None, True)],
)
def test_the_minute_starts_again_after_any_break(blip: a.Reading) -> None:
    _, changes = run(130, lambda t: blip if t == 50 else far(t))
    assert changes == [(111, True)]


@pytest.mark.parametrize("halow_up", [False, None])
def test_a_sleeping_radio_wakes_at_once_when_halow_is_not_working(
    halow_up: bool | None,
) -> None:
    state = a.decide(asleep(), a.Reading(61, False, halow_up), enabled=True)
    assert not state.asleep


def test_a_link_that_comes_back_starts_the_waits_from_one_minute() -> None:
    state, _ = run(1330)
    assert state.looks == 4
    state = a.decide(state, a.Reading(1330, True, True), enabled=True)
    assert state == a.State()


def test_a_stronger_halow_signal_wakes_it_early() -> None:
    _, changes = run(60, lambda t: far(t, -74.0), asleep(), start=61)
    assert changes == [(71, False)]


@pytest.mark.parametrize("dbm", [-74.1, -90.0, None])
def test_a_signal_that_is_not_clearly_stronger_does_not(dbm: float | None) -> None:
    _, changes = run(59, lambda t: far(t, dbm), asleep(), start=61)
    assert changes == []


def test_a_short_rise_does_not_wake_it() -> None:
    _, changes = run(
        59, lambda t: far(t, -80.0 if t % 10 == 0 else -60.0), asleep(), start=61
    )
    assert changes == []


def test_no_signal_reading_at_sleep_leaves_only_the_waits() -> None:
    _, changes = run(60, lambda t: far(t, -40.0), asleep(None), start=61)
    assert changes == [(120, False)]


def test_a_node_that_is_asked_wakes_and_does_not_ask_in_turn() -> None:
    state = a.decide(asleep(), far(70, asked=True), enabled=True)
    assert not state.asleep
    assert not state.asks(70)
    assert state.looks == 1  # so both nodes wait equally long next time


def test_a_node_that_wakes_by_itself_asks_for_ten_seconds() -> None:
    state, changes = run(60, state=asleep(), start=61)
    assert changes == [(120, False)]
    assert state.asks(129.9)
    assert not state.asks(130)
    assert not asleep().asks(61)


@pytest.mark.parametrize("late", [0, 1, 25, 55])
def test_two_nodes_are_awake_together_at_every_look(late: int) -> None:
    """The second node loses the link later; each hears the other a second later."""
    one = two = a.State()
    ask_one = ask_two = False
    both: list[int] = []
    awake = 0
    for now in range(60 * 60):
        one = a.decide(one, far(now, asked=ask_two), enabled=True)
        if now >= late:
            two = a.decide(two, far(now, asked=ask_one), enabled=True)
        ask_one, ask_two = one.asks(now), two.asks(now)
        if not one.asleep and not two.asleep:
            both.append(now)
        awake += not one.asleep
    looks = [t for i, t in enumerate(both) if i and both[i - 1] != t - 1]
    lengths = [sum(t <= b < t + a.QUIET_S for b in both) for t in looks]
    assert len(looks) >= 7
    assert min(lengths) >= a.QUIET_S - 2
    assert awake < 60 * 60 / 4
