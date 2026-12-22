"""Tests for os/ftx-2027-iec/ftx_leases.py: one address for each phone (BB-83)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ftx_leases", ROOT / "os" / "ftx-2027-iec" / "ftx_leases.py"
)
assert _spec and _spec.loader
m = importlib.util.module_from_spec(_spec)
sys.modules["ftx_leases"] = m
_spec.loader.exec_module(m)

PHONE = "02:00:00:00:01:01"
OTHER = "02:00:00:00:01:02"
A, B = "10.77.0.1", "10.77.0.2"
DAY = 86400


def line(expires: int, mac: str, address: str) -> str:
    return f"{expires} {mac} {address} a-name 01:{mac}\n"


class Net:
    """Two nodes, and dnsmasq as far as it matters: it takes a release."""

    def __init__(self) -> None:
        """Start with no phones."""
        self.files: dict[str, dict[str, tuple[int, str]]] = {A: {}, B: {}}
        self.released: list[tuple[str, bytes]] = []
        self.sent = 0
        self.nodes = {
            a: m.Leases(a, "10.77.255.255", lambda d, to, a=a: self.send(a, d, to))
            for a in (A, B)
        }

    def send(self, sender: str, data: bytes, to: tuple[str, int]) -> None:
        """Carry a message to the node or nodes it is for."""
        self.sent += 1
        if to[1] == m.DHCP_PORT:
            assert to[0] == sender  # never across the mesh
            self.released.append((sender, data))
            mac = ":".join(f"{b:02x}" for b in data[28:34])
            del self.files[sender][mac]
            return
        for address, node in self.nodes.items():
            if to[0] in (address, "10.77.255.255"):
                node.heard(data, sender)

    def tick(self, clock: float, skew: int = 0) -> None:
        """Let both nodes read their lease files."""
        for address, ahead in ((A, 0), (B, skew)):
            text = "".join(
                line(e + ahead, mac, a) for mac, (e, a) in self.files[address].items()
            )
            self.nodes[address].update(text, clock + ahead, clock)


@pytest.mark.parametrize("skew", [0, 40 * DAY, -40 * DAY])
def test_the_older_record_goes_whatever_the_clocks_say(skew: int) -> None:
    net = Net()
    net.files[A][PHONE] = (1000 + 45 * DAY, "10.77.1.43")
    net.files[A][OTHER] = (1000 + 45 * DAY, "10.77.1.44")
    net.tick(1000)
    net.files[B][PHONE] = (1600 + 45 * DAY, "10.77.2.43")
    for t in range(1600, 1604):
        net.tick(t, skew)
    assert PHONE not in net.files[A] and PHONE in net.files[B]
    assert OTHER in net.files[A]
    assert len(net.released) == 1


def test_a_lost_message_is_repeated_and_a_quiet_node_stays_quiet() -> None:
    net = Net()
    net.files[A][PHONE] = (45 * DAY, "10.77.1.43")
    net.tick(0)
    assert net.sent == 1
    for t in range(1, 30):
        net.tick(t)
    assert net.sent == 1
    net.tick(30)
    assert net.sent == 2


def test_the_same_address_on_both_nodes_is_kept() -> None:
    net = Net()
    net.files[A][PHONE] = (45 * DAY, "10.77.1.43")
    net.files[B][PHONE] = (50 * DAY, "10.77.1.43")
    net.tick(0)
    assert not net.released


def test_records_of_the_same_age_are_both_kept() -> None:
    """Rounding must not let each node think the other is newer."""
    mine = {PHONE: m.Lease("10.77.1.43", 1000)}
    for left in (998, 1000, 1002):
        assert m.compare(mine, {PHONE: m.Lease("10.77.2.43", left)}) == ({}, {})


def test_the_release_is_what_a_phone_sends() -> None:
    """RFC 2131: BOOTREQUEST, ciaddr, chaddr; options 53 (7, release) and 54."""
    data = m.release(PHONE, "10.77.1.43", A)
    assert data[:4] == bytes([1, 1, 6, 0]) and data[12:16] == bytes([10, 77, 1, 43])
    assert data[28:34] == bytes.fromhex("020000000101")
    assert data[236:240] == bytes([99, 130, 83, 99])
    assert data[240:] == bytes([53, 1, 7, 54, 4, 10, 77, 0, 1, 255])


def test_many_phones_fit_in_messages_of_one_frame() -> None:
    leases = {
        f"02:00:00:00:00:{i:02x}": m.Lease(f"10.77.1.{i}", 45 * DAY)
        for i in range(10, 251)
    }
    sent = m.messages(leases)
    assert max(len(d) for d in sent) <= 1472
    back = {k: v for d in sent for k, v in m.read_message(d).items()}
    assert back == leases


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\xff\xfe",
        b"{}",
        b"[1]",
        b'[["x","10.77.1.1",5]]',
        b'[["02:00:00:00:01:01","10.77.1.999",5]]',
        b'[["02:00:00:00:01:01","10.77.1.9","soon"]]',
        b'[["02:00:00:00:01:01","10.77.1.9"]]',
    ],
)
def test_anything_else_is_refused(data: bytes) -> None:
    with pytest.raises(ValueError):
        m.read_message(data)


def test_the_lease_file_s_other_lines_are_passed_over() -> None:
    text = "duid 00:01:00\n\nbroken\n" + line(100, PHONE, "10.77.1.43")
    assert m.read_leases(text, 40) == {PHONE: m.Lease("10.77.1.43", 60)}


def test_no_names_are_sent() -> None:
    sent = m.messages(m.read_leases(line(100, PHONE, "10.77.1.43"), 40))
    assert json.loads(sent[0]) == [[PHONE, "10.77.1.43", 60]]
