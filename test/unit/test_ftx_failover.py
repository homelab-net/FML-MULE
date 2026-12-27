"""Tests for the TAK host takeover and step-down (os/ftx-2027-iec/ftx_failover.py)."""

from __future__ import annotations

import importlib.util
import inspect
import json
import subprocess
import sys
import threading
import types
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "ftx_failover", ROOT / "os" / "ftx-2027-iec" / "ftx_failover.py"
)
assert spec is not None and spec.loader is not None
fo = importlib.util.module_from_spec(spec)
sys.modules["ftx_failover"] = fo
spec.loader.exec_module(fo)
rp = fo._load("ftx_replica")
rd = fo._load("ftx_render")

S = fo.SILENCE_S
NOW = 10_000.0
#: A standby gateway that has listened since long before any test's silence.
LONG_AGO = NOW - 10 * S


def listening() -> float:
    return LONG_AGO


def hb(ago: float, epoch: int = 0, state: str = "up") -> dict:
    return {
        "from": "!host",
        "epoch": epoch,
        "state": state,
        "heard_monotonic": NOW - ago,
    }


def test_the_default_is_the_program_owners_three_minutes() -> None:
    assert S == 180.0


def test_a_check_near_the_end_of_the_silence_waits_for_it() -> None:
    """BB-91: the 3 minutes ran out just after a check, and 15 s were lost."""
    left = fo.time_left
    # The latest of the three silences decides.
    assert left(NOW, NOW - S + 9, hb(S + 60), LONG_AGO) == 9
    assert left(NOW, NOW - S - 1, hb(S - 4), LONG_AGO) == 4
    assert left(NOW, NOW - S - 1, hb(S + 1), NOW - S + 2) == 2
    assert left(NOW, NOW - S, hb(S), LONG_AGO) == 0
    # The host answers, was never heard, or this node was not listening.
    assert left(NOW, None, hb(S), LONG_AGO) is None
    assert left(NOW, NOW - S, None, LONG_AGO) is None
    assert left(NOW, NOW - S, hb(S), None) is None
    assert left(NOW, NOW - S, {"heard_monotonic": "x"}, LONG_AGO) is None

    slept: list[float] = []
    asked: list[float] = []
    done = {"role": "standby", "action": "promote"}

    def ran(first: dict[str, Any], due: float | None) -> bool:
        """Whether the check is finished here when the first one says this."""
        slept.clear()
        asked.clear()

        def finish(seconds: float) -> dict[str, Any]:
            asked.append(seconds)
            return done

        got = fo.check_when_due(lambda: first, lambda: due, finish, slept.append)
        assert got is (done if asked else first)
        return bool(asked)

    waits = {"role": "standby", "action": "wait"}
    early = fo.PROBE_TIMEOUT_S
    # The last question starts early, and its answer is in when the silence ends.
    assert ran(waits, 9.0) and slept == [9.0 - early] and asked == [early]
    assert ran(waits, 2.0) and slept == [] and asked == [2.0]
    # It ran out while the first question waited: this was put off by 15 s.
    assert ran(waits, 0.0) and slept == [] and asked == [0.0]
    for due in (None, fo.CHECK_S + 0.1):
        assert not ran(waits, due) and slept == []
    for first in (dict(done), {"role": "host"}):
        assert not ran(first, 9.0) and slept == []


def test_the_last_questions_go_on_until_the_silence_ends() -> None:
    """An answer in the last second still counts; no answer costs no more time."""

    def ask(end: float, takes: float, back_at: float) -> tuple[bool, float]:
        now = [0.0]

        def answers(wait: float) -> bool:
            assert wait >= 1.0  # a live host has time to answer
            if now[0] >= back_at:
                return True
            now[0] += min(wait, takes)
            return False

        def sleep(seconds: float) -> None:
            now[0] += seconds

        return fo.ask_until(end, answers, lambda: now[0], sleep), now[0]

    never = float("inf")
    for takes in (0.0, 0.4, 3.1, 60.0):  # refused, unreachable, or no reply at all
        came, at = ask(5.0, takes, never)
        assert not came and 5.0 <= at <= 6.0
    assert ask(5.0, 0.0, 4.0) == (True, 4.0)
    came, at = ask(0.0, 60.0, never)  # already over: asked once more all the same
    assert not came and at == 1.0


def test_the_silence_is_judged_after_the_last_question(tmp_path: Path) -> None:
    """Judged by when the question began, it was 5 s short, and 15 s were lost."""
    state = _standby_files(tmp_path)
    beat = tmp_path / "hb.json"
    now = [NOW]

    def check(answer: bool, heard: float, **more: Any) -> str:  # noqa: ANN401
        beat.write_text(json.dumps(hb(0) | {"heard_monotonic": heard}))
        outage = state / fo.FAILOVER_STATE.name
        outage.write_text(json.dumps({"halow_down_since": NOW - S + 5}))
        now[0] = NOW

        def probe(_address: str) -> bool:
            now[0] += 5
            return answer

        return fo.step(
            NOW,
            STANDBY,
            DEP,
            probe=probe,
            rp=rp,
            promote=lambda _number: 1,
            step_down=lambda _hb: None,
            state=state,
            outage_file=outage,
            heartbeat_file=beat,
            listening=listening,
            **more,
        )["action"]

    def clock() -> float:
        return now[0]

    assert check(False, NOW - S, clock=clock) == "promote"
    assert check(False, NOW - S) == "wait"  # not a second under the 3 minutes
    assert check(True, NOW - S, clock=clock) == "wait"  # it answered
    assert check(False, NOW + 4, clock=clock) == "wait"  # heard on LoRa meanwhile
    main = inspect.getsource(fo.main)
    assert "clock=time.monotonic," in main.split("def run(")[1].split("def finish(")[0]


def test_a_silence_is_noticed_between_checks() -> None:
    """BB-94: the 3 minutes began up to 15 s after the host went."""
    said = {"role": "standby", "action": "wait", "why": fo.HOST_ANSWERS}
    down = said | {"why": "the host is alive on LoRa"}

    def ask(replies: list[bool], first: dict[str, Any]) -> tuple[list[float], float]:
        now, runs = [100.0], []

        def run(at: float) -> dict[str, Any]:
            runs.append(at)
            return first if len(runs) == 1 else down

        left = iter(replies)
        fo.keep_asking(
            run,
            lambda: next(left, True),
            lambda: now[0],
            lambda s: now.__setitem__(0, now[0] + s),
        )
        return runs, now[0]

    # It counts from the question nobody answered, and a whole check follows.
    assert ask([True, False], said) == ([100.0, 106.0], 106.0)
    runs, end = ask([], said)
    assert runs == [100.0]
    # It ends before the next check is due, even if a last question times out.
    assert 100.0 < end <= 100.0 + fo.CHECK_S - fo.PROBE_TIMEOUT_S
    assert ask([False], down) == ([100.0], 100.0)  # already counting


