"""One marker for a team over LoRa: every row of TEAM-MARKER-DESIGN.md (B-48)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))
import team_marker as tm

HOME = (38.03, -98.02, 440.0)
SIX = [f"phone-{n}" for n in range(6)]


def at(north: float, east: float = 0.0) -> tm.Point:
    """Return the point this many metres from HOME."""
    return (HOME[0] + north / 111_320, HOME[1] + east / (111_320 * 0.7877), 440.0)


def team(on: bool = True, leave_m: int = 20, people: list[str] = SIX) -> tm.Teams:
    """Return a team standing together on mule-1's Wi-Fi."""
    t = tm.Teams(tm.Choice(on, "Fire Team", leave_m))
    t.note_near([("aaa", "mule-1", people)], 0)
    for n, uid in enumerate(people):
        t.read(uid, at(n), "t0", 0)
    return t


def test_a_team_is_one_marker_with_its_count() -> None:
    t = team()
    assert {t.team_of(uid, 1) for uid in SIX} == {"aaa"}
    uid, name, point = t.marker("aaa", 1) or ("", "", HOME)
    assert (uid, name) == ("fml-team-aaa", "Fire Team 1 (6)")
    assert tm.metres(point, HOME) < 5
    assert t.markers([*SIX, "a-radio"], 1) == 2


def test_off_or_alone_means_your_own_marker() -> None:
    assert team(on=False).team_of(SIX[0], 1) is None
    assert team(people=SIX[:1]).team_of(SIX[0], 1) is None


def test_two_far_readings_leave_and_one_bad_fix_does_not() -> None:
    t = team()
    t.read(SIX[0], at(60), "t1", 10)
    assert t.team_of(SIX[0], 10) == "aaa"
    t.read(SIX[0], at(60), "t1", 11)  # the same reading, given again by the server
    assert t.team_of(SIX[0], 11) == "aaa"
    t.read(SIX[0], at(60), "t2", 20)
    assert t.team_of(SIX[0], 20) is None
    _, name, point = t.marker("aaa", 20) or ("", "", at(99))
    assert name.endswith("(5)") and tm.metres(point, HOME) < 5


def test_coming_back_needs_the_shorter_distance() -> None:
    t = team()
    later = 2 + tm.COOL_DOWN_S
    for now, north in ((1, 60), (2, 60), (later, 18)):
        t.read(SIX[0], at(north), f"t{now}", now)
    t.note_near([("aaa", "mule-1", SIX)], later)
    assert t.team_of(SIX[0], later) is None  # 16 m from the middle: not yet
    t.read(SIX[0], at(8), "t9", later + 1)
    assert t.team_of(SIX[0], later + 1) == "aaa"


def test_after_going_out_nobody_is_back_in_before_the_cool_down_ends() -> None:
    t = team()
    for now, north in ((1, 60), (2, 60), (10, 0), (1 + tm.COOL_DOWN_S, 0)):
        t.read(SIX[0], at(north), f"t{now}", now)
        t.note_near([("aaa", "mule-1", SIX)], now)
    assert t.team_of(SIX[0], 1 + tm.COOL_DOWN_S) is None
    t.read(SIX[0], at(0), "end", 2 + tm.COOL_DOWN_S)
    assert t.team_of(SIX[0], 2 + tm.COOL_DOWN_S) == "aaa"


@pytest.mark.parametrize(("north", "shown"), [(35, False), (60, True)])
def test_after_coming_back_only_a_clear_walk_ends_the_cool_down(
    north: float, shown: bool
) -> None:
    t = team()
    back = 2 + tm.COOL_DOWN_S
    for now, place in ((1, 60), (2, 60), (back, 0)):
        t.read(SIX[0], at(place), f"t{now}", now)
    for now in (back + 10, back + 20):
        t.read(SIX[0], at(north), f"t{now}", now)
        t.note_near([("aaa", "mule-1", SIX)], now)
    assert (t.team_of(SIX[0], back + 20) is None) is shown
    for now in (back + tm.COOL_DOWN_S, back + tm.COOL_DOWN_S + 1):
        t.read(SIX[0], at(north), f"t{now}", now)
        t.note_near([("aaa", "mule-1", SIX)], now)
    assert t.team_of(SIX[0], back + tm.COOL_DOWN_S + 1) is None  # then as usual


def test_another_node_is_another_team() -> None:
    t = team()
    t.note_near([("aaa", "mule-1", SIX[:4]), ("bbb", "mule-2", SIX[4:])], 30)
    assert t.team_of(SIX[5], 30) == "bbb"
    assert (t.marker("bbb", 30) or ("", ""))[1] == "Fire Team 2 (2)"
    t.note_near([("aaa", "mule-1", SIX[:4])], 60)  # they left the Wi-Fi
    assert t.team_of(SIX[5], 60) is None


def test_old_positions_and_an_old_list_hide_nobody() -> None:
    t = team()
    assert t.team_of(SIX[0], tm.NEAR_S) is None
    t.note_near([("aaa", "mule-1", SIX)], tm.FIX_S)
    assert t.team_of(SIX[0], tm.FIX_S) is None and t.marker("aaa", tm.FIX_S) is None


def test_after_a_restart_everyone_shows_until_the_list_is_read() -> None:
    t = tm.Teams(tm.Choice(True))
    for uid in SIX:
        t.read(uid, HOME, "t0", 0)
    assert all(t.team_of(uid, 1) is None for uid in SIX)
    t.note_near([("aaa", "mule-1", SIX)], 2)
    assert all(t.team_of(uid, 3) == "aaa" for uid in SIX)


def test_a_team_across_the_180th_meridian_stays_together() -> None:
    t = tm.Teams(tm.Choice(True))
    t.note_near([("aaa", "mule-1", SIX[:2])], 0)
    t.read(SIX[0], (10.0, 179.99999, 0.0), "a", 0)
    t.read(SIX[1], (10.0, -179.99999, 0.0), "a", 0)
    assert abs((t.marker("aaa", 1) or ("", "", HOME))[2][1]) > 179.9


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "{}",
        "[]",
        '{"on": 1, "name": "x", "leave_m": 20}',
        '{"on": true, "name": "<b>", "leave_m": 20}',
        '{"on": true, "name": "x", "leave_m": 5}',
    ],
)
def test_a_damaged_setting_hides_nobody(bad: str) -> None:
    assert not tm.read_choice(bad).on


def test_a_good_setting_is_read() -> None:
    got = tm.read_choice('{"on": true, "name": "Rescue", "leave_m": 30}')
    assert got == tm.Choice(True, "Rescue", 30)
