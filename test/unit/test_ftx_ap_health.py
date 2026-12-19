"""Tests for os/ftx-2027-iec/ftx_ap_health.py, the access point check.

Bench, 2026-12-19: pi-mule-2's access point stopped taking phones while
hostapd's unit stayed active, and nothing noticed.
"""

from __future__ import annotations

import importlib.util
import socket
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ftx_ap_health", ROOT / "os" / "ftx-2027-iec" / "ftx_ap_health.py"
)
assert _spec is not None and _spec.loader is not None
h = importlib.util.module_from_spec(_spec)
sys.modules["ftx_ap_health"] = h
_spec.loader.exec_module(h)

ENABLED = "state=ENABLED\nphy=phy0\nfreq=2437\nnum_sta[0]=0\n"


def test_a_running_access_point_takes_phones() -> None:
    assert h.judge("up", "PONG", ENABLED) == (True, "taking phones")


@pytest.mark.parametrize(
    ("state", "pong", "status", "why"),
    [
        (None, None, None, "gone"),
        ("down", "PONG", ENABLED, "down"),
        ("dormant", "PONG", ENABLED, "dormant"),
        ("up", None, None, "does not answer"),  # hostapd hung
        ("up", "PONG", "state=DISABLED\n", "DISABLED"),
        ("up", "PONG", "state=COUNTRY_UPDATE\n", "COUNTRY_UPDATE"),
        ("up", "PONG", "", "not reporting"),
    ],
)
def test_each_way_an_access_point_stops_taking_phones_is_red(
    state: str | None, pong: str | None, status: str | None, why: str
) -> None:
    ok, said = h.judge(state, pong, status)
    assert not ok and why in said


def _hostapd(folder: Path, interface: str, answers: dict[str, str]) -> threading.Thread:
    """Stand in for hostapd's control socket: a UNIX datagram server."""
    folder.mkdir(parents=True, exist_ok=True)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    srv.bind(str(folder / interface))

    def serve() -> None:
        with srv:
            for _ in range(len(answers)):
                data, peer = srv.recvfrom(4096)
                srv.sendto(answers[data.decode()].encode(), peer)

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    return t


def test_the_check_asks_hostapd_on_its_control_socket(tmp_path: Path) -> None:
    ctrl, sysfs = tmp_path / "ctrl", tmp_path / "sys"
    (sysfs / "wlan0").mkdir(parents=True)
    (sysfs / "wlan0" / "operstate").write_text("up\n")
    t = _hostapd(ctrl, "wlan0", {"PING": "PONG\n", "STATUS": ENABLED})
    assert h.check("wlan0", ctrl, sysfs) == (True, "taking phones")
    t.join(5)


def test_no_control_socket_reads_as_not_answering(tmp_path: Path) -> None:
    (tmp_path / "wlan0").mkdir()
    (tmp_path / "wlan0" / "operstate").write_text("up\n")
    ok, why = h.check("wlan0", tmp_path / "ctrl", tmp_path)
    assert not ok and "does not answer" in why


def test_the_rendered_access_point_opens_the_control_socket(tmp_path: Path) -> None:
    text = (ROOT / "os/ftx-2027-iec/templates/hostapd.conf").read_text()
    lines = [x for x in text.splitlines() if not x.startswith("#")]
    assert f"ctrl_interface={h.CTRL_DIR}" in lines


def _run(state: dict, ok: bool, now: float, up: float | None = 600.0) -> tuple:
    restarts: list[float] = []
    done = h.step(state, ok, "why", up, lambda: restarts.append(now), now)
    return done, restarts


def test_a_minute_bad_restarts_it_once() -> None:
    state: dict = {}
    assert _run(state, False, 0)[0] == "watching"
    done, restarts = _run(state, False, 30)
    assert done == "restarted" and restarts == [30]
    assert state["restarts"] == [30] and state["fails"] == 0


def test_one_bad_check_between_good_ones_restarts_nothing() -> None:
    state: dict = {}
    for t, ok in ((0, False), (30, True), (60, False), (90, True)):
        done, restarts = _run(state, ok, t)
        assert done != "restarted" and not restarts


def test_a_starting_access_point_is_not_held_against_it() -> None:
    state: dict = {}
    for t in (0, 30, 60):
        assert _run(state, False, t, up=10.0)[0] == "starting"
    assert state["ok"] is False  # still red on the status page


def test_it_gives_up_after_three_restarts_and_stays_red() -> None:
    state: dict = {}
    restarted = 0
    for i in range(20):
        done, _ = _run(state, False, i * 30)
        restarted += done == "restarted"
    assert restarted == h.MAX_RESTARTS
    assert state["gave_up"] and state["ok"] is False
    # After the window passes it may try again.
    assert _run(state, False, 20 * 30 + h.RESTART_WINDOW_S)[0] in (
        "watching",
        "restarted",
    )


def test_a_good_check_clears_the_count_and_the_give_up() -> None:
    state: dict = {"fails": 1, "gave_up": True, "restarts": [0.0]}
    assert _run(state, True, 60)[0] == "ok"
    assert state["fails"] == 0 and not state["gave_up"] and state["ok"]
