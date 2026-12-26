"""Tests for the TAK host's clock from phones (os/ftx-2027-iec/ftx_clock.py)."""

from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path
from typing import Any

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


def run_with(
    tmp_path: Path, held: dict[str, list[float]], tracking: str = LOCAL_ONLY
) -> tuple[Any, list[list[str]]]:
    """Run once on a node just started, with each phone's readings."""
    tmp_path.mkdir(exist_ok=True)
    samples, state = tmp_path / "samples.json", tmp_path / "clock.json"
    samples.write_text(
        json.dumps(
            {
                uid: {
                    "offset": r[-1],
                    "at": NOW - 5,
                    "recent": [[o, 100.0 + i] for i, o in enumerate(r)],
                }
                for uid, r in held.items()
            }
        )
    )
    calls: list[list[str]] = []

    def execute(cmd: list[str]) -> int:
        calls.append(cmd)
        return 0

    d = clk.run(samples, state, lambda: tracking, execute, now=lambda: NOW)
    return d, calls


def test_one_phone_sets_a_clock_that_started_behind(tmp_path: Path) -> None:
    """Program Owner, 2026-12-22: "Can we have the mules auto fix their time"."""
    d, calls = run_with(tmp_path, {"A": [309.0, 311.8, 312.0]})
    assert d.action == "step" and d.offset == 312.0 and d.reason == "set from one phone"
    assert [c[1] for c in calls] == ["manual", "settime"]
    d, _ = run_with(tmp_path / "again", {"A": [0.4, 0.5, 0.6]})
    assert d.action == "confirm" and d.reason == "matches one phone"


@pytest.mark.parametrize(
    "held",
    [
        {"A": [312.0, 312.0]},  # too few readings to trust
        {"A": [-312.0] * 3},  # back in time
        {"A": [366 * 86400.0] * 3},  # a phone with the wrong year
        {"A": [312.0] * 3, "B": [350.0] * 3},  # two that disagree
    ],
)
def test_few_phones_change_nothing_when_in_doubt(
    tmp_path: Path, held: dict[str, list[float]]
) -> None:
    d, calls = run_with(tmp_path, held)
    assert d.action == "keep" and "not confirmed" in d.reason and calls == []


def test_an_old_position_does_not_block_the_phones_that_agree(tmp_path: Path) -> None:
    """BB-95: on connecting, the server repeats the last position of people away."""
    away = [-900.0]
    d, _ = run_with(tmp_path, {"A": [62.0] * 3, "B": [62.1] * 3, "AWAY": away})
    assert d.action == "step" and d.reason == "set from two phones"
    d, _ = run_with(tmp_path / "one", {"A": [62.0] * 3, "AWAY": away})
    assert d.action == "step" and d.reason == "set from one phone"
    # A third phone that keeps reporting another time is a real disagreement.
    odd = {"A": [62.0] * 3, "B": [62.1] * 3, "C": [500.0] * 3}
    assert run_with(tmp_path / "odd", odd)[0].action == "keep"


def sources(offset: float, state: str = "~", reach: int = 377, last: int = 4) -> str:
    """`chronyc -c sources` as captured on a standby, 2026-12-22, with these values."""
    seen = f"{offset:.9f},{offset:.9f},0.001178000"
    return f"^,{state},10.77.0.1,8,4,{reach},{last},{seen}\n"


def test_a_standby_follows_its_host_after_the_phones_corrected_it() -> None:
    """BB-95: chrony took the 140 s jump for a bad source and stayed behind."""
    calls: list[list[str]] = []

    def execute(cmd: list[str]) -> int:
        calls.append(cmd[1:])
        return 0

    assert clk.follow(sources(-140.7), execute)
    assert calls == [["reset", "sources"], ["burst", "4/4"]]
    calls.clear()
    assert not clk.follow(sources(0.000336, "*"), execute)
    assert not clk.follow(sources(-140.7, "?", reach=0), execute)  # no answer
    assert not clk.follow(sources(-140.7, reach=376), execute)  # not the last time
    assert not clk.follow("", execute) and not clk.follow("^,~,x\n", execute)
    assert calls == []


def test_only_a_node_that_follows_a_host_runs_that_check() -> None:
    units = Path(clk.__file__).parent / "templates" / "units"
    unit = (units / "ftx-clock-save.service").read_text("utf-8")
    lines = [x for x in unit.splitlines() if x.startswith("ExecStart")]
    assert [x.split()[-1] for x in lines] == ["follow", "save"]
    assert lines[0].startswith("ExecStart=-")  # the time is saved whatever happens


