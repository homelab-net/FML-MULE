"""Tests for tools/ftx-map-plan.py: which areas get the detailed photos."""

from __future__ import annotations

import importlib.util
import itertools
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ftx_map_plan", ROOT / "tools" / "ftx-map-plan.py"
)
assert _spec is not None and _spec.loader is not None
mp = importlib.util.module_from_spec(_spec)
sys.modules["ftx_map_plan"] = mp
_spec.loader.exec_module(mp)

#: A public example area, not an exercise area.
BOX = (-105.3, 39.9, -105.1, 40.1)
HOSPITAL = {"kind": "hospital", "lat": 40.02, "lon": -105.25}
SUBSTATION = {"kind": "substation", "lat": 39.95, "lon": -105.15}


def square(p: dict) -> list[int]:
    return list(mp.mb.tile_xy(p["lon"], p["lat"], mp.CELL_ZOOM))


@pytest.mark.parametrize("limit", [0.1, 0.2, 0.5, 2.0, 50.0])
def test_a_plan_stays_under_its_limit_and_leaves_no_hole(limit: float) -> None:
    p = mp.plan(BOX, [HOSPITAL, SUBSTATION], limit)
    assert p["planned_gb"] <= limit
    zooms = list(p["detail"])
    for upper, deeper in itertools.pairwise(zooms):
        assert len(p["detail"][upper]) == p["squares"], (upper, deeper)


def test_a_bigger_limit_only_adds() -> None:
    small, big = (mp.plan(BOX, [HOSPITAL], g) for g in (0.4, 0.8))
    for zoom, taken in small["detail"].items():
        assert taken == big["detail"][zoom][: len(taken)]


def test_what_matters_most_comes_first() -> None:
    p = mp.plan(BOX, [SUBSTATION, HOSPITAL], 50)
    first = p["detail"]["19"]
    assert first[0] == square(HOSPITAL)
    assert first.index(square(SUBSTATION)) < p["scored_squares"]


def test_added_and_skipped_areas() -> None:
    spot = (39.92, -105.12, 0.1)
    p = mp.plan(BOX, [HOSPITAL], 50, add=[spot])
    assert p["detail"]["19"][0] == square({"lat": spot[0], "lon": spot[1]})
    q = mp.plan(BOX, [HOSPITAL], 50, skip=[(40.02, -105.25, 0.1)])
    assert all(square(HOSPITAL) not in taken for taken in q["detail"].values())


def test_refusals(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(mp.PlanError, match="more than the limit"):
        mp.plan(BOX, [], 0.001)
    with pytest.raises(mp.PlanError, match="unknown kind"):
        mp.plan(BOX, [{**HOSPITAL, "kind": "castle"}], 5)
    for bad in ("40", "x,y", "91,0", "40,-105,0", "1,2,3,4"):
        with pytest.raises(mp.PlanError):
            mp.parse_spot(bad)
    places, out = tmp_path / "p.json", tmp_path / "plan.json"
    places.write_text(json.dumps([HOSPITAL]))
    args = ["--places", str(places), "--out", str(out), "--limit-gb", "1"]
    assert mp.main(["--bbox=-105.3,39.9,-105.1,40.1", *args]) == 0
    assert json.loads(out.read_text())["limit_gb"] == 1
    assert mp.main(["--bbox=5,5,1,1", *args]) == 2
    assert "refused" in capsys.readouterr().err


def test_every_kind_the_reader_finds_has_a_weight() -> None:
    spec = importlib.util.spec_from_file_location(
        "ftx_map_places", ROOT / "tools" / "ftx-map-places.py"
    )
    assert spec is not None and spec.loader is not None
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    kinds = {k for values in reader.TAGS.values() for k in values.values()}
    assert kinds == set(mp.PLACES)
    assert reader.kind_of({"aeroway": "heliport", "name": "x"}) == "helipad"
    assert reader.kind_of({"amenity": "cafe"}) is None
