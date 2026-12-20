"""Tests for the TAK host's clock from phones (os/ftx-2027-iec/ftx_clock.py)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "ftx_clock", ROOT / "os" / "ftx-2027-iec" / "ftx_clock.py"
)
assert spec is not None and spec.loader is not None
clk = importlib.util.module_from_spec(spec)
sys.modules["ftx_clock"] = clk
spec.loader.exec_module(clk)

# `chronyc -c tracking` from chrony 4 running the host's own settings (local
# stratum 8, manual) with no source, captured 2026-12-18 on the cloud lab
# machine (chronyd -x, so the machine's clock was not touched).
LOCAL_ONLY = (
    "7F7F0101,,8,1797614050.067359274,0.000000000,0.000000000,0.000000000,"
    "0.000,0.000,0.000,0.000000000,0.000000000,0.0,Normal"
)
# The same report's shape with an internet server as the reference; written
# for this test, not captured.
ON_NETWORK = (
    "C0000201,192.0.2.1,3,1797614050.0,0.0001,0.0001,0.0002,"
    "1.0,0.0,0.1,0.02,0.01,64.0,Normal"
)
NOW = 1_800_000_000.0  # 2027-01-15, after EARLIEST_PLAUSIBLE


def phones(*offsets: float, age: float = 10) -> dict[str, dict[str, float]]:
    return {
        f"ANDROID-{i}": {"offset": o, "at": NOW - age} for i, o in enumerate(offsets)
    }


def test_chrony_local_mode_is_not_network_time() -> None:
    assert clk.network_time(LOCAL_ONLY) is False
    assert clk.network_time(ON_NETWORK) is True
    assert clk.network_time("") is None
    unsynced = ON_NETWORK.replace("Normal", "Not synchronised")
    assert clk.network_time(unsynced) is False


def test_three_agreeing_phones_step_the_clock_to_their_median() -> None:
    d = clk.decide(phones(300.2, 300.9, 299.8, 301.0), NOW, False, False)
    assert d.action == "step"
    assert d.offset is not None and abs(d.offset - 300.55) < 1e-9
    assert d.phones == 4


def test_fewer_phones_than_required_change_nothing() -> None:
    few = [300.0] * (clk.MIN_PHONES - 1)
    d = clk.decide(phones(*few), NOW, False, False)
    assert d.action == "keep" and d.offset is None
    assert "not confirmed" in d.reason


def test_one_wrong_phone_cannot_move_the_clock() -> None:
    # Two phones agree, one is a day out: below MIN_PHONES agreeing.
    d = clk.decide(phones(300.0, 300.5, 86_400.0), NOW, False, False)
    assert d.action == "keep"
    # With three that agree, the outlier is left out of the median.
    d = clk.decide(phones(300.0, 300.5, 300.4, 86_400.0), NOW, False, False)
    assert d.action == "step" and d.offset is not None and d.offset < 301


def test_phones_that_disagree_by_more_than_the_limit_change_nothing() -> None:
    spread = clk.AGREE_S * 1.6
    d = clk.decide(phones(0.0, spread, 2 * spread), NOW, False, False)
    assert d.action == "keep" and "disagree" in d.reason


def test_a_small_offset_confirms_without_stepping() -> None:
    small = clk.STEP_S / 2
    d = clk.decide(phones(small, small, small), NOW, False, False)
    assert d.action == "confirm" and d.reason == "matches the phones"


def test_network_time_or_an_earlier_setting_wins_over_phones() -> None:
    p = phones(300.0, 300.0, 300.0)
    assert clk.decide(p, NOW, True, False).action == "keep"
    assert clk.decide(p, NOW, False, True).action == "keep"


def test_stale_samples_and_implausible_times_are_not_used() -> None:
    old = phones(300.0, 300.0, 300.0, age=clk.SAMPLE_AGE_S + 1)
    assert clk.decide(old, NOW, False, False).action == "keep"
    back = clk.EARLIEST_PLAUSIBLE - NOW - 86_400
    d = clk.decide(phones(back, back, back), NOW, False, False)
    assert d.action == "keep" and "implausible" in d.reason


def test_run_steps_once_and_then_leaves_the_clock_to_chrony(tmp_path: Path) -> None:
    samples, state = tmp_path / "samples.json", tmp_path / "run" / "clock.json"
    samples.write_text(json.dumps(phones(120.0, 120.4, 119.9)))
    calls: list[list[str]] = []

    def execute(cmd: list[str]) -> int:
        calls.append(cmd)
        return 0

    d = clk.run(samples, state, lambda: LOCAL_ONLY, execute, now=lambda: NOW)
    assert d.action == "step"
    assert [c[1] for c in calls] == ["manual", "settime"]
    assert json.loads(state.read_text())["source"] == "phones"
    # The next run, with the same samples, does not step again.
    d = clk.run(samples, state, lambda: LOCAL_ONLY, execute, now=lambda: NOW + 60)
    assert d.action == "keep" and len(calls) == 2
    assert json.loads(state.read_text())["source"] == "phones"


def test_run_records_network_time_and_then_ignores_phones(tmp_path: Path) -> None:
    samples, state = tmp_path / "samples.json", tmp_path / "clock.json"
    samples.write_text(json.dumps(phones(120.0, 120.0, 120.0)))
    calls: list[list[str]] = []
    clk.run(samples, state, lambda: ON_NETWORK, calls.append, now=lambda: NOW)
    assert json.loads(state.read_text())["source"] == "network"
    # Internet lost: chrony falls back to local mode, the clock stays.
    d = clk.run(samples, state, lambda: LOCAL_ONLY, calls.append, now=lambda: NOW)
    assert d.action == "keep" and calls == []


def test_a_refused_settime_leaves_the_clock_unconfirmed(tmp_path: Path) -> None:
    samples, state = tmp_path / "samples.json", tmp_path / "clock.json"
    samples.write_text(json.dumps(phones(120.0, 120.0, 120.0)))
    d = clk.run(samples, state, lambda: LOCAL_ONLY, lambda c: 1, now=lambda: NOW)
    assert d.action == "keep" and "refused" in d.reason
    assert json.loads(state.read_text())["source"] == "none"


def test_the_administrators_phone_sets_the_clock_alone(tmp_path: Path) -> None:
    state = tmp_path / "clock.json"
    calls: list[list[str]] = []

    def execute(cmd: list[str]) -> int:
        calls.append(cmd)
        return 0

    d = clk.set_offset(-45.0, state, execute, now=lambda: NOW)
    assert d.action == "step" and len(calls) == 2
    assert json.loads(state.read_text())["source"] == "administrator"
    back = clk.EARLIEST_PLAUSIBLE - NOW - 1
    d = clk.set_offset(back, state, execute, now=lambda: NOW)
    assert d.action == "keep" and len(calls) == 2


def test_each_setting_first_clears_what_chrony_remembers(tmp_path: Path) -> None:
    """Two settings in one run made the host gain 7 s a minute (2026-12-19)."""
    samples, state = tmp_path / "samples.json", tmp_path / "clock.json"
    samples.write_text(json.dumps(phones(-85.0, -85.1, -85.2)))
    calls: list[list[str]] = []

    def execute(cmd: list[str]) -> int:
        calls.append(cmd)
        return 0

    clk.run(samples, state, lambda: LOCAL_ONLY, execute, now=lambda: NOW)
    clk.set_offset(155.5, state, execute, now=lambda: NOW)
    assert [c[1:3] for c in calls[::2]] == [["manual", "reset"]] * 2
    assert [c[1] for c in calls[1::2]] == ["settime", "settime"]


def test_phone_readings_do_not_outlive_a_restart() -> None:
    """Readings from before a restart sent the clock the wrong way."""
    assert clk.SAMPLES.parts[:2] == ("/", "run")
    render = Path(clk.__file__).parent / "ftx_render.py"
    assert f"--clock-samples {clk.SAMPLES.as_posix()} " in render.read_text("utf-8")


def test_settime_is_given_local_time_to_the_second() -> None:
    cmd = clk.settime_command(NOW + 0.6)
    assert cmd[:2] == [clk.CHRONYC, "settime"]
    assert len(cmd[2]) == len("2027-01-15 08:00:01")


def test_the_saved_time_advances_and_a_wrong_clock_cannot_pull_it_back(
    tmp_path: Path,
) -> None:
    """BB-1: the Pi started again at 14:25 after every restart."""
    saved = tmp_path / "timesync" / "clock"
    assert clk.save_time(saved, 1000.0, confirmed=False)
    assert clk.save_time(saved, 1060.0, confirmed=False)
    assert saved.stat().st_mtime == 1060.0
    assert not clk.save_time(saved, 500.0, confirmed=False)
    assert saved.stat().st_mtime == 1060.0
    # A confirmed clock also corrects a time saved from a clock set too far on.
    assert clk.save_time(saved, 800.0, confirmed=True)
    assert saved.stat().st_mtime == 800.0


def test_the_record_says_when_the_clock_was_set_and_how_phones_differ(
    tmp_path: Path,
) -> None:
    """BB-26: 44 s slow, and the row said ok."""
    now = clk.EARLIEST_PLAUSIBLE + 1000
    state, samples = tmp_path / "clock.json", tmp_path / "samples.json"
    clk.set_offset(1.0, state, lambda _cmd: 0, lambda: now)
    later = now + 3600
    samples.write_text(
        json.dumps({f"p{i}": {"offset": 44.0 + i / 10, "at": later} for i in range(3)})
    )
    clk.run(samples, state, lambda: "", lambda _cmd: 0, lambda: later)
    got = json.loads(state.read_text())
    assert got["source"] == "administrator" and got["set_at"] == int(now)
    assert got["phones_offset"] == pytest.approx(44.1)
