"""Test the offline scenario's fail-closed isolation gate."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "offline_smoke", ROOT / "test" / "ftx-2027-iec" / "offline_smoke.py"
)
assert _spec is not None and _spec.loader is not None
offline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(offline)


def test_isolated_lab_accepts_only_loopback_and_local_bridge() -> None:
    offline.require_isolation(
        [{"ifname": "lo"}, {"ifname": "br0"}], [], {"lo", "br0"}
    )


@pytest.mark.parametrize(
    ("links", "routes"),
    [
        ([{"ifname": "lo"}, {"ifname": "br0"}, {"ifname": "eth0"}], []),
        ([{"ifname": "lo"}, {"ifname": "br0"}], [{"dst": "default"}]),
        ([{"ifname": "lo"}], []),
    ],
)
def test_isolation_rejects_unexpected_network(
    links: list[dict], routes: list[dict]
) -> None:
    with pytest.raises(RuntimeError):
        offline.require_isolation(links, routes, {"lo", "br0"})


def test_refuses_to_run_on_ordinary_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(offline.os, "getpid", lambda: 42)
    with pytest.raises(RuntimeError, match="dedicated PID"):
        offline.main(["--secrets", "unused", "--out", "unused"])