def test_between_checks_the_tak_server_is_left_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BB-96: the TAK server starts a process for each connection."""
    asked: list[int] = []

    def connect(where: tuple[str, int], _wait: float) -> object:
        asked.append(where[1])
        raise OSError("nobody")

    monkeypatch.setattr(fo.socket, "create_connection", connect)
    assert not fo.web_port_answers("192.0.2.1")
    assert asked and fo.TAK_PORT not in asked
    main = inspect.getsource(fo.main)
    assert "lambda: web_port_answers(" in main
    assert "lambda: tak_port_answers(" not in main


def test_a_new_host_adds_its_radio_at_once() -> None:
    """BB-94: it waited for a 10 s timer, and only then counted its 15 s."""
    node = {"mesh_links": [{"interface": "wmesh0"}]}
    ran: list[list[str]] = []

    def run(args: list[str], **_: object) -> None:
        ran.append(args)

    assert fo.join_mesh(node, lambda _: True, run) and not ran
    assert not fo.join_mesh(node, lambda _: False, run)
    assert ran == [["/usr/bin/systemctl", "start", "--no-block", "ftx-mesh.service"]]

    def fails(*_: object, **__: object) -> None:
        raise OSError("no systemctl")

    assert not fo.join_mesh(node, lambda _: False, fails)


def test_the_check_interval_is_the_timers() -> None:
    units = ROOT / "os" / "ftx-2027-iec" / "templates" / "units"
    timer = (units / "ftx-failover.timer").read_text()
    assert f"OnUnitActiveSec={int(fo.CHECK_S)}s" in timer


def test_no_takeover_while_the_host_answers_over_halow() -> None:
    assert fo.decide_standby(NOW, None, hb(9999), True, 0)[0] == "wait"


def test_no_takeover_while_the_host_is_heard_on_lora() -> None:
    """HaLow down, host alive on LoRa: a broken link, not a dead host."""
    action, why = fo.decide_standby(NOW, NOW - 10 * S, hb(30), True, 0)
    assert action == "wait"
    assert "alive on LoRa" in why


def test_takeover_after_silence_on_both_for_the_set_time() -> None:
    def decide(halow: float, lora: float) -> str:
        got = fo.decide_standby(NOW, halow, hb(lora), True, 0, listening_since=LONG_AGO)
        return got[0]

    assert decide(NOW - S, S) == "promote"
    # One second short on either path is not enough.
    assert decide(NOW - S + 1, S) == "wait"
    assert decide(NOW - S, S - 1) == "wait"


def test_no_takeover_without_ever_hearing_the_host_on_lora() -> None:
    """With no LoRa path a dead host and a broken link look the same."""
    action, why = fo.decide_standby(NOW, NOW - 10 * S, None, True, 0)
    assert action == "wait"
    assert "never been heard on LoRa" in why


def test_no_takeover_without_a_copy_of_the_host() -> None:
    assert fo.decide_standby(NOW, NOW - 10 * S, hb(10 * S), False, 0)[0] == "wait"


def test_a_handover_is_taken_at_once() -> None:
    action, why = fo.decide_standby(NOW, None, hb(5, state="handover"), True, 0)
    assert (action, why) == ("promote", "the host handed over")
    # An old handover, or one from an older host, is not.
    assert fo.decide_standby(NOW, None, hb(S, state="handover"), True, 0)[0] == "wait"
    assert (
        fo.decide_standby(NOW, None, hb(5, epoch=1, state="handover"), True, 2)[0]
        == "wait"
    )


def test_a_host_steps_down_for_a_newer_host_only() -> None:
    assert fo.decide_host(NOW, hb(20, epoch=2), 1)[0] == "step_down"
    assert fo.decide_host(NOW, hb(20, epoch=1), 1)[0] == "serve"  # itself, or older
    assert fo.decide_host(NOW, hb(S, epoch=9), 1)[0] == "serve"  # not heard lately
    assert fo.decide_host(NOW, None, 0)[0] == "serve"


def test_a_host_that_steps_down_becomes_the_standby() -> None:
    own = {"name": "mule-a", "role": "authority", "index": 1, "address": "10.77.0.1"}
    dep = {"lan": {"prefix": "10.77.0.0/16", "authority_address": "10.77.0.1"}}
    node = fo.standby_node(own, dep, 2)
    assert (node["role"], node["index"], node["address"], node["authority"]) == (
        "access",
        2,
        "10.77.0.2",
        "10.77.0.1",
    )
    assert node["name"] == "mule-a"


def _standby_files(tmp: Path, copy: bool = True) -> Path:
    state = tmp / "state"
    (state / "replica").mkdir(parents=True)
    if copy:
        (state / "replica" / rp.SNAPSHOT).write_bytes(b"x")
        (state / "replica" / rp.MANIFEST).write_text(
            json.dumps({"epoch": rp.epoch(state), "created": 0})
        )
    return state


DEP = {"lan": {"prefix": "10.77.0.0/16", "authority_address": "10.77.0.1"}}
STANDBY = {"role": "access", "index": 2}


@pytest.mark.parametrize("interrupted", [False, True])
def test_the_standby_promotes_after_three_silent_minutes(
    tmp_path: Path, interrupted: bool
) -> None:
    state = _standby_files(tmp_path)
    if interrupted:
        directory = state / "replica"
        archive = directory / rp.SNAPSHOT
        manifest = directory / rp.MANIFEST
        metadata = json.loads(manifest.read_text())
        metadata["sha256"] = rp.sha256(archive)
        manifest.write_text(json.dumps(metadata))
        archive.rename(directory / rp.PENDING)
    beat = tmp_path / "hb.json"
    beat.write_text(json.dumps(hb(0)))
    promoted: list[int] = []

    def run(now: float) -> dict:
        return fo.step(
            now,
            STANDBY,
            DEP,
            probe=lambda _addr: False,
            rp=rp,
            promote=lambda _number: promoted.append(1) or 1,
            step_down=lambda _hb: None,
            state=state,
            outage_file=state / fo.FAILOVER_STATE.name,
            heartbeat_file=beat,
            listening=listening,
        )

    assert run(NOW)["action"] == "wait"  # HaLow just went down, host heard on LoRa
    assert run(NOW + S - 15)["action"] == "wait"
    got = run(NOW + S + 1)
    assert got["action"] == "promote"
    assert promoted == [1]


def test_a_takeover_cut_by_a_power_failure_is_begun_again(tmp_path: Path) -> None:
    """BB-67: a restart forgets what was heard on LoRa, and the host is still gone."""
    state = _standby_files(tmp_path)
    beat = tmp_path / "heartbeat.json"
    outage = tmp_path / "outage.json"
    begun = state / fo.TAKEOVER_BEGUN

    def run(
        now: float, cut: bool = False, answers: bool = False, since: float = 5.0
    ) -> str:
        def promote(number: int) -> int:
            if cut:
                raise KeyboardInterrupt
            return number + 1

        return fo.step(
            now,
            STANDBY,
            DEP,
            probe=lambda _a: answers,
            rp=rp,
            promote=promote,
            step_down=lambda _hb: None,
            state=state,
            outage_file=outage,
            heartbeat_file=beat,
            listening=lambda: since,
        )["action"]

    def power_cut() -> None:
        beat.write_text(json.dumps(hb(NOW)))
        outage.write_text(json.dumps({"halow_down_since": NOW}))
        with pytest.raises(KeyboardInterrupt):
            run(NOW + S + 1, cut=True)
        beat.unlink()
        outage.unlink()  # both are in /run

    # A standby that only restarted, with no takeover begun, still waits.
    assert [run(t) for t in (10, 11 + S, 900)] == ["wait"] * 3
    outage.unlink()
    power_cut()
    # The host gets the full silence again, on both paths.
    assert run(10) == "wait"
    assert run(9 + S) == "wait"
    assert run(11 + S, since=50.0) == "wait"  # its own radio came up later
    assert run(11 + S) == "promote"
    assert not begun.exists()
    # One sign of the host ends it: on HaLow, or on LoRa.
    power_cut()
    assert run(10, answers=True) == "wait"
    assert not begun.exists()
    assert [run(t) for t in (20, 21 + S)] == ["wait"] * 2
    outage.unlink()
    power_cut()
    beat.write_text(json.dumps(hb(12.0)))
    assert run(20) == "wait"
    assert not begun.exists()


def test_halow_coming_back_resets_the_wait(tmp_path: Path) -> None:
    state = _standby_files(tmp_path)
    beat = tmp_path / "hb.json"
    beat.write_text(json.dumps(hb(10 * S)))
    answers = iter([False, True, False, False])

    def run(now: float) -> str:
        return fo.step(
            now,
            STANDBY,
            DEP,
            probe=lambda _a: next(answers),
            rp=rp,
            promote=lambda _number: 1,
            step_down=lambda _hb: None,
            state=state,
            outage_file=state / fo.FAILOVER_STATE.name,
            heartbeat_file=beat,
        )["action"]

    assert run(NOW) == "wait"
    assert run(NOW + 100) == "wait"  # HaLow back: the count starts again
    assert run(NOW + 150) == "wait"
    assert run(NOW + 150 + S - 1) == "wait"


def test_only_the_standby_takes_over(tmp_path: Path) -> None:
    state = _standby_files(tmp_path)
    got = fo.step(
        NOW,
        {"role": "access", "index": 3},
        DEP,
        probe=lambda _a: False,
        rp=rp,
        promote=lambda _number: 1 / 0,
        step_down=lambda _hb: None,
        state=state,
        outage_file=state / fo.FAILOVER_STATE.name,
        heartbeat_file=tmp_path / "none.json",
    )
    assert got["action"] == "none"


def test_the_old_host_steps_down_when_it_hears_a_newer_one(tmp_path: Path) -> None:
    state = _standby_files(tmp_path, copy=False)
    rp.write_epoch(1, state)
    beat = tmp_path / "hb.json"
    beat.write_text(json.dumps(hb(20, epoch=2)))
    stepped: list[dict] = []
    got = fo.step(
        NOW,
        {"role": "authority", "index": 1},
        DEP,
        probe=lambda _a: True,
        rp=rp,
        promote=lambda _number: 1 / 0,
        step_down=stepped.append,
        state=state,
        outage_file=state / fo.FAILOVER_STATE.name,
        heartbeat_file=beat,
    )
    assert got["action"] == "step_down"
    assert stepped and stepped[0]["epoch"] == 2


def test_clock_rollback_does_not_make_future_handover_fresh() -> None:
    command = hb(-S, state="handover")
    assert fo.decide_standby(NOW, None, command, True, 0)[0] == "wait"
    assert (
        fo.decide_standby(command["heard_monotonic"], None, command, True, 0)[0]
        == "promote"
    )


def test_missing_or_nonfinite_heartbeat_time_cannot_establish_silence() -> None:
    for value in (None, False, "invalid", float("nan"), float("inf")):
        beat = hb(S)
        beat["heard_monotonic"] = value
        assert fo.decide_standby(NOW, NOW - S, beat, True, 0)[0] == "wait"
    assert fo.decide_standby(NOW, NOW - S, {}, True, 0)[0] == "wait"


def test_future_receipt_does_not_demote_the_current_host() -> None:
    assert fo.decide_host(NOW, hb(-S, epoch=2), 1)[0] == "serve"
    assert fo.decide_standby(NOW, NOW + S, hb(S), True, 0)[0] == "wait"


@pytest.mark.parametrize("bad", [False, True, None, -1, 1.5, "2"])
def test_bad_takeover_number_cannot_change_roles(bad: object) -> None:
    beat = {**hb(0, state="handover"), "epoch": bad}
    assert fo.decide_standby(NOW, None, beat, True, 0)[0] == "wait"
    beat.update(state="up")
    assert fo.decide_host(NOW, beat, 0)[0] == "serve"


def test_previous_host_silence_cannot_trigger_a_new_takeover() -> None:
    assert fo.decide_standby(NOW, NOW - S, hb(S), True, 1)[0] == "wait"
    assert (
        fo.decide_standby(NOW, NOW - S, {**hb(S), "state": "unknown"}, True, 0)[0]
        == "wait"
    )


@pytest.mark.parametrize("planned", [True, False])
def test_wait_for_copy_from_heard_host(tmp_path: Path, planned: bool) -> None:
    state = _standby_files(tmp_path)
    beat = tmp_path / "hb.json"
    number = rp.epoch(state) + 1
    beat.write_text(json.dumps(hb(0, number, "handover" if planned else "up")))
    calls = []

    def run(now: float) -> str:
        return fo.step(
            now,
            STANDBY,
            DEP,
            lambda _: planned,
            rp,
            lambda *args: calls.append(args) or number + 1,
            lambda _: pytest.fail("step down"),
            state,
            beat,
            outage_file=state / fo.FAILOVER_STATE.name,
            listening=listening,
        )["action"]

    manifest = state / "replica" / rp.MANIFEST
    manifest.unlink()
    if not planned:
        assert run(NOW) == "wait"
    now = NOW if planned else NOW + S
    for text in (
        None,
        "{",
        "null",
        json.dumps({"epoch": number - 1, "created": 0}),
        json.dumps({"epoch": number + 1, "created": 0}),
    ):
        if text is not None:
            manifest.write_text(text)
        assert run(now) == "wait"
        assert not calls
    manifest.write_text(json.dumps({"epoch": number, "created": 0}))
    assert run(now) == "promote"
    assert calls == [(number,)]


def test_heartbeat_during_failed_probe_cancels_takeover(tmp_path: Path) -> None:
    state = _standby_files(tmp_path)
    beat = tmp_path / "hb.json"
    beat.write_text(json.dumps(hb(S)))
    (state / fo.FAILOVER_STATE.name).write_text(
        json.dumps({"halow_down_since": NOW - S})
    )

    def probe(_: str) -> bool:
        beat.write_text(json.dumps(hb(0)))
        return False

    assert (
        fo.step(
            NOW,
            STANDBY,
            DEP,
            probe,
            rp,
            lambda _: pytest.fail("fresh heartbeat"),
            lambda _: pytest.fail("step down"),
            state,
            beat,
            outage_file=state / fo.FAILOVER_STATE.name,
        )["action"]
        == "wait"
    )


@pytest.mark.parametrize("planned", [True, False])
def test_interrupted_transfer_cannot_count_as_host_silence(
    tmp_path: Path, planned: bool
) -> None:
    state = _standby_files(tmp_path)
    marker = state / "replica" / rp.INTERRUPTED
    beat = tmp_path / "hb.json"
    calls = []

    def run(now: float) -> str:
        return fo.step(
            now,
            STANDBY,
            DEP,
            lambda _: False,
            rp,
            lambda n: calls.append(n) or n + 1,
            lambda _: pytest.fail("step down"),
            state,
            beat,
            outage_file=state / fo.FAILOVER_STATE.name,
            listening=listening,
        )["action"]

    beat.write_text(json.dumps(hb(0)))
    assert run(NOW) == "wait"
    marker.touch()
    later = NOW + S + 1
    if planned:
        beat.write_text(
            json.dumps({**hb(0, state="handover"), "heard_monotonic": later})
        )
    assert run(later) == "wait"
    assert not calls
    marker.unlink()
    if not planned:
        assert run(later) == "wait"
        later += S + 1
    assert run(later) == "promote"
    assert calls == [rp.epoch(state)]


def test_wall_clock_step_cannot_manufacture_silence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    state = _standby_files(tmp_path)
    (tmp_path / "node.yml").write_text(json.dumps(STANDBY))
    (tmp_path / "deployment.yml").write_text(json.dumps(DEP))
    beat = tmp_path / "hb.json"
    beat.write_text(json.dumps(hb(0)))
    monkeypatch.setattr(fo, "CONF", tmp_path)
    monkeypatch.setattr(fo, "FAILOVER_STATE", tmp_path / fo.FAILOVER_STATE.name)
    previous = state / "failover.json"
    previous.write_text(json.dumps({"halow_down_since": NOW + S}))
    monotonic = wall = NOW
    monkeypatch.setattr(
        fo, "time", SimpleNamespace(time=lambda: wall, monotonic=lambda: monotonic)
    )
    real_step = fo.step
    promotions = []

    def check(
        now: float,
        *args: object,
        outage_file: Path,
        listening: object,
        peer: object,
        clock: Callable[[], float],
    ) -> dict:
        assert clock() == monotonic
        assert listening is fo.gateway_listening_since  # what main passes
        assert peer is fo.heard_peer
        return real_step(
            now,
            STANDBY,
            DEP,
            lambda _: False,
            rp,
            lambda number: promotions.append(number) or number + 1,
            lambda _: pytest.fail("step down"),
            state,
            beat,
            outage_file=outage_file,
            listening=lambda: NOW - S,
            clock=clock,
        )

    monkeypatch.setattr(fo, "step", check)
    assert fo.main(["check"]) == 0
    assert not promotions
    wall += S * 2
    monotonic += S / 2
    assert fo.main(["check"]) == 0
    assert not promotions
    wall -= S * 3
    monotonic += S / 2
    assert fo.main(["check"]) == 0
    assert promotions == [rp.epoch(state)]


def test_pre_upgrade_wall_time_is_not_a_monotonic_receipt() -> None:
    old = {"epoch": 0, "state": "handover", "heard_at": NOW}
    assert fo.decide_standby(NOW, None, old, True, 0)[0] == "wait"
    old.update(state="up", epoch=1)
    assert fo.decide_host(NOW, old, 0)[0] == "serve"


def test_returning_host_stops_before_export_and_holds_after_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import yaml

    conf = tmp_path / "conf"
    conf.mkdir()
    state = _standby_files(tmp_path)
    node = {
        "role": "authority",
        "index": 1,
        "address": DEP["lan"]["authority_address"],
        "lora_device": "synthetic",
        "name": "example",
    }
    (conf / "node.yml").write_text(yaml.safe_dump(node))
    (conf / "deployment.yml").write_text(yaml.safe_dump(DEP))
    monkeypatch.setattr(fo, "CONF", conf)
    monkeypatch.setattr(fo, "STATE", state)
    load = fo._load
    ho = load("ftx_handover")
    monkeypatch.setattr(ho, "STATE_FILE", tmp_path / "handover.json")
    mine = {"ftx_replica": rp, "ftx_handover": ho}
    monkeypatch.setattr(fo, "_load", lambda name: mine.get(name) or load(name))
    steps = []

    def stop(cmd: list[str]) -> None:
        assert (conf / rp.ROLE_PENDING).exists()
        assert cmd[:2] == ["systemctl", "stop"]
        assert {"opentakserver", "nginx", "eud_handler_ssl", "ftx-lora-gw"}.issubset(
            cmd
        )
        steps.append("stop")

    def export(out: Path) -> None:
        assert out.parent == state and steps == ["stop"]
        steps.append("export")
        raise OSError("cut during export")

    monkeypatch.setattr(rp, "_run", stop)
    monkeypatch.setattr(rp, "export", export)

    def trigger(*args: object, **kwargs: object) -> dict:
        callback = args[6]
        assert callable(callback)
        callback(hb(0, epoch=rp.epoch(state) + 1))
        pytest.fail("unexpected return")

    monkeypatch.setattr(fo, "step", trigger)
    with pytest.raises(OSError, match="cut during export"):
        fo.main(["check"])
    for action in ("check", "handover"):
        with pytest.raises(SystemExit, match="unresolved"):
            fo.main([action])
    assert steps == ["stop", "export"]


def test_the_handover_command_reports_a_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    conf, state = tmp_path / "conf", tmp_path / "state"
    conf.mkdir()
    state.mkdir()
    (conf / "deployment.yml").write_text(yaml.safe_dump(DEP))
    monkeypatch.setattr(fo, "CONF", conf)
    monkeypatch.setattr(fo, "STATE", state)
    real = fo._load
    ho = real("ftx_handover")
    load = {"ftx_replica": rp, "ftx_handover": ho}
    monkeypatch.setattr(fo, "_load", lambda name: load.get(name) or real(name))
    monkeypatch.setattr(ho, "STATE_FILE", tmp_path / "handover.json")
    (conf / "node.yml").write_text(yaml.safe_dump({"role": "access", "index": 2}))
    with pytest.raises(SystemExit, match="not the TAK host"):
        fo.main(["handover"])
    (conf / "node.yml").write_text(yaml.safe_dump({"role": "authority", "index": 1}))
    with pytest.raises(SystemExit, match="no working Meshtastic radio"):
        fo.main(["handover"])
    assert json.loads((tmp_path / "handover.json").read_text())["phase"] == "failed"
    assert '"phase": "failed"' in capsys.readouterr().out
    # An unfinished role change is said on the page too, not only in the log.
    (tmp_path / "handover.json").unlink()
    (conf / rp.ROLE_PENDING).write_text("{}")
    with pytest.raises(SystemExit, match="unresolved"):
        fo.main(["handover"])
    said = json.loads((tmp_path / "handover.json").read_text())
    assert said["phase"] == "failed" and "unresolved" in said["why"]


# A takeover from a copy older than the host's latest block (2026-12-18) -------


@pytest.mark.parametrize(
    ("heard", "copy", "want"),
    [
        ("0123456789ab", "0123456789ab", "current"),
        ("0123456789ab", "ba9876543210", "older"),
        (None, "0123456789ab", "unknown"),
        ("0123456789ab", None, "unknown"),
    ],
)
def test_a_takeover_records_whether_the_copy_had_the_hosts_blocks(
    tmp_path: Path, heard: str | None, copy: str | None, want: str
) -> None:
    state = _standby_files(tmp_path)
    manifest = state / "replica" / rp.MANIFEST
    meta = json.loads(manifest.read_text())
    if copy is not None:
        meta["blocked"] = copy
    manifest.write_text(json.dumps(meta))
    beat = tmp_path / "hb.json"
    heartbeat = hb(0, state="handover")
    if heard is not None:
        heartbeat["blocked"] = heard
    beat.write_text(json.dumps(heartbeat))
    got = fo.step(
        NOW,
        STANDBY,
        DEP,
        probe=lambda _addr: False,
        rp=rp,
        promote=lambda _number: 4,
        step_down=lambda _hb: None,
        state=state,
        outage_file=state / fo.FAILOVER_STATE.name,
        heartbeat_file=beat,
    )
    # The host is gone: the takeover happens whatever the blocklist says.
    assert got["action"] == "promote" and f"blocked list {want}" in got["why"]
    record = json.loads((state / fo.TAKEOVER).read_text())
    assert record == {"epoch": 4, "blocked_list": want}


def test_a_failed_takeover_is_shown_until_one_works(tmp_path: Path) -> None:
    """BB-18."""
    note = tmp_path / fo.TAKEOVER_FAILED

    def promote(expected_epoch: int) -> int:
        if not note.exists():
            raise SystemExit("the snapshot does not match its manifest")
        return expected_epoch + 1

    node = types.SimpleNamespace(promote=promote)
    with pytest.raises(SystemExit):
        fo.try_promote(node, 4, tmp_path)
    assert "does not match" in note.read_text()
    assert fo.try_promote(node, 4, tmp_path) == 5
    assert not note.exists()


# --- BB-37: a host that starts holds its address back ---------------------------


class Clock:
    """A clock that moves only when the code under test sleeps."""

    def __init__(self) -> None:
        """Start at NOW."""
        self.t = NOW
        self.slept: list[float] = []

    def __call__(self) -> float:
        """Read the time."""
        return self.t

    def sleep(self, s: float) -> None:
        """Move the time on."""
        self.slept.append(s)
        self.t += s


def test_the_wait_is_the_program_owners_minute() -> None:
    assert fo.GATE_WAIT_S == 60.0


def test_only_a_deployment_with_a_standby_waits() -> None:
    standby = {"nodes": {"t": {"index": 2}}}
    waiting = {"nodes": {"t": {"index": None}}}
    assert not fo.needs_wait(0, None, 2)
    assert not fo.needs_wait(0, waiting, 2)
    assert fo.needs_wait(0, standby, 2)
    assert fo.needs_wait(1, None, 2)  # a takeover happened


def test_a_returning_host_asks_for_the_whole_minute_then_serves() -> None:
    clock, asked = Clock(), []
    got = fo.gate(
        True, lambda: asked.append(1) or False, lambda: None, 0, clock, clock.sleep
    )
    assert got["action"] == "serve"
    assert clock.t - NOW == fo.GATE_WAIT_S
    assert len(asked) == int(fo.GATE_WAIT_S / fo.GATE_EVERY_S) + 1


def test_a_returning_host_steps_down_when_another_answers_for_its_address() -> None:
    clock, asked = Clock(), []

    def answered() -> bool:
        asked.append(1)
        return len(asked) == 5  # the mesh found the other host after 12 s

    got = fo.gate(True, answered, lambda: None, 0, clock, clock.sleep)
    assert got["action"] == "step_down" and got["epoch"] is None
    assert clock.t - NOW == 4 * fo.GATE_EVERY_S


def test_a_returning_host_steps_down_on_a_newer_heartbeat() -> None:
    clock = Clock()
    got = fo.gate(True, lambda: False, lambda: hb(5, epoch=3), 2, clock, clock.sleep)
    assert (got["action"], got["epoch"]) == ("step_down", 3)
    older = fo.gate(True, lambda: False, lambda: hb(5, epoch=1), 2, clock, clock.sleep)
    assert older["action"] == "serve"


def test_a_lone_host_asks_once_and_serves_at_once() -> None:
    clock, asked = Clock(), []
    got = fo.gate(
        False, lambda: asked.append(1) or False, lambda: None, 0, clock, clock.sleep
    )
    assert got["action"] == "serve" and len(asked) == 1 and not clock.slept


def test_a_node_that_just_took_over_asks_for_15_s_once_the_mesh_is_up() -> None:
    """BB-65: the minute began before the mesh radio had joined (bench)."""
    clock = Clock()

    def joined() -> bool:
        return clock.t - NOW >= 12  # the radio joins 12 s into the wait

    got = fo.gate(
        True, lambda: False, lambda: None, 1, clock, clock.sleep, settled=joined
    )
    assert got["action"] == "serve"
    assert clock.t - NOW == 12 + fo.FRESH_WAIT_S - fo.ADDRESS_ASKS_S


def test_a_node_that_just_took_over_waits_the_minute_without_a_mesh() -> None:
    clock = Clock()
    got = fo.gate(
        True, lambda: False, lambda: None, 1, clock, clock.sleep, settled=lambda: False
    )
    assert got["action"] == "serve" and clock.t - NOW == fo.GATE_WAIT_S


def test_a_mesh_radio_that_drops_starts_the_short_wait_again() -> None:
    clock = Clock()

    def joined() -> bool:
        return clock.t - NOW != 9  # gone for one question

    fo.gate(True, lambda: False, lambda: None, 1, clock, clock.sleep, settled=joined)
    assert clock.t - NOW == 9 + fo.GATE_EVERY_S + fo.FRESH_WAIT_S - fo.ADDRESS_ASKS_S


def test_a_node_that_just_took_over_still_steps_down() -> None:
    clock = Clock()
    got = fo.gate(
        True,
        lambda: clock.t - NOW >= 9,
        lambda: None,
        1,
        clock,
        clock.sleep,
        settled=lambda: True,
    )
    assert got["action"] == "step_down"


@pytest.mark.parametrize(
    ("marker", "fresh"),
    [
        ({"role": "authority", "epoch": 3, "installed_boot": "old"}, True),
        ({"role": "authority", "epoch": 3, "installed_boot": "now"}, False),
        ({"role": "authority", "epoch": 3}, False),
        ({"role": "authority", "epoch": 2, "installed_boot": "old"}, False),
        ({"role": "access", "epoch": 3, "installed_boot": "old"}, False),
        ({"restoring": True}, False),
        (None, False),
    ],
)
def test_only_the_boot_that_finishes_a_takeover_is_fresh(
    tmp_path: Path, marker: dict | None, fresh: bool
) -> None:
    if marker is not None:
        (tmp_path / "role.pending").write_text(json.dumps(marker))
    path = tmp_path / "role.pending"
    assert fo.just_took_over(path, 3, None, tmp_path) is False
    assert fo.just_took_over(path, 3, "now", tmp_path) is fresh
    assert fo.just_took_over(path, 3, "now", tmp_path) is fresh  # the gate again
    if fresh:  # that boot was cut short: the next one waits the full minute
        assert fo.just_took_over(path, 3, "later", tmp_path) is False


@pytest.mark.parametrize("fresh", [True, False])
def test_the_gate_command_gives_only_a_takeover_the_short_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fresh: bool
) -> None:
    conf, state = tmp_path / "conf", tmp_path / "state"
    conf.mkdir()
    state.mkdir()
    link = [{"interface": "wmesh0"}]
    (conf / "node.yml").write_text(yaml.safe_dump({**HOST, "mesh_links": link}))
    (conf / "deployment.yml").write_text(yaml.safe_dump(DEP))
    rp.write_epoch(3, state)
    if fresh:
        marker = {"role": "authority", "epoch": 3, "installed_boot": "an older one"}
        (conf / "role.pending").write_text(json.dumps(marker))
    monkeypatch.setattr(fo, "CONF", conf)
    monkeypatch.setattr(fo, "STATE", state)
    monkeypatch.setattr(fo, "just_took_over", partial(fo.just_took_over, state=state))
    monkeypatch.setattr(fo, "_load", lambda name: rp if name == "ftx_replica" else rd)
    monkeypatch.setattr(rp, "_boot_id", lambda: "now")
    monkeypatch.setattr(fo, "has_carrier", lambda name: name == "wmesh0")
    given: dict = {}

    def gate(*_args: object, **kwargs: object) -> dict:
        given.update(kwargs)
        return {"action": "serve"}

    monkeypatch.setattr(fo, "run_gate", gate)
    assert fo.main(["gate"]) == 0
    assert (given["settled"] is not None) == fresh


@pytest.mark.parametrize(("copied", "number"), [(2, 2), (None, 2)])
def test_a_takeover_the_old_host_beat_goes_back_to_standby(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    copied: int | None,
    number: int,
) -> None:
    """BB-66: it stopped at "role change unresolved" and never served again."""
    conf, state = tmp_path / "conf", tmp_path / "state"
    conf.mkdir()
    state.mkdir()
    (conf / "node.yml").write_text(yaml.safe_dump(HOST))
    (conf / "deployment.yml").write_text(yaml.safe_dump(DEP))
    rp.write_epoch(3, state)
    marker = {"role": "authority", "epoch": 3, "installed_boot": "an older one"}
    (conf / "role.pending").write_text(json.dumps(marker))
    gate_file = tmp_path / "gate.json"
    monkeypatch.setattr(fo, "CONF", conf)
    monkeypatch.setattr(fo, "STATE", state)
    monkeypatch.setattr(fo, "GATE_STATE", gate_file)
    monkeypatch.setattr(fo, "FAILOVER_STATE", tmp_path / "failover.json")
    monkeypatch.setattr(fo, "step", partial(fo.step, state=state, gate_file=gate_file))
    monkeypatch.setattr(fo, "_load", lambda name: rp if name == "ftx_replica" else rd)
    monkeypatch.setattr(rp, "_boot_id", lambda: "now")
    monkeypatch.setattr(rp, "snapshot_epoch", lambda _replica: copied)
    monkeypatch.setattr(rp, "export", lambda **_kw: None)
    ran: list[list[str]] = []
    monkeypatch.setattr(rp, "_run", ran.append)
    # Nothing found at the gate: the role change stays open for a person.
    with pytest.raises(SystemExit, match="unresolved"):
        fo.main(["check"])
    gate_file.write_text(json.dumps({"action": "step_down", "epoch": None}))
    assert fo.main(["check"]) == 0
    node = yaml.safe_load((conf / "node.yml").read_text())
    assert (node["role"], node["index"]) == ("access", 2)
    assert rp.epoch(state) == number  # the old host's, so its heartbeats count
    pending = json.loads((conf / "role.pending").read_text())
    assert (pending["role"], pending["epoch"]) == ("access", number)
    assert ran[-1][-1] == "--configure"


class PowerCutError(BaseException):
    """The power fails here: nothing after this line runs."""


def _stopped_step_down(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple:
    """Set up a host told to step down, and return what a check needs and does."""
    conf, state = tmp_path / "conf", tmp_path / "state"
    conf.mkdir()
    state.mkdir()
    (conf / "node.yml").write_text(yaml.safe_dump(HOST))
    (conf / "deployment.yml").write_text(yaml.safe_dump(DEP))
    rp.write_epoch(3, state)
    gate_file = tmp_path / "gate.json"
    gate_file.write_text(json.dumps({"action": "step_down", "epoch": 4}))
    monkeypatch.setattr(fo, "CONF", conf)
    monkeypatch.setattr(fo, "STATE", state)
    monkeypatch.setattr(fo, "GATE_STATE", gate_file)
    monkeypatch.setattr(fo, "FAILOVER_STATE", tmp_path / "failover.json")
    monkeypatch.setattr(fo, "step", partial(fo.step, state=state, gate_file=gate_file))
    monkeypatch.setattr(fo, "_load", lambda name: rp if name == "ftx_replica" else rd)
    monkeypatch.setattr(fo, "keep_address", lambda *_args: None)
    monkeypatch.setattr(rp, "_boot_id", lambda: "first")
    monkeypatch.setattr(rp, "export", lambda **_kw: None)
    ran: list[list[str]] = []
    monkeypatch.setattr(rp, "_run", ran.append)
    return conf, state, gate_file, ran


@pytest.mark.parametrize("cut", ["export", "stage_role", "write_epoch", "_run"])
def test_a_step_down_that_lost_power_is_finished_at_the_next_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    """BB-70: every later check stopped at "role change unresolved"."""
    conf, state, gate_file, ran = _stopped_step_down(tmp_path, monkeypatch)
    real = getattr(rp, cut)

    def lost(*args: object, **_kwargs: object) -> None:
        if cut == "_run" and "--configure" not in args[0]:  # type: ignore[operator]
            return
        raise PowerCutError

    monkeypatch.setattr(rp, cut, lost)
    with pytest.raises(PowerCutError):
        fo.main(["check"])
    monkeypatch.setattr(rp, cut, ran.append if cut == "_run" else real)
    # In the same start another check leaves it alone.
    with pytest.raises(SystemExit, match="unresolved"):
        fo.main(["check"])
    gate_file.unlink()  # /run is empty after a restart
    ran.clear()
    monkeypatch.setattr(rp, "_boot_id", lambda: "second")
    # It takes no address meanwhile, whatever its number (run_gate is not asked).
    monkeypatch.setattr(fo, "run_gate", lambda *_a, **_kw: pytest.fail("asked"))
    assert fo.main(["gate"]) == 1
    assert fo.main(["check"]) == 0
    node = yaml.safe_load((conf / "node.yml").read_text())
    assert (node["role"], node["index"]) == ("access", 2)
    assert rp.epoch(state) == 4
    pending = json.loads((conf / "role.pending").read_text())
    assert (pending["role"], pending["epoch"]) == ("access", 4)
    assert ran[-1][-1] == "--configure"


@pytest.mark.parametrize("cut", ["write_epoch", "configure"])
def test_a_takeover_cut_after_its_restore_goes_back_to_standby(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    """The old host may serve again by now: this node must not come up over it."""
    conf, state, gate_file, ran = _stopped_step_down(tmp_path, monkeypatch)
    gate_file.unlink()
    own = {"role": "access", "index": 2, "address": "10.77.0.2", "name": "mule-2"}
    (conf / "node.yml").write_text(yaml.safe_dump(own))
    rp.write_epoch(4, state)
    replica = state / "replica"
    replica.mkdir(exist_ok=True)
    (replica / rp.MANIFEST).write_text(json.dumps({"epoch": 5, "created": 0}))

    def lost(*_args: object, **_kwargs: object) -> None:
        raise PowerCutError

    def take_over() -> None:
        rp.promote(
            replica,
            conf,
            state,
            configure=lost if cut == "configure" else lambda: None,
            restore_fn=lambda: {"epoch": 5},
        )

    with monkeypatch.context() as patched:
        if cut == "write_epoch":
            patched.setattr(rp, "write_epoch", lost)
        with pytest.raises(PowerCutError):
            take_over()
    assert yaml.safe_load((conf / "node.yml").read_text())["role"] == "authority"
    with pytest.raises(SystemExit, match=r"unresolved|not the configured standby"):
        fo.main(["check"])  # in the same start the installer may still be at work
    monkeypatch.setattr(rp, "_boot_id", lambda: "second")
    monkeypatch.setattr(fo, "run_gate", lambda *_a, **_kw: pytest.fail("asked"))
    assert fo.main(["gate"]) == 1
    ran.clear()
    assert fo.main(["check"]) == 0
    node = yaml.safe_load((conf / "node.yml").read_text())
    assert (node["role"], node["address"]) == ("access", "10.77.0.2")
    # The number from before, or the old host's heartbeats would count as too old.
    assert rp.epoch(state) == 5
    pending = json.loads((conf / "role.pending").read_text())
    assert (pending["role"], pending["epoch"]) == ("access", 5)
    assert ran[-1][-1] == "--configure"


def test_a_step_down_that_fails_again_is_tried_once_in_each_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It would have stopped the services and copied the data every 15 s."""
    conf, state, _gate_file, ran = _stopped_step_down(tmp_path, monkeypatch)
    hold = {"stepping_down": {"boot": "earlier", "epoch": 2}}
    (conf / "role.pending").write_text(json.dumps(hold))

    def full(**_kw: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(rp, "export", full)
    with pytest.raises(OSError, match="disk full"):
        fo.main(["check"])
    tried = len(ran)
    with pytest.raises(SystemExit, match="unresolved"):
        fo.main(["check"])
    assert len(ran) == tried
    monkeypatch.setattr(rp, "_boot_id", lambda: "second")
    monkeypatch.setattr(rp, "export", lambda **_kw: None)
    assert fo.main(["check"]) == 0
    assert rp.epoch(state) == 2


def test_a_finished_step_down_waits_for_its_own_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The installer has run: check-role closes this change, not a second run."""
    conf, _state, _gate_file, ran = _stopped_step_down(tmp_path, monkeypatch)
    marker = {"role": "access", "epoch": 3, "stepping_down": {"boot": "x", "epoch": 3}}
    (conf / "role.pending").write_text(json.dumps({**marker, "installed_boot": "x"}))
    with pytest.raises(SystemExit, match="unresolved"):
        fo.main(["check"])
    assert not ran


def test_every_mesh_radio_must_have_joined() -> None:
    node = {"mesh_links": [{"interface": "wmesh0"}, {"interface": "halow0"}]}
    assert fo.mesh_joined(node, lambda _name: True)
    assert not fo.mesh_joined(node, lambda name: name == "wmesh0")
    assert not fo.mesh_joined({}, lambda _name: True)  # nothing to tell by


HOST = {"role": "authority", "index": 1, "name": "mule-a"}


def _gate(tmp: Path, node: dict, answered: bool, comes_up: bool = True) -> tuple:
    clock, reloads, files = Clock(), [], tmp / "run"
    files.mkdir(exist_ok=True)
    got = fo.run_gate(
        node,
        DEP,
        0,
        2,
        answered=lambda _a: answered,
        has_address=lambda _a: comes_up and bool(reloads),
        link_up=lambda: True,
        reload=lambda: reloads.append(1),
        registry=files / "nodes.json",
        heartbeat_file=files / "hb.json",
        gate_file=files / "gate.json",
        dropin=files / "br0.network.d" / "50-ftx-host-address.conf",
        clock=clock,
        sleep=clock.sleep,
    )
    return got, reloads, files


def test_a_radio_counts_as_joined_only_once_it_is_in_the_mesh(tmp_path: Path) -> None:
    """Carrier comes first; ftx_mesh.py adds the radio to bat0 up to 10 s later.

    Until then no question reaches another host, so the short wait (BB-65) must
    not have begun: a host that is serving would go unheard.
    """
    radio = tmp_path / "wmesh0"
    radio.mkdir()
    for name in ("bat0", "br9"):
        (tmp_path / name).mkdir()
    assert not fo.in_mesh("wmesh0", tmp_path)
    (radio / "carrier").write_text("1\n")
    assert not fo.in_mesh("wmesh0", tmp_path)
    (radio / "master").symlink_to(tmp_path / "br9")
    assert not fo.in_mesh("wmesh0", tmp_path)
    (radio / "master").unlink()
    (radio / "master").symlink_to(tmp_path / "bat0")
    assert fo.in_mesh("wmesh0", tmp_path)
    (radio / "carrier").write_text("0\n")
    assert not fo.in_mesh("wmesh0", tmp_path)
    # What the gate asks by default is this, not carrier alone.
    assert fo.mesh_joined.__defaults__ == (fo.in_mesh,)


def test_the_host_takes_its_address_only_through_the_gate(tmp_path: Path) -> None:
    got, reloads, files = _gate(tmp_path, HOST, answered=False)
    assert got["action"] == "serve" and reloads == [1]
    text = (files / "br0.network.d" / "50-ftx-host-address.conf").read_text()
    assert "[Address]\nAddress=10.77.0.1/16\n" in text
    assert "\nDuplicateAddressDetection=ipv4\n" in text
    assert not (files / "gate.json").exists()


def test_a_host_another_answers_for_takes_no_address(tmp_path: Path) -> None:
    got, reloads, files = _gate(tmp_path, HOST, answered=True)
    assert got["action"] == "step_down" and not reloads
    assert not (files / "br0.network.d").exists()
    assert json.loads((files / "gate.json").read_text())["action"] == "step_down"


def test_an_address_that_does_not_come_up_fails_the_gate(tmp_path: Path) -> None:
    got, reloads, files = _gate(tmp_path, HOST, answered=False, comes_up=False)
    assert got["action"] == "failed"
    assert len(reloads) == fo.ADDRESS_TRIES  # networkd is given another go
    assert not (files / "br0.network.d" / "50-ftx-host-address.conf").exists()


def test_a_host_that_took_the_address_meanwhile_makes_this_one_step_down(
    tmp_path: Path,
) -> None:
    """The race left open on 2026-12-19: another host took it in those seconds."""
    clock, reloads, files = Clock(), [], tmp_path / "run"
    files.mkdir()
    asked: list[str] = []

    def answered(address: str) -> bool:
        asked.append(address)
        return len(asked) > 1  # silent at the gate's question, there after

    got = fo.run_gate(
        HOST,
        DEP,
        0,
        2,
        answered=answered,
        has_address=lambda _a: False,  # Duplicate Address Detection refused it
        link_up=lambda: True,
        reload=lambda: reloads.append(1),
        registry=files / "nodes.json",
        heartbeat_file=files / "hb.json",
        gate_file=files / "gate.json",
        dropin=files / "br0.network.d" / "50-ftx-host-address.conf",
        clock=clock,
        sleep=clock.sleep,
    )
    assert got["action"] == "step_down" and reloads == [1]
    assert json.loads((files / "gate.json").read_text())["action"] == "step_down"
    assert not (files / "br0.network.d" / "50-ftx-host-address.conf").exists()


def test_a_slow_networkd_gets_a_second_go(tmp_path: Path) -> None:
    clock, reloads, files = Clock(), [], tmp_path / "run"
    files.mkdir()
    got = fo.run_gate(
        HOST,
        DEP,
        0,
        2,
        answered=lambda _a: False,
        has_address=lambda _a: len(reloads) == 2,
        link_up=lambda: True,
        reload=lambda: reloads.append(1),
        registry=files / "nodes.json",
        heartbeat_file=files / "hb.json",
        gate_file=files / "gate.json",
        dropin=files / "br0.network.d" / "50-ftx-host-address.conf",
        clock=clock,
        sleep=clock.sleep,
    )
    assert got["action"] == "serve" and len(reloads) == 2


@pytest.mark.parametrize(
    ("has", "passed", "taken", "action", "silent"),
    [
        (True, True, None, None, False),  # back by itself: it speaks again
        (False, False, None, None, True),  # the start-up check failed: B-37
        (False, True, {"action": "serve"}, "serve", False),
        # The old silence stays until the address is back or the node restarts.
        (False, True, {"action": "step_down", "epoch": 9}, "step_down", True),
        # Something answers without a number: this host stays, and says nothing.
        (False, True, {"action": "step_down", "epoch": None}, "failed", True),
        (False, True, {"action": "failed"}, "failed", True),
        # networkd does not answer: the check must go on to step down or not.
        (False, True, subprocess.CalledProcessError(1, "networkctl"), "failed", True),
        (False, True, OSError("no such device"), "failed", True),
    ],
)
def test_a_running_host_takes_a_lost_address_back(
    tmp_path: Path,
    has: bool,
    passed: bool,
    taken: dict | Exception | None,
    action: str | None,
    silent: bool,
) -> None:
    """BB-104: the old host came back, and then neither had the address."""
    lost, gate_file = tmp_path / "lost", tmp_path / "gate.json"
    lost.write_text("")  # an earlier try failed

    def take() -> dict:
        assert taken is not None
        # One "up" during a try would start the standby's 3 minutes again.
        assert lost.exists()
        gate_file.write_text("{}")
        if isinstance(taken, Exception):
            raise taken
        return taken

    got = fo.keep_address(
        DEP["lan"]["authority_address"],
        take,
        has_address=lambda _a: has,
        passed=lambda: passed,
        lost_file=lost,
        gate_file=gate_file,
    )
    assert (got and got["action"]) == action
    assert lost.exists() == silent
    # What the next check steps down on (step): only for a known newer host.
    if taken == {"action": "step_down", "epoch": None}:
        assert not gate_file.exists()


def test_the_first_failed_try_silences_the_host(tmp_path: Path) -> None:
    fo.keep_address(
        DEP["lan"]["authority_address"],
        lambda: {"action": "failed"},
        has_address=lambda _a: False,
        passed=lambda: True,
        lost_file=tmp_path / "lost",
        gate_file=tmp_path / "gate.json",
    )
    assert (tmp_path / "lost").exists()


@pytest.mark.parametrize(
    ("role", "looked"),
    [("authority", True), ("access", False)],  # taking over; stepping down
)
def test_a_lost_address_is_seen_while_a_takeover_is_still_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str, looked: bool
) -> None:
    conf, state = tmp_path / "conf", tmp_path / "state"
    conf.mkdir()
    state.mkdir()
    (conf / "deployment.yml").write_text(yaml.safe_dump(DEP))
    (conf / "node.yml").write_text(yaml.safe_dump(HOST))
    marker = {"role": role, "epoch": 3, "installed_boot": "an older one"}
    (conf / "role.pending").write_text(json.dumps(marker))
    rp.write_epoch(3, state)
    monkeypatch.setattr(fo, "CONF", conf)
    monkeypatch.setattr(fo, "STATE", state)
    monkeypatch.setattr(fo, "GATE_STATE", tmp_path / "gate.json")
    monkeypatch.setattr(fo, "_load", lambda name: rp if name == "ftx_replica" else rd)
    monkeypatch.setattr(rp, "_boot_id", lambda: "now")
    asked: list[str] = []
    monkeypatch.setattr(fo, "keep_address", lambda a, _take: asked.append(a))
    with pytest.raises(SystemExit, match="unresolved"):
        fo.main(["check"])
    assert bool(asked) == looked


def test_the_check_looks_after_the_address_on_the_host_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf, state = tmp_path / "conf", tmp_path / "state"
    conf.mkdir()
    state.mkdir()
    (conf / "deployment.yml").write_text(yaml.safe_dump(DEP))
    rp.write_epoch(3, state)
    monkeypatch.setattr(fo, "CONF", conf)
    monkeypatch.setattr(fo, "STATE", state)
    monkeypatch.setattr(fo, "GATE_STATE", tmp_path / "gate.json")
    monkeypatch.setattr(fo, "_load", lambda name: rp if name == "ftx_replica" else rd)
    monkeypatch.setattr(fo, "step", lambda *_a, **_k: {"action": "serve"})
    monkeypatch.setattr(fo, "check_when_due", lambda run, *_a: run())
    monkeypatch.setattr(fo, "keep_asking", lambda run, *_a, **_k: run(0.0))
    asked: list[str] = []
    monkeypatch.setattr(fo, "keep_address", lambda a, _take: asked.append(a))
    for node in (STANDBY, HOST):
        (conf / "node.yml").write_text(yaml.safe_dump(node))
        assert fo.main(["check"]) == 0
    assert asked == [DEP["lan"]["authority_address"]]


def test_the_address_lost_file_is_the_one_the_gateway_reads() -> None:
    assert str(fo.ADDRESS_LOST) == rd.ADDRESS_LOST_FILE


def test_an_access_node_has_no_gate(tmp_path: Path) -> None:
    dropin = tmp_path / "run" / "br0.network.d" / "50-ftx-host-address.conf"
    dropin.parent.mkdir(parents=True)
    dropin.write_text("left from a role change")
    got, reloads, _files = _gate(tmp_path, {**STANDBY, "name": "x"}, answered=True)
    assert got["action"] == "none" and not reloads and not dropin.exists()


@pytest.mark.parametrize(("found", "number"), [(None, 4), (6, 6)])
def test_a_host_stopped_at_the_gate_steps_down(
    tmp_path: Path, found: int | None, number: int
) -> None:
    state = _standby_files(tmp_path, copy=False)
    rp.write_epoch(4, state)
    gate_file = tmp_path / "gate.json"
    gate_file.write_text(
        json.dumps({"action": "step_down", "why": "answered", "epoch": found})
    )
    stepped: list[dict] = []
    got = fo.step(
        NOW,
        HOST,
        DEP,
        probe=lambda _a: True,
        rp=rp,
        promote=lambda _number: 1 / 0,
        step_down=stepped.append,
        state=state,
        outage_file=state / fo.FAILOVER_STATE.name,
        heartbeat_file=tmp_path / "none.json",
        gate_file=gate_file,
    )
    assert got["action"] == "step_down"
    assert stepped == [{"epoch": number}]


MAC = bytes.fromhex("02aa00000101")
OTHER = bytes.fromhex("02aa00000201")
HOST_IP = bytes([10, 77, 0, 1])


def _arp(sender_mac: bytes, sender_ip: bytes, op: int = 2) -> bytes:
    import struct

    arp = struct.pack("!HHBBH", 1, 0x0800, 6, 4, op) + sender_mac + sender_ip
    return MAC + sender_mac + b"\x08\x06" + arp + MAC + bytes(4)


def test_the_probe_asks_without_claiming_the_address() -> None:
    frame = fo.arp_frame(MAC, HOST_IP)
    assert len(frame) == 60 and frame[:6] == b"\xff" * 6 and frame[12:14] == b"\x08\x06"
    assert frame[22:28] == MAC and frame[28:32] == bytes(4)  # sender IP all zeroes
    assert frame[38:42] == HOST_IP


def test_any_arp_from_another_host_holding_the_address_counts() -> None:
    assert fo.claims(_arp(OTHER, HOST_IP), MAC, HOST_IP)  # a reply
    assert fo.claims(_arp(OTHER, HOST_IP, op=1), MAC, HOST_IP)  # its own request
    assert not fo.claims(_arp(MAC, HOST_IP), MAC, HOST_IP)  # this node
    assert not fo.claims(_arp(OTHER, bytes(4), op=1), MAC, HOST_IP)  # a probe
    assert not fo.claims(_arp(OTHER, bytes([10, 77, 0, 2])), MAC, HOST_IP)


def test_the_gate_waits_for_carrier_on_the_bridge(tmp_path: Path) -> None:
    """The address comes up only once br0 has carrier: networkd waits for it."""
    (tmp_path / "br0").mkdir()
    assert not fo.has_carrier("br0", tmp_path)  # no carrier file: down
    (tmp_path / "br0" / "carrier").write_text("0\n")
    assert not fo.has_carrier("br0", tmp_path)
    (tmp_path / "br0" / "carrier").write_text("1\n")
    assert fo.has_carrier("br0", tmp_path)
    assert not fo.has_carrier("nothere", tmp_path)


# --- Hunt finding 3: the standby's own LoRa path ---------------------------------
# LoRa silence tells a dead host from a broken HaLow link only while this
# node's own gateway is listening. A standby whose radio was unplugged, or
# whose gateway hung or kept restarting, heard nothing because of itself: with
# HaLow down as well it took over, and there were two hosts.


def test_no_takeover_on_silence_this_node_could_not_have_heard() -> None:
    """The repro: last heartbeat 200 s ago, HaLow down 200 s, gateway just back."""
    silent = S + 20
    for listening in (None, NOW - 10, NOW - S + 1):
        action, why = fo.decide_standby(
            NOW, NOW - silent, hb(silent), True, 0, listening_since=listening
        )
        assert action == "wait", listening
        assert "LoRa gateway" in why


def test_takeover_once_this_node_has_listened_for_the_whole_silence() -> None:
    for listening in (NOW - S, NOW - 10 * S):
        got = fo.decide_standby(NOW, NOW - S, hb(S), True, 0, listening_since=listening)
        assert got[0] == "promote"


def test_a_handover_needs_no_proof_of_listening() -> None:
    """A handover heartbeat was heard, so the path worked."""
    beat = hb(5, state="handover")
    assert fo.decide_standby(NOW, None, beat, True, 0)[0] == "promote"


def test_a_future_listening_time_proves_nothing() -> None:
    got = fo.decide_standby(NOW, NOW - S, hb(S), True, 0, listening_since=NOW + 1)
    assert got[0] == "wait"


def _silent_standby(tmp_path: Path, listening: object) -> list[int]:
    state = _standby_files(tmp_path)
    beat = tmp_path / "hb.json"
    beat.write_text(json.dumps(hb(0)))
    promoted: list[int] = []
    for now in (NOW, NOW + S + 1):
        fo.step(
            now,
            STANDBY,
            DEP,
            probe=lambda _addr: False,
            rp=rp,
            promote=lambda n: promoted.append(n) or n + 1,
            step_down=lambda _hb: pytest.fail("step down"),
            state=state,
            outage_file=state / fo.FAILOVER_STATE.name,
            heartbeat_file=beat,
            listening=listening,
        )
    return promoted


def test_the_standby_check_asks_how_long_its_gateway_has_listened(
    tmp_path: Path,
) -> None:
    assert _silent_standby(tmp_path / "dead", lambda: None) == []
    assert _silent_standby(tmp_path / "back", lambda: NOW + S - 5) == []
    assert _silent_standby(tmp_path / "up", lambda: NOW - 1) == [0]


@pytest.mark.parametrize(
    ("shown", "want"),
    [
        ("ActiveState=active\nActiveEnterTimestampMonotonic=5000000\n", 5.0),
        ("ActiveEnterTimestampMonotonic=5000000\nActiveState=active\n", 5.0),
        ("ActiveState=activating\nActiveEnterTimestampMonotonic=5000000\n", None),
        ("ActiveState=failed\nActiveEnterTimestampMonotonic=5000000\n", None),
        ("ActiveState=active\nActiveEnterTimestampMonotonic=0\n", None),
        ("ActiveState=active\nActiveEnterTimestampMonotonic=\n", None),
        ("ActiveState=active\n", None),
        ("", None),
    ],
)
def test_the_gateways_listening_time_is_read_from_systemd(
    shown: str, want: float | None
) -> None:
    assert fo.parse_listening_since(shown) == want


def test_no_systemd_answer_means_not_listening() -> None:
    def fails(*_a: object, **_k: object) -> object:
        raise OSError("no systemctl")

    assert fo.gateway_listening_since(run=fails) is None


# --- BB-68: two hosts that start together compare takeover numbers ---------------


def _start(
    own: int,
    answered: object,
    peer: object,
    clock: Clock,
) -> dict:
    return fo.gate(True, answered, lambda: None, own, clock, clock.sleep, None, peer)


def test_the_older_host_steps_down_while_neither_has_an_address() -> None:
    """Both start together: nobody answers for the address, so only this tells."""
    clock = Clock()
    got = _start(3, lambda: False, lambda: 4, clock)
    assert (got["action"], got["epoch"]) == ("step_down", 4)
    assert not clock.slept


def test_the_newer_host_serves_when_the_older_one_is_starting_too() -> None:
    clock = Clock()
    got = _start(4, lambda: False, lambda: 3, clock)
    assert got["action"] == "serve" and clock.t - NOW == fo.GATE_WAIT_S


def test_the_newer_host_waits_for_an_older_one_that_serves_already() -> None:
    clock = Clock()
    gone = 150  # it checks 2 minutes after its start, then stops
    got = _start(
        4,
        lambda: clock.t - NOW < gone,
        lambda: 3 if clock.t - NOW < gone else None,
        clock,
    )
    assert got["action"] == "serve"
    assert gone <= clock.t - NOW <= gone + fo.GATE_EVERY_S


def test_the_newer_host_never_steps_down_for_an_older_one() -> None:
    clock = Clock()
    got = _start(4, lambda: True, lambda: 3, clock)
    assert got["action"] == "failed" and "3" in got["why"]
    assert clock.t - NOW == fo.YIELD_WAIT_S


def test_a_serving_host_gets_time_to_say_its_number() -> None:
    clock = Clock()
    got = _start(3, lambda: True, lambda: 4 if clock.t - NOW >= 6 else None, clock)
    assert (got["action"], got["epoch"]) == ("step_down", 4)


def test_an_unknown_number_is_treated_as_before_and_said() -> None:
    clock = Clock()
    got = _start(3, lambda: True, lambda: None, clock)
    assert (got["action"], got["epoch"]) == ("step_down", None)
    assert "not known" in got["why"]
    assert fo.PEER_WAIT_S <= clock.t - NOW < fo.PEER_WAIT_S + fo.GATE_EVERY_S


def test_equal_numbers_leave_it_to_who_has_the_address() -> None:
    clock = Clock()
    got = _start(3, lambda: True, lambda: 3, clock)
    assert (got["action"], got["epoch"]) == ("step_down", 3) and not clock.slept
    assert _start(3, lambda: False, lambda: 3, clock)["action"] == "serve"


@pytest.mark.parametrize(
    ("other", "action"), [(5, "step_down"), (4, "serve"), (3, "serve")]
)
def test_a_serving_host_makes_way_only_for_a_newer_one(
    tmp_path: Path, other: int, action: str
) -> None:
    state = _standby_files(tmp_path, copy=False)
    rp.write_epoch(4, state)
    stepped: list[dict] = []
    got = fo.step(
        NOW,
        HOST,
        DEP,
        probe=lambda _a: True,
        rp=rp,
        promote=lambda _number: 1 / 0,
        step_down=stepped.append,
        state=state,
        outage_file=state / fo.FAILOVER_STATE.name,
        heartbeat_file=tmp_path / "none.json",
        gate_file=tmp_path / "gate.json",
        peer=lambda: other,
    )
    assert got["action"] == action
    assert stepped == ([{"epoch": 5}] if action == "step_down" else [])


class Both:
    """Two nodes in threads that take turns on one clock."""

    def __init__(self, begins: dict[str, int]) -> None:
        """Each node starts at its own second."""
        self.t, self.begins = 0.0, begins
        self.wakes: dict[str, float] = {n: float(at) for n, at in begins.items()}
        self.go = {n: threading.Event() for n in begins}
        self.back = threading.Event()
        self.serves: set[str] = set()
        self.clashed = False

    def sleep(self, name: str, s: float) -> None:
        """Give the turn away for s seconds."""
        self.wakes[name] = self.t + s
        self.back.set()
        self.go[name].wait()
        self.go[name].clear()

    def run(self, lives: dict[str, Callable[[], None]], until: float) -> None:
        """Wake the nodes in order of time."""

        def live(name: str) -> None:
            self.go[name].wait()
            self.go[name].clear()
            lives[name]()
            self.wakes.pop(name)
            self.back.set()

        for name in lives:
            threading.Thread(target=live, args=(name,), daemon=True).start()
        while self.wakes:
            name = min(self.wakes, key=lambda n: self.wakes[n])
            if self.wakes[name] > until:
                return
            self.t = self.wakes[name]
            self.back.clear()
            self.go[name].set()
            assert self.back.wait(10)
            self.clashed |= len(self.serves) > 1


@pytest.mark.parametrize("late", [0, 60, -60, 200, -200])
def test_two_hosts_that_start_apart_end_with_the_newer_one(late: int) -> None:
    """Both real start-up checks on one clock: never two hosts, the newer one last."""
    epochs = {"old": 3, "new": 4}
    both = Both({"old": max(0, -late), "new": max(0, late)})
    ended: dict[str, str] = {}

    def life(name: str, other: str) -> None:
        def said() -> int | None:
            alive = both.t >= both.begins[other] and other not in ended
            return epochs[other] if alive else None

        got = fo.gate(
            True,
            lambda: other in both.serves,
            lambda: None,
            epochs[name],
            lambda: both.t,
            lambda s: both.sleep(name, s),
            None,
            said,
        )
        if got["action"] != "serve":
            ended[name] = got["action"]
            return
        both.serves.add(name)
        both.sleep(name, max(0.0, both.begins[name] + 120 - both.t))
        while True:  # the 15 s check (test_a_serving_host_makes_way_...)
            number = said()
            if number is not None and number > epochs[name]:
                both.serves.discard(name)
                ended[name] = "step_down"
                return
            both.sleep(name, 15)

    both.run(
        {"old": lambda: life("old", "new"), "new": lambda: life("new", "old")}, 700
    )
    assert not both.clashed
    assert both.serves == {"new"} and ended == {"old": "step_down"}
