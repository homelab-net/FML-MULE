"""Tests for the TAK host takeover and step-down (os/ftx-2027-iec/ftx_failover.py)."""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "ftx_failover", ROOT / "os" / "ftx-2027-iec" / "ftx_failover.py"
)
assert spec is not None and spec.loader is not None
fo = importlib.util.module_from_spec(spec)
sys.modules["ftx_failover"] = fo
spec.loader.exec_module(fo)
rp = fo._load("ftx_replica")

S = fo.SILENCE_S
NOW = 10_000.0


def hb(ago: float, epoch: int = 0, state: str = "up") -> dict:
    return {
        "from": "!host",
        "epoch": epoch,
        "state": state,
        "heard_monotonic": NOW - ago,
    }


def test_the_default_is_the_program_owners_three_minutes() -> None:
    assert S == 180.0


def test_no_takeover_while_the_host_answers_over_halow() -> None:
    assert fo.decide_standby(NOW, None, hb(9999), True, 0)[0] == "wait"


def test_no_takeover_while_the_host_is_heard_on_lora() -> None:
    """HaLow down, host alive on LoRa: a broken link, not a dead host."""
    action, why = fo.decide_standby(NOW, NOW - 10 * S, hb(30), True, 0)
    assert action == "wait"
    assert "alive on LoRa" in why


def test_takeover_after_silence_on_both_for_the_set_time() -> None:
    assert fo.decide_standby(NOW, NOW - S, hb(S), True, 0)[0] == "promote"
    # One second short on either path is not enough.
    assert fo.decide_standby(NOW, NOW - S + 1, hb(S), True, 0)[0] == "wait"
    assert fo.decide_standby(NOW, NOW - S, hb(S - 1), True, 0)[0] == "wait"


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
        )

    assert run(NOW)["action"] == "wait"  # HaLow just went down, host heard on LoRa
    assert run(NOW + S - 15)["action"] == "wait"
    got = run(NOW + S + 1)
    assert got["action"] == "promote"
    assert promoted == [1]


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

    def check(now: float, *args: object, outage_file: Path) -> dict:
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
    monkeypatch.setattr(
        fo, "_load", lambda name: rp if name == "ftx_replica" else load(name)
    )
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