def test_one_phone_moves_the_clock_once_and_three_can_correct_it(
    tmp_path: Path,
) -> None:
    d, _ = run_with(tmp_path, {"A": [312.0] * 3})
    assert d.action == "step"
    state, samples = tmp_path / "clock.json", tmp_path / "samples.json"
    calls: list[list[str]] = []

    def later(*offsets: float) -> Any:  # noqa: ANN401
        after = json.loads(state.read_text())["set_mono"] + 1
        samples.write_text(
            json.dumps(
                {
                    f"P{i}": {
                        "offset": o,
                        "at": NOW,
                        "recent": [[o, after + n] for n in range(3)],
                    }
                    for i, o in enumerate(offsets)
                }
            )
        )
        for _ in range(clk.DRIFT_CHECKS):
            d = clk.run(
                samples,
                state,
                lambda: LOCAL_ONLY,
                lambda c: calls.append(c) or 0,
                now=lambda: NOW,
            )
        return d

    assert later(900.0).action == "keep" and calls == []
    assert later(-300.0, -300.2, -300.1).action == "step" and calls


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
        json.dumps(
            {
                f"p{i}": {"offset": 44.0 + i / 10, "at": later, "mono": math.inf}
                for i in range(3)
            }
        )
    )
    clk.run(samples, state, lambda: "", lambda _cmd: 0, lambda: later)
    got = json.loads(state.read_text())
    assert got["source"] == "administrator" and got["set_at"] == int(now)
    assert got["phones_offset"] == pytest.approx(44.1)


def test_the_record_says_when_network_time_has_gone(tmp_path: Path) -> None:
    """The clock keeps its source, so that alone cannot say it is still checked."""
    samples, state = tmp_path / "samples.json", tmp_path / "clock.json"
    samples.write_text("{}")
    here = "C0A80001,192.168.0.1,3" + ",0" * 10 + ",Normal"
    gone = "7F7F0101,,10" + ",0" * 10 + ",Normal"
    for tracking, network in ((here, True), (gone, False)):
        clk.run(samples, state, lambda t=tracking: t, lambda _cmd: 0)
        got = json.loads(state.read_text())
        assert (got["source"], got["network"]) == ("network", network)


def _drift_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple:
    """Return a clock already set, a way to run a check, and the commands it ran."""
    samples, state = tmp_path / "samples.json", tmp_path / "clock.json"
    mono, calls = [1000.0], []
    monkeypatch.setattr(clk.time, "monotonic", lambda: mono[0])
    clk.set_offset(1.0, state, lambda _c: 0, now=lambda: NOW)

    def execute(cmd: list[str]) -> int:
        calls.append(cmd)
        return 0

    def check(*offsets: float, taken: float | None = None) -> object:
        mono[0] += 60
        at = mono[0] - 5 if taken is None else taken
        samples.write_text(
            json.dumps(
                {
                    f"p{i}": {"offset": o, "at": NOW, "mono": at}
                    for i, o in enumerate(offsets)
                }
            )
        )
        return clk.run(samples, state, lambda: LOCAL_ONLY, execute, now=lambda: NOW)

    return state, check, calls


def test_phones_correct_a_clock_that_was_set_wrong(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """2026-12-19: 155 s slow, and the first setting stood until a restart."""
    state, check, calls = _drift_run(tmp_path, monkeypatch)
    for _ in range(clk.DRIFT_CHECKS - 1):
        assert check(155.4, 155.3, 155.6).action == "keep" and calls == []
    d = check(155.4, 155.3, 155.6)
    assert d.action == "step" and d.offset == pytest.approx(155.4)
    assert "+155 s" in d.reason and [c[1] for c in calls] == ["manual", "settime"]
    assert json.loads(state.read_text())["source"] == "phones"
    # The readings it acted on are not used against the corrected clock.
    for _ in range(clk.DRIFT_CHECKS + 1):
        assert check(155.4, 155.3, 155.6, taken=1100.0).action == "keep"
    assert len(calls) == 2


def test_one_odd_check_or_too_few_phones_does_not_correct(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, check, calls = _drift_run(tmp_path, monkeypatch)
    far, near = (30.0, 30.1, 30.2), (0.1, 0.2, 0.3)
    for offsets in (far, far, near, far, far, (30.0, 30.1), far, far):
        assert check(*offsets).action == "keep"
    small = (clk.DRIFT_S - 1,) * 3
    for _ in range(clk.DRIFT_CHECKS + 1):
        assert check(*small).action == "keep"
    assert calls == []


def test_the_drift_limit_is_where_the_status_page_turns_bad() -> None:
    status = (Path(clk.__file__).parent / "ftx_status.py").read_text("utf-8")
    assert f"CLOCK_DIFFERS_S = {clk.DRIFT_S}" in status


def test_late_messages_do_not_turn_the_clock_back() -> None:
    """2026-12-19: twelve phones connected at once and all read 6 s behind."""
    held = {
        f"p{i}": {
            "offset": -6.0,
            "at": NOW,
            "mono": 500.0,
            "recent": [[90.0, 100.0], [-0.3, 400.0], [-6.0, 500.0]],
        }
        for i in range(4)
    }
    best = clk.since_set(held, 200.0)  # the 90 s reading is from before
    assert {s["offset"] for s in best.values()} == {-0.3}
    assert clk.correct_drift(best, NOW, clk.DRIFT_CHECKS) == (None, 0)
    assert clk.since_set(held, 500.0) == {}
