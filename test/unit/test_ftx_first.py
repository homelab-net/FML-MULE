"""Tests for os/ftx-2027-iec/ftx_first.py: chat goes ahead of downloads."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

TRACK = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(TRACK))
import ftx_first as first  # noqa: E402
import ftx_mesh as mesh  # noqa: E402

LINKS = [
    {"ifname": "br0"},
    {"ifname": "wlan0", "master": "br0"},
    {"ifname": "bat0", "master": "br0"},
    {"ifname": "halow0", "master": "bat0"},
]


class Tc:
    """Remembers filters as tc does; refuses what it is told to."""

    def __init__(self, refuse: str = "") -> None:
        """Start with no filters."""
        self.have: dict[str, list[str]] = {}
        self.calls: list[list[str]] = []
        self.refuse = refuse

    def __call__(self, args: list[str]) -> str | None:
        """Answer as tc() does."""
        self.calls.append(args)
        what, do, _dev, name = args[:4]
        if do == "show":
            return "".join(
                f"filter protocol ip pref {n} u32 chain 0\n"
                for n in self.have.get(name, [])
            )
        if name == self.refuse:
            return None
        if (what, do) == ("qdisc", "del"):
            return "" if self.have.pop(name, None) is not None else None
        if (what, do) == ("qdisc", "add"):
            self.have[name] = []
        else:
            self.have[name].append(args[args.index("pref") + 1])
        return ""


def test_tak_is_urgent_and_files_are_background_both_ways() -> None:
    said = [" ".join(r) for r in first.rules().values()]
    for side in ("sport", "dport"):
        assert any(f"{side} 8089 " in s and s.endswith("priority 0:105") for s in said)
        assert any(f"{side} 8443 " in s and s.endswith("priority 0:101") for s in said)
    assert not any(" 443 " in s for s in said)  # the administrator's page


def test_marks_go_on_the_bridge_and_its_own_ports_only() -> None:
    assert first.places(LINKS) == [
        ("br0", "egress"),
        ("bat0", "ingress"),
        ("wlan0", "ingress"),
    ]
    assert first.places([]) == []


def test_marks_are_put_on_once_and_put_back_when_a_link_is_new() -> None:
    tc = Tc()
    assert first.mark(LINKS, tc) == []
    before = len(tc.calls)
    first.mark(LINKS, tc)
    assert [c[1] for c in tc.calls[before:]] == ["show"] * 3
    tc.have["bat0"] = tc.have["bat0"][:2]  # half done, as after a crash
    first.mark(LINKS, tc)
    assert tc.have["bat0"] == [str(n) for n in first.rules()]


def test_one_link_that_refuses_does_not_stop_the_others() -> None:
    tc = Tc(refuse="bat0")
    assert first.mark(LINKS, tc) == ["bat0"]
    assert len(tc.have["wlan0"]) == len(first.rules())


def test_a_tc_that_hangs_or_is_missing_is_a_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def hang(*_a: object, **k: object) -> None:
        raise subprocess.TimeoutExpired("tc", float(str(k["timeout"])))

    monkeypatch.setattr(subprocess, "run", hang)
    assert first.mark(LINKS) == ["br0", "bat0", "wlan0"]


def test_the_mesh_timer_runs_it() -> None:
    main = (TRACK / "ftx_mesh.py").read_text().split('if __name__ == "__main__":')[1]
    assert "ftx_first.mark(inventory(), nodes=NODES)" in main


def test_live_video_and_map_copies_give_way() -> None:
    said = [" ".join(r) for r in first.rules("10.77.0.0/24").values()]
    for side in ("sport", "dport"):
        video = [s for s in said if f"protocol 17 0xff match ip {side} 8189 " in s]
        copies = [s for s in said if f"{side} 80 " in s]
        assert len(video) == len(copies) == 1
        assert all(s.endswith("priority 0:101") for s in video + copies)
        # A phone also asks a node on port 80: only node to node gives way.
        assert "ip src 10.77.0.0/24 match ip dst 10.77.0.0/24" in copies[0]


def test_an_unknown_network_leaves_port_80_ordinary() -> None:
    assert not any(" 80 " in " ".join(r) for r in first.rules().values())


def test_the_video_port_is_the_one_ftx_video_uses() -> None:
    text = (TRACK / "ftx_video.py").read_text()
    port = next(p for (proto, p) in first.PORTS if proto == first.UDP)
    assert f"\nMEDIA_UDP = {port}\n" in text


def test_the_nodes_own_addresses() -> None:
    assert mesh.node_network({"network": "10.77.0.0/16"}) == "10.77.0.0/24"
    assert mesh.node_network({}) == mesh.node_network({"network": "no"}) == ""


def test_only_zoom_17_and_closer_takes_turns() -> None:
    portal = (TRACK / "templates" / "nginx-portal.conf").read_text()
    found = re.search(r'"~(\^/tiles/[^"]+)" closer;', portal)
    assert found
    waits = [
        z for z in range(23) if re.search(found[1], f"/tiles/ftx-imagery/{z}/17/19")
    ]
    assert waits == list(range(17, 23))
    assert "limit_req_zone $$ftx_closer zone=ftx_closer:" in portal
    tiles = (TRACK / "templates" / "nginx-map-service.conf").read_text()
    # Without "nodelay" and with a long queue, a tile is late, not refused.
    assert re.search(r"limit_req zone=ftx_closer burst=\d{4};", tiles)
