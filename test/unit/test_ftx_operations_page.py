"""The Operations page and its map (ftx_operations_page.py, ftx_operations_map.py)."""

from __future__ import annotations

import io
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os/ftx-2027-iec"))
import ftx_operations_map as chart  # noqa: E402
import ftx_operations_page as page  # noqa: E402
import ftx_operations_words as words  # noqa: E402
import ftx_setup as setup  # noqa: E402

MID = (38.0, -98.0)  # a made-up area


def person(name: str, north: float | None, age: float = 5.0) -> dict[str, Any]:
    """Return someone this many degrees north of the middle, or with no position."""
    place = None if north is None else [MID[0] + north, MID[1]]
    row = {"uid": name, "callsign": name, "user": name, "blocked": False, "web": False}
    row |= {"never": False, "age": age, "lora_age": None, "wifi": "mule-1"}
    row["was_on"] = row["wifi"]
    return {**row, "point": place, "point_age": age}


def summary(people: list[dict[str, Any]], **more: Any) -> dict[str, Any]:  # noqa: ANN401
    """Return a fresh summary of one placed node and these people."""
    mule = {"id": "a00001", "name": "mule-1", "here": True, "age": 0.0, "how": "hand"}
    s: dict[str, Any] = {"mono": time.monotonic(), "at": time.time(), "node": "mule-1"}
    s |= {"id": "a00001", "version": "0123abc", "clock": "ok", "listed": True}
    s |= {"database": True, "database_age": 0.0, "recording": True, "faults": []}
    s |= {"takeover_age": None, "unknown": [], "known": True, "emergencies": []}
    s |= {"people": people, "links": []}
    s |= {"mules": [{**mule, "point": list(MID), "placed_age": 1.0}]}
    return words.aged({**s, **more}, s["mono"])


def raised(name: str, point: list[float] | None) -> dict[str, Any]:
    """Return an active emergency."""
    row = {"uid": f"e-{name}", "sender": name, "callsign": name, "kind": "911 Alert"}
    return {**row, "point": point, "raised_age": 60.0, "latest_age": 5.0}


def near(count: int) -> list[dict[str, Any]]:
    """Return people within some hundred metres."""
    return [person(f"P{i}", 0.001 * (i + 1)) for i in range(count)]


def test_the_map_fits_everyone_and_is_never_closer_than_its_pictures() -> None:
    svg = chart.draw(summary(near(1)), 400, 400)
    assert f'data-z="{chart.FIT_ZOOM}"' in svg
    wide = chart.draw(summary([person("A", 0.2), person("B", -0.2)]), 400, 400)
    zoom = int(re.findall(r'data-z="(\d+)"', wide)[0])
    assert zoom < chart.FIT_ZOOM
    assert ">A</text>" in wide and ">B</text>" in wide


def test_someone_never_heard_is_not_silent_for_a_day() -> None:
    """Found on a server an hour old, with someone who opened the browser map."""
    new = {**person("NEW", None), "never": True, "age": None, "web": True}
    old = person("OLD", None, age=90000.0)
    got = page.part(summary([person("A", 0.001), new, old]), 400)
    assert "1 not heard for over a day" in got
    assert "1 joined, never heard" in got


def test_a_team_spread_over_a_mile_is_all_on_the_map() -> None:
    """Review D's rig: three of eleven, 600 m to 1.3 km out, were only arrows."""
    together = [person(f"P{i}", 0.0002 * i) for i in range(8)]
    people = [*together, person("ONE", 0.006), person("TWO", -0.006)]
    svg = chart.draw(summary(people), 360, 420)
    shown = re.search(r'data-z="(\d+)" data-lat="([-.\d]+)" data-lon="([-.\d]+)"', svg)
    assert shown
    view = chart.View(float(shown[2]), float(shown[3]), int(shown[1]), 360, 420)
    assert view.zoom == chart.READABLE
    assert all(view.holds(view.at(*p["point"])) for p in people)


def test_someone_far_away_becomes_an_arrow_with_distance_and_age() -> None:
    people = [*near(6), person("FAR", 0.5, age=3000.0)]
    svg = chart.draw(summary(people), 400, 400)
    assert int(re.findall(r'data-z="(\d+)"', svg)[0]) >= 14
    assert re.search(r">FAR</text>.*>55\.\d km, 50 min</text>", svg)


def test_a_far_emergency_is_always_inside_the_picture() -> None:
    people = [*near(6), person("FAR", 0.5)]
    s = summary(people, emergencies=[raised("FAR", [MID[0] + 0.5, MID[1]])])
    svg = chart.draw(s, 400, 400)
    zoom = int(re.findall(r'data-z="(\d+)"', svg)[0])
    assert zoom < 12 and "rotate(" not in svg and ">emergency</text>" in svg


