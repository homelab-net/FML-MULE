"""Exercise the lab convergence deadline without touching network state."""

import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ftx-2027-iec"))
import wan_data_flow as lab


def test_early_unreachable_does_not_shorten_deadline() -> None:
    attempts = iter([False, True])
    clock = iter([0.0, 0.0, 2.0, 2.0, 3.0, 3.0])
    lab.wait_for_mesh(lambda: next(attempts), lambda: next(clock), lambda _: None)
    assert list(attempts) == []


def test_continuous_loss_still_fails() -> None:
    clock = iter([0.0, 0.0, lab.MESH_WINDOW_S, lab.MESH_WINDOW_S])
    with pytest.raises(subprocess.CalledProcessError):
        lab.wait_for_mesh(lambda: False, lambda: next(clock), lambda _: None)


def test_mesh_probe_records_actual_wait(capsys: pytest.CaptureFixture[str]) -> None:
    clock = iter([2.0, 2.0, 3.0, 3.0, 4.0])
    attempts = iter([False, True])
    elapsed = lab.wait_for_mesh(
        lambda: next(attempts), lambda: next(clock), lambda _: None
    )
    assert elapsed == 4.0 - 2.0
    assert "attempts=2" in capsys.readouterr().out


def test_response_after_deadline_is_not_recovery(
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock = iter([0.0, 0.0, lab.MESH_WINDOW_S + 1.0, lab.MESH_WINDOW_S + 1.0])
    with pytest.raises(subprocess.CalledProcessError):
        lab.wait_for_mesh(lambda: True, lambda: next(clock), lambda _: None)
    assert "timeout" in capsys.readouterr().out


@pytest.mark.parametrize("candidate", [False, True])
def test_primary_comparison_keeps_both_radio_members(
    monkeypatch: pytest.MonkeyPatch, candidate: bool
) -> None:
    commands = []
    monkeypatch.setattr(lab, "ip", lambda *args: commands.append(args))
    monkeypatch.setattr(lab, "batctl", lambda *args: commands.append(args))
    links = ("first", "second")
    lab.attach_mesh(links, "02:77:00:00:01:02", stable_primary=candidate)
    members = [cmd[-1] for cmd in commands if cmd[2:4] == ("interface", "add")]
    assert members == ([lab.ANCHOR] if candidate else []) + list(links)
    assert [cmd for cmd in commands if "master" in cmd] == [
        ("link", "set", "bat0", "master", "br0")
    ]
    assert ("meshif", "bat0", "bridge_loop_avoidance", "0") in commands
    assert any("dummy" in cmd for cmd in commands) == candidate


def test_the_lab_anchor_is_the_installed_one() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "os/ftx-2027-iec"))
    import ftx_mesh

    assert lab.ANCHOR == ftx_mesh.ANCHOR


def test_the_lab_builds_the_installed_anchor_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands = []
    monkeypatch.setattr(lab, "ip", lambda *args: commands.append(args))
    monkeypatch.setattr(lab, "batctl", lambda *args: commands.append(args))
    lab.attach_mesh(("first", "second"), "02:77:00:00:01:02")
    members = [cmd[-1] for cmd in commands if cmd[2:4] == ("interface", "add")]
    assert members == [lab.ANCHOR, "first", "second"]


def test_wrong_or_missing_primary_is_not_a_valid_comparison() -> None:
    for header in ("", "MainIF/MAC: halow-a/test", "MainIF/MAC: anchor01/test"):
        with pytest.raises(RuntimeError):
            lab.require_anchor(header)
    lab.require_anchor(f"[B.A.T.M.A.N., MainIF/MAC: {lab.ANCHOR}/test]")


@pytest.mark.parametrize("candidate", [False, True])
def test_primary_is_only_allowed_on_comparison_nodes(
    monkeypatch: pytest.MonkeyPatch, candidate: bool
) -> None:
    seen = []
    readings = iter([f"MainIF/MAC: {lab.ANCHOR}/test", "MainIF/MAC: wifi-b/test"])
    monkeypatch.setattr(lab, "netns", lambda _: nullcontext())
    monkeypatch.setattr(lab, "check_isolation", seen.append)
    monkeypatch.setattr(
        subprocess,
        "check_output",
        lambda *args, **kwargs: f"MainIF/MAC: {lab.ANCHOR}/test",
    )
    lab.isolation(stable_primary=candidate)
    assert [lab.ANCHOR in links for links in seen] == [
        candidate,
        candidate,
        False,
        False,
    ]
    monkeypatch.setattr(
        subprocess, "check_output", lambda *args, **kwargs: next(readings)
    )
    with pytest.raises(RuntimeError, match="primary"):
        lab.isolation(stable_primary=True)
