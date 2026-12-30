"""Tests for the range walk recorder (test/ftx-2027-iec/range_log.py, O-26, B-52)."""

from __future__ import annotations

import importlib.util
import json
import math
import random
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2] / "test" / "ftx-2027-iec"
_spec = importlib.util.spec_from_file_location("range_log", ROOT / "range_log.py")
assert _spec is not None and _spec.loader is not None
r = importlib.util.module_from_spec(_spec)
sys.modules["range_log"] = r
_spec.loader.exec_module(r)

OURS = "!0000aaaa"
#: A made-up place, in the sea.
LAT, LON = 10.0, -30.0
M_PER_DEG = 111_320.0


def packet(**change: Any) -> dict[str, Any]:  # noqa: ANN401
    """Return a position as the Meshtastic library gives it, heard directly."""
    p = {
        "fromId": OURS,
        "rxTime": 1_800_000_000,
        "rxRssi": -80,
        "rxSnr": 6.0,
        "hopStart": 3,
        "hopLimit": 3,
        "decoded": {
            "portnum": "POSITION_APP",
            "position": {"latitude": LAT, "longitude": LON, "precisionBits": 32},
        },
    }
    return {**p, **change}


def test_a_position_heard_directly_is_recorded() -> None:
    assert r.reading(packet(), {OURS}) == {
        "time": 1_800_000_000,
        "radio": OURS,
        "lat": LAT,
        "lon": LON,
        "rssi": -80,
        "snr": 6.0,
    }


def test_a_radio_nobody_named_is_never_recorded() -> None:
    assert r.reading(packet(fromId="!0000bbbb"), {OURS}) is None


def test_a_relayed_packet_has_the_relays_strength_and_is_left_out() -> None:
    assert r.reading(packet(hopLimit=2), {OURS}) is None


def test_the_last_hop_is_relayed_though_the_library_omits_a_zero() -> None:
    p = packet()
    del p["hopLimit"]
    assert r.reading(p, {OURS}) is None


def test_a_radio_too_old_to_say_how_far_it_came_is_left_out() -> None:
    p = packet()
    del p["hopStart"], p["hopLimit"]
    assert r.reading(p, {OURS}) is None


def test_a_place_rounded_for_privacy_is_left_out() -> None:
    p = packet()
    p["decoded"]["position"]["precisionBits"] = 13
    assert r.reading(p, {OURS}) is None


def test_a_message_and_a_packet_nobody_can_read_are_left_out() -> None:
    text = {"portnum": "TEXT_MESSAGE_APP", "text": "hello"}
    assert r.reading(packet(decoded=text), {OURS}) is None
    p = packet()
    del p["decoded"]
    assert r.reading(p, {OURS}) is None


def test_a_position_with_no_strength_or_no_fix_is_left_out() -> None:
    p = packet()
    del p["rxRssi"]
    assert r.reading(p, {OURS}) is None
    assert r.reading(packet(decoded={"portnum": "POSITION_APP"}), {OURS}) is None


def test_below_the_noise_the_ratio_is_counted_too() -> None:
    assert r.strength({"rssi": -110, "snr": -10.0}) == -120
    assert r.strength({"rssi": -80, "snr": 6.0}) == -80


def walk(noise_db: float, places: int = 36, seed: int = 1) -> list[dict[str, Any]]:
    """Return readings around LAT, LON, by the usual loss with distance."""
    rnd = random.Random(seed)  # noqa: S311
    out = []
    for i in range(places):
        angle, d = 2 * math.pi * i / places, rnd.uniform(60, 600)
        out.append(
            {
                "time": i,
                "radio": OURS,
                "lat": LAT + d * math.cos(angle) / M_PER_DEG,
                "lon": LON
                + d * math.sin(angle) / (M_PER_DEG * math.cos(math.radians(LAT))),
                "rssi": -40 - 30 * math.log10(d) + rnd.gauss(0, noise_db),
                "snr": 5.0,
            }
        )
    return out


def test_a_clean_walk_finds_the_radio() -> None:
    e = r.estimate(walk(0))
    assert r.distance_m((e.lat, e.lon), (LAT, LON)) < 40


@pytest.mark.parametrize("seed", range(5))
def test_a_noisy_walk_has_the_radio_inside_the_area(seed: int) -> None:
    e = r.estimate(walk(6, seed=seed))
    assert r.distance_m((e.lat, e.lon), (LAT, LON)) <= e.radius_m


def test_more_noise_gives_no_smaller_an_area() -> None:
    assert r.estimate(walk(12)).radius_m > r.estimate(walk(0)).radius_m


def test_standing_still_is_not_a_walk() -> None:
    still = [{**walk(0)[0], "time": i} for i in range(200)]
    with pytest.raises(r.TooFewPlacesError):
        r.estimate(still)


def test_the_report_says_how_far_off_it_was(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    f = tmp_path / "walk.jsonl"
    f.write_text("".join(json.dumps(x) + "\n" for x in walk(0)))
    assert r.main(["estimate", str(f), "--true-place", f"{LAT},{LON}"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["off_by_m"] < 40
    assert said["inside_area"] is True
    assert said["places"] == 36


def test_too_few_places_is_said_plainly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    f = tmp_path / "walk.jsonl"
    f.write_text(json.dumps(walk(0)[0]) + "\n")
    assert r.main(["estimate", str(f)]) == 1
    assert "places" in capsys.readouterr().err


def test_recording_needs_a_radio_named() -> None:
    with pytest.raises(SystemExit):
        r.main(["record", "--dev", "/dev/null", "--out", "x"])
