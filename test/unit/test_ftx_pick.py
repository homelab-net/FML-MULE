"""Tests for os/ftx-2027-iec/ftx_pick.py: the setup map and its search."""

from __future__ import annotations

import sys
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"))
import ftx_pick as pick
import ftx_setup as su

CENSUS = {
    "result": {
        "addressMatches": [
            {
                "matchedAddress": "1 EXAMPLE ST, TOWN, KS, 67401",
                "coordinates": {"x": -98.123456789, "y": 39.2},
            }
        ]
    }
}
OSM = [
    {
        "display_name": "67401, Town, Kansas, United States",
        "lat": "38.83",
        "lon": "-97.61",
        "boundingbox": ["38.6", "39.0", "-97.9", "-97.3"],
    }
]


class Services:
    """Both search services; ``says`` maps a host to its answer or its error."""

    def __init__(self, **says: Any) -> None:  # noqa: ANN401
        """Answer nothing unless told."""
        self.says, self.asked = says, []

    def __call__(self, url: str) -> Any:  # noqa: ANN401
        """Answer one request."""
        self.asked.append(urllib.parse.urlsplit(url))
        name = "census" if "census" in url else "osm"
        empty = {"result": {"addressMatches": []}} if name == "census" else []
        answer = self.says.get(name, empty)
        if isinstance(answer, Exception):
            raise answer
        return answer


def finder(services: Services, online: bool = True) -> pick.Finder:
    return pick.Finder(su.parse_position, lambda: online, services, lambda _s: None)


def test_a_street_address_goes_to_the_census_first() -> None:
    services = Services(census=CENSUS, osm=OSM)
    found = finder(services).find(" 1  Example St, Town KS ")
    assert found["places"] == [
        {"name": "1 EXAMPLE ST, TOWN, KS, 67401", "at": [39.2, -98.12346]}
    ]
    assert len(services.asked) == 1 and "census" in services.asked[0].netloc


@pytest.mark.parametrize("census", [None, OSError("down"), ValueError("not JSON"), {}])
def test_openstreetmap_is_asked_when_the_census_does_not_know(census: Any) -> None:  # noqa: ANN401
    services = Services(osm=OSM, **({} if census is None else {"census": census}))
    found = finder(services).find("1 Example St")
    assert found["places"][0]["name"] == "67401, Town, Kansas"


def test_a_zip_code_is_asked_for_as_one() -> None:
    services = Services(osm=OSM)
    place = finder(services).find("67401-1234")["places"][0]
    assert place["at"] == [38.83, -97.61] and place["box"] == [38.6, 39.0, -97.9, -97.3]
    query = urllib.parse.parse_qs(services.asked[0].query)
    assert query["postalcode"] == ["67401"] and "q" not in query


def test_a_position_needs_no_internet() -> None:
    services = Services()
    find = finder(services, online=False).find
    assert find("38.5, -98.25")["places"][0]["at"] == [38.5, -98.25]
    assert find("14S NH 60000 40000")["places"]  # MGRS
    assert find("Town Hall") == {"places": [], "note": pick.OFFLINE}
    assert not services.asked


def test_it_says_what_went_wrong() -> None:
    assert finder(Services()).find("zz")["note"] == pick.NOTHING
    assert finder(Services(osm=OSError())).find("zz")["note"] == pick.SILENT
    assert "Type" in finder(Services()).find("  ")["note"]


def test_openstreetmap_is_asked_once_a_second_and_never_twice_for_the_same() -> None:
    waits: list[float] = []
    services = Services(osm=OSM)
    find = pick.Finder(su.parse_position, lambda: True, services, waits.append).find
    find("Town")
    find("town")
    assert len(services.asked) == 1
    find("Another")
    assert waits[0] == 0 and 1.0 < waits[1] <= pick.OSM_GAP_S


def test_an_answer_that_is_not_a_place_is_left_out() -> None:
    bad = [OSM[0] | {"lat": v} for v in ("nan", "91", "x")]
    assert pick.from_osm([*bad, OSM[0], OSM[0]]) == pick.from_osm(OSM)
    long = pick.from_osm([OSM[0] | {"display_name": "a" * 999}])
    assert len(long[0]["name"]) == pick.MOST_LETTERS


def test_the_internet_is_checked_once_for_a_screen_of_tiles() -> None:
    now, checks = [0.0], []
    online = pick.recent(lambda: checks.append(1) or True, 20, lambda: now[0])
    assert all(online() for _ in range(30)) and len(checks) == 1
    now[0] = 21
    assert online() and len(checks) == 2


def test_only_the_newest_are_kept() -> None:
    kept = pick.Kept(2)
    kept.put(1, "a")
    kept.put(2, "b")
    kept.get(1)
    kept.put(3, "c")
    assert [kept.get(n) for n in (1, 2, 3)] == ["a", None, "c"]


def test_the_map_opens_where_it_is_told() -> None:
    page = pick.show(38.5, -98.25, 9)
    assert "world(38.5,-98.25)" in page and "zoom=9.0" in page
    assert "%(" not in page and "%%" not in page
