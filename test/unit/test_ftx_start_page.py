"""Tests for the setup page's Starting points step (ftx_start_page.py)."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
OS = ROOT / "os" / "ftx-2027-iec"
sys.path.insert(0, str(OS))


def _load(name: str) -> Any:  # noqa: ANN401
    spec = importlib.util.spec_from_file_location(name, OS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


pl = _load("ftx_places")
points = _load("ftx_points")
start = _load("ftx_start_points")
sp = _load("ftx_start_page")

KIND = points.LAYERS[0]


def _position(text: str) -> tuple[float, float]:
    lat, lon = text.split(",")
    return float(lat), float(lon)


@pytest.fixture
def step(tmp_path: Path) -> Any:  # noqa: ANN401
    """Build the page on a node with 60 made-up places of one kind."""
    places = [
        points.Place(f"id{n}", f"TEST <{n:02d}>", 38.0 + n / 1000, -98.0, "made up")
        for n in range(60)
    ]
    kml = points.kml(KIND, places, "2026-12-22", "a made-up area")
    layer = {"id": KIND.ident, "state": pl.OK, "count": 60, "day": "2026-12-22"}
    req = {"area": [-98.5, 37.5, -97.5, 38.5], "layers": [layer]}
    pl.install(req | {"files": {KIND.ident: kml}}, tmp_path / "places")
    list_path = tmp_path / "start" / "points.json"
    list_path.parent.mkdir()
    page = "var z=4,cx=3,cy=6;"
    return sp.StartPage(tmp_path / "places", _position, page, list_path)


def _ticks(html: str) -> list[str]:
    return re.findall(r"name=tick\d+ value=(\S+?)>", html)


def test_places_are_searched_and_shown_25_at_a_time(step: Any) -> None:  # noqa: ANN401
    first = step.body("t", {"kind": KIND.ident})
    assert "60 places, page 1 of 3" in first and len(_ticks(first)) == 25
    assert "TEST &lt;00&gt;" in first and "TEST <" not in first
    last = step.body("t", {"kind": KIND.ident, "page": "99"})
    assert "page 3 of 3" in last and len(_ticks(last)) == 10
    one = step.body("t", {"kind": KIND.ident, "find": "test 07"})
    assert "1 places" in one and "TEST &lt;07&gt;" in one
    assert "No place matches" in step.body("t", {"kind": KIND.ident, "find": "zz"})
    assert "Add from places" in step.body("t", {"kind": "../../etc"})


def test_nothing_is_shared_until_share(step: Any) -> None:  # noqa: ANN401
    two = _ticks(step.body("t", {"kind": KIND.ident}))[:2]
    step.act({"do": "add", "kind": KIND.ident, "tick0": two[0], "tick1": two[1]})
    step.act({"do": "drop", "position": "38.5, -98.5", "label": "MEET", "note": "a"})
    assert not step.path.exists()
    assert "Changes not shared yet" in step.summary()
    assert "3 of 50" in step.body("t", {})
    step.act({"do": "share", "name": "Day one"})
    shared = json.loads(step.path.read_text("utf-8"))
    assert shared["name"] == "Day one"
    assert [p["label"] for p in shared["points"]] == ["TEST <00>", "TEST <01>", "MEET"]
    assert "Day one: 3 shared" in step.summary()
    assert "Not shared yet" not in step.body("t", {})


def test_a_place_keeps_the_id_its_own_layer_gives_it(step: Any) -> None:  # noqa: ANN401
    """With another ID, a phone that has the layer would show the place twice."""
    package = step.places / pl.CURRENT / pl.marker_name(KIND)
    with zipfile.ZipFile(package) as z:
        cots = [z.read(n) for n in z.namelist() if n.endswith(".cot")]
    layer = {ET.fromstring(c).get("uid") for c in cots}  # noqa: S314 (just made)
    assert {p["uid"] for p in sp.places_of(KIND.ident, step.places)} == layer


def test_a_removed_point_leaves_the_phones_only_when_shared(step: Any) -> None:  # noqa: ANN401
    step.act({"do": "drop", "position": "38.5, -98.5", "label": "MEET"})
    step.act({"do": "share", "name": "Day one"})
    uid = step.points()[0]["uid"]
    step.act({"do": "remove", "uid": uid})
    assert "1 will be taken off every phone" in step.body("t", {})
    assert step.shared()["points"]
    step.act({"do": "undo"})
    assert [p["uid"] for p in step.points()] == [uid]
    step.act({"do": "remove", "uid": uid})
    step.act({"do": "share", "name": "Day one"})
    assert step.shared()["removed"][0]["uid"] == uid


def test_bad_input_is_refused_and_changes_nothing(step: Any) -> None:  # noqa: ANN401
    for form in (
        {"do": "nonsense"},
        {"do": "add", "kind": KIND.ident},
        {"do": "add", "kind": "../x", "tick0": "a"},
        {"do": "drop", "position": "38.5, -98.5"},
        {"do": "drop", "position": "95, -98.5", "label": "MEET"},
    ):
        with pytest.raises(ValueError):
            step.act(form)
    ids = [p["uid"] for p in sp.places_of(KIND.ident, step.places)]
    everything = {f"tick{n}": uid for n, uid in enumerate(ids)}
    with pytest.raises(start.ListError, match="At most 50"):
        step.act({"do": "add", "kind": KIND.ident} | everything)
    assert step.points() == [] and not step.path.exists()


def test_the_map_opens_at_the_places(step: Any) -> None:  # noqa: ANN401
    # Longitude -98 and latitude 38 at zoom 9.
    assert "var z=9,cx=116,cy=197;" in step.body("t", {})