def test_a_view_chosen_by_hand_is_kept_and_a_bad_one_is_not() -> None:
    w, h, view = chart.asked_view({"w": ["500"], "z": ["19"], "lat": ["38"]})
    assert (w, h, view) == (500, 340, None)
    query = {"z": ["19"], "lat": ["38"], "lon": ["-98"]}
    view = chart.asked_view(query)[2]
    assert view and 'data-z="19"' in chart.draw(summary(near(2)), 360, 340, view)
    for bad in ({"z": ["99"]}, {"lat": ["nan"]}, {"lon": ["999"]}, {"z": ["x"]}):
        assert chart.asked_view(query | bad)[2] is None


def test_a_close_view_enlarges_the_deepest_picture_there_is() -> None:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (256, 256), (90, 140, 60)).save(out, "JPEG")
    asked: list[tuple[int, int, int]] = []

    def stored(z: int, x: int, y: int) -> bytes | None:
        asked.append((z, x, y))
        return out.getvalue() if z == 16 else None

    got = chart.tile_at(19, 100, 200, stored)
    assert got and Image.open(io.BytesIO(got)).size == (256, 256)
    assert asked[-1] == (16, 100 >> 3, 200 >> 3)
    assert chart.tile_at(20, 0, 0, stored) is None
    assert chart.tile_at(3, 8, 0, stored) is None


def test_the_page_says_where_an_emergency_without_a_position_was_heard() -> None:
    someone = {**person("B", None, age=120.0), "wifi": "mule-2"}
    got = page.part(summary([someone], emergencies=[raised("B", None)]))
    assert "Position unknown. On the Wi-Fi of mule-2: start looking there." in got
    gone = {**someone, "wifi": None, "was_on": "mule-2"}
    got = page.part(summary([gone], emergencies=[raised("B", None)]))
    assert "Last on the Wi-Fi of mule-2: start looking there." in got
    # The emergency itself is a sign of life, 5 s ago.
    assert "B, emergency</b><b>less than 1 min ago</b>" in got
    assert "data-old=" in got and "when last seen at" in got


def test_an_emergency_says_where_it_is_from_the_nearest_mule() -> None:
    place = [MID[0] + 0.009, MID[1] + 0.0114]
    got = page.part(summary(near(2), emergencies=[raised("P0", place)]))
    assert "38.00900, -97.98860, 1.4 km northeast of mule-1." in got
    assert chart.where_line((38.0, -98.0), summary([])["mules"]).endswith("at mule-1")
    assert chart.direction((0, 0), (-1, 0)) == "south"
    assert chart.direction((0, 0), (0, -1)) == "west"
    assert chart.direction((0, 0), (1, -1)) == "northwest"


def test_who_raised_an_emergency_is_first_in_the_list() -> None:
    people = [*near(12), person("HUSH", 0.001, age=900.0)]
    got = page.part(summary(people, emergencies=[raised("P7", None)]))
    rows = re.findall(r"<li class=(\w+)><b>([^<]+)</b>", got)
    assert rows[:2] == [("e", "P7, emergency"), ("q", "HUSH")]


def test_names_from_phones_cannot_add_to_the_page() -> None:
    bad = person("<script>x</script>", 0.001, age=900.0)
    mark = raised("<script>x</script>", None)
    got = page.part(summary([bad, person("<b>'\"", 0.002)], emergencies=[mark]))
    assert "<script>" not in got and "<b>'" not in got


def test_no_reading_at_all_is_said_and_stale() -> None:
    s = words.aged(summary([person("HUSH", 0.1, age=900.0)]), time.monotonic() + 99)
    assert "Quiet when last seen: HUSH." in page.part(s)
    assert "Use voice radio" in page.part(None) and "data-stale" in page.part(None)


@pytest.mark.parametrize("at", ["", "1", "a,b", "99,0", "0,181", "nan,0", "1,2,3"])
def test_a_wrong_place_is_refused(at: str) -> None:
    with pytest.raises(ValueError, match=r"place|latitude"):
        page.placed({"mule": "a00001", "do": "set", "at": at}, {}, 5.0)


def test_a_place_is_set_and_cleared_for_one_mule_only() -> None:
    other = {"a00002": {"point": [1.0, 2.0], "at": 1}}
    form = {"mule": "a00001", "do": "set", "at": "38.5, -98.25"}
    got = page.placed(form, other, 5.0)
    assert got == {**other, "a00001": {"point": [38.5, -98.25], "at": 5}}
    assert page.placed({"mule": "a00001", "do": "clear"}, got, 6.0) == other
    with pytest.raises(ValueError, match="mule"):
        page.placed({**form, "mule": "../../x"}, other, 5.0)


def test_the_wizard_keeps_a_place_and_says_what_was_wrong(tmp_path: Path) -> None:
    w = setup.Wizard.__new__(setup.Wizard)
    w.summary, w.by_hand = tmp_path / "s.json", tmp_path / "p.json"
    w.summary.write_text(json.dumps(summary(near(2))))
    form = {"mule": "a00001", "do": "set", "at": "38.5,-98.25"}
    assert b"Saved" in w.set_place(form, "example")
    assert json.loads(w.by_hand.read_text())["a00001"]["point"] == [38.5, -98.25]
    assert b"does not exist" in w.set_place({**form, "at": "99,0"}, "example")
    assert json.loads(w.by_hand.read_text())["a00001"]["point"] == [38.5, -98.25]
