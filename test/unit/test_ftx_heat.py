"""Tests for os/ftx-2027-iec/ftx_heat.py: each node's heat and power history."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ftx_heat", ROOT / "os" / "ftx-2027-iec" / "ftx_heat.py"
)
assert _spec and _spec.loader
h = importlib.util.module_from_spec(_spec)
sys.modules["ftx_heat"] = h
_spec.loader.exec_module(h)

DAY = 86400
NOW = 1_800_000_000.0  # 2027-01-15 08:00 UTC


def board(tmp_path: Path, temp: str = "64231") -> Path:
    """Write the kernel files a Pi 4 has."""
    for rel, text in (
        ("sys/class/thermal/thermal_zone0/temp", temp),
        ("sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq", "1800000"),
        ("proc/loadavg", "0.79 0.97 0.77 1/300 4242"),
    ):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n")
    return tmp_path


def test_a_reading_is_one_line_with_a_header_once(tmp_path: Path) -> None:
    root, out = board(tmp_path / "root"), tmp_path / "heat"
    for minute in range(2):
        path = h.log(out, NOW + 60 * minute, root, lambda: "throttled=0x50000\n")
    assert path.read_text().splitlines() == [
        "time,temp_c,throttled,mhz,load",
        "2027-01-15T08:00:00Z,64.2,0x50000,1800,0.79",
        "2027-01-15T08:01:00Z,64.2,0x50000,1800,0.79",
    ]


def test_what_a_board_does_not_have_is_left_empty(tmp_path: Path) -> None:
    path = h.log(tmp_path / "heat", NOW, tmp_path / "none", lambda: None)
    assert path.read_text().splitlines()[1] == "2027-01-15T08:00:00Z,,,,"


def test_a_week_of_days_is_kept_and_nothing_else_is_touched(tmp_path: Path) -> None:
    root, out = board(tmp_path / "root"), tmp_path / "heat"
    for day in range(9):
        h.log(out, NOW + day * DAY, root, lambda: "throttled=0x0")
    (out / "notes.txt").write_text("mine")
    h.log(out, NOW + 9 * DAY, root, lambda: "throttled=0x0")
    days = sorted(p.name for p in out.glob("*.csv"))
    assert days == [f"2027-01-{d}.csv" for d in range(18, 25)]
    assert (out / "notes.txt").exists()


def test_the_summary_gives_each_day_its_hottest_and_slowed_minutes(
    tmp_path: Path,
) -> None:
    out = tmp_path / "heat"
    for i, (temp, bits) in enumerate(
        [("64000", "0x0"), ("81500", "0x80008"), ("70000", "0x50005")]
    ):
        root = board(tmp_path / "root", temp)
        h.log(out, NOW + 60 * i, root, lambda b=bits: f"throttled={b}")
    (day,) = h.summary(out)
    assert day == (
        "2027-01-15: 3 readings, hottest 81.5 C at 08:01, "
        "2 slowed down, 1 with weak power"
    )
    # A line cut short by a power loss does not end the summary.
    with (out / "2027-01-15.csv").open("a") as f:
        f.write("2027-01-15T08:0")
    assert h.summary(out) == [day]


@pytest.mark.parametrize("text", ["", "throttled=?", "VCHI initialization failed"])
def test_an_unreadable_power_answer_is_empty(text: str) -> None:
    assert h.throttled(text) == ""
