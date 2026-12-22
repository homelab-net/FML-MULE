"""Tests for forgetting phones that left (os/ftx-2027-iec/ftx_ap_left.py, BB-74)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(ROOT))
import ftx_ap_left as left  # noqa: E402

A, B = "02:00:00:00:00:0a", "02:00:00:00:00:0b"


class Node:
    """A node whose list of phones, bridge and neighbours the test sets."""

    def __init__(self) -> None:
        """Two phones, both here and both silent."""
        self.rx = {A: 15, B: 40}
        self.age = {A: 119, B: 300}
        self.port = {A: "wlan0", B: "wlan0"}
        self.ip = {A: "10.77.1.20", B: "10.77.1.21"}
        self.answers: set[str] = set()
        self.pinged: list[str] = []
        self.chatty: set[str] = set()

    def run(self, cmd: list[str]) -> str:
        """Answer the commands the check runs."""
        if cmd[0] == "iw":
            # As pi-mule-1 showed it: the inactive time starts again by itself.
            return "".join(
                f"Station {m} (on wlan0)\n\tinactive time:\t0 ms\n"
                f"\trx packets:\t{n}\n\tconnected time:\t{self.age[m]} seconds\n"
                for m, n in self.rx.items()
            )
        if cmd[0] == "bridge":
            own = "02:00:00:00:00:01 dev bat0 master br0 permanent\n"
            return own + "".join(
                f"{m} dev {p} master br0 \n" for m, p in self.port.items()
            )
        if cmd[0] == "ip":
            return "".join(f"{i} lladdr {m} STALE\n" for m, i in self.ip.items())
        self.pinged.append(cmd[-1])
        for m, i in self.ip.items():
            if i == cmd[-1] and m in self.answers:
                self.rx[m] += 1
        return ""

    def wait(self, _s: float) -> None:
        """Let the phones that are here say something."""
        for m in self.chatty:
            self.rx[m] += 1


def test_a_phone_that_went_to_another_node_is_forgotten_at_once() -> None:
    n = Node()
    n.port[A] = "bat0"
    gone, seen = left.gone("wlan0", {}, 1000.0, n.run, n.wait)
    assert gone == {A: "it is on another node"} and set(seen) == {B}


def test_a_phone_that_is_still_sending_here_is_kept() -> None:
    n = Node()
    n.port[A] = "bat0"
    n.chatty = {A}
    assert left.gone("wlan0", {}, 1000.0, n.run, n.wait)[0] == {}


def test_a_phone_that_has_just_come_back_is_kept() -> None:
    n = Node()
    n.port[A], n.age[A] = "bat0", 2
    assert left.gone("wlan0", {}, 1000.0, n.run, n.wait)[0] == {}


def test_a_silent_phone_is_called_before_it_is_forgotten() -> None:
    n = Node()
    n.answers = {B}
    _, seen = left.gone("wlan0", {}, 1000.0, n.run, n.wait)
    assert left.gone("wlan0", seen, 1030.0, n.run, n.wait)[0] == {}
    assert n.pinged == []  # too soon to bother anyone
    gone, seen = left.gone("wlan0", seen, 1065.0, n.run, n.wait)
    assert gone == {A: "it does not answer"} and set(seen) == {B}


def test_a_silent_phone_nobody_can_call_gets_longer() -> None:
    n = Node()
    n.ip = {}
    before = {A: [15.0, 1000.0], B: [39.0, 1000.0]}
    assert left.gone("wlan0", before, 1200.0, n.run, n.wait)[0] == {}
    got = left.gone("wlan0", before, 1301.0, n.run, n.wait)[0]
    assert got == {A: "it has gone quiet"}


def test_a_phone_the_driver_does_not_count_is_kept() -> None:
    n = Node()
    n.ip = {}

    def run(cmd: list[str]) -> str:
        return n.run(cmd).replace("rx packets", "something else")

    before = {A: [0.0, 0.0], B: [0.0, 0.0]}
    assert left.gone("wlan0", before, 9000.0, run, n.wait) == ({}, {})


def test_only_that_phone_is_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    node = tmp_path / "node.json"
    node.write_text('{"ap_interface": "wlan0"}')
    seen = tmp_path / "seen.json"
    seen.write_text("damaged")
    asked: list[tuple[str, str]] = []
    monkeypatch.setattr(left, "SEEN", seen)
    monkeypatch.setattr(left, "gone", lambda *_a: ({A: "why"}, {B: [40, 1.0]}))
    monkeypatch.setattr(
        left.ftx_ap_health, "ask", lambda i, c: asked.append((i, c)) or "OK"
    )
    assert left.main(["--node", str(node)]) == 0
    assert asked == [("wlan0", f"DEAUTHENTICATE {A}")]
    assert json.loads(seen.read_text()) == {B: [40, 1.0]}
    assert A not in capsys.readouterr().out
    assert left.read_seen(seen) == {B: [40.0, 1.0]}


def test_the_access_point_check_runs_it() -> None:
    unit = (ROOT / "templates/units/ftx-ap-health.service").read_text()
    assert "ExecStart=-/usr/bin/python3" in unit and "ftx_ap_left.py --node" in unit
