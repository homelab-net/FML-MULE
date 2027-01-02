"""Tests for os/ftx-2027-iec/ftx_web_name.py: mule.local with the host away (B-115)."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "os" / "ftx-2027-iec"
sys.path.insert(0, str(HERE))
_spec = importlib.util.spec_from_file_location("ftx_web_name", HERE / "ftx_web_name.py")
assert _spec and _spec.loader
m = importlib.util.module_from_spec(_spec)
sys.modules["ftx_web_name"] = m
_spec.loader.exec_module(m)

HOST, OWN = "10.77.0.1", "10.77.0.2"


class Bench:
    """One node, with a host that answers or not."""

    def __init__(self, tmp: Path, role: str = "access", own: str = OWN) -> None:
        """Start on the standby, with the host answering."""
        self.node, self.hosts = tmp / "node.json", tmp / "avahi-hosts"
        self.here = tmp / "run" / "web-here"
        self.be(role, own)
        self.hosts.write_text(f"# why\n{HOST} mule.local\n")
        self.up, self.told, self.asked = True, 0, 0
        self.name = self.start()

    def be(self, role: str, own: str) -> None:
        """Give the node this role and address."""
        self.node.write_text(
            json.dumps({"role": role, "address": own, "authority": HOST})
        )

    def start(self) -> m.Name:
        """Start the program, as systemd does."""
        return m.Name(self.node, self.hosts, self.here, self.ask, self.tell)

    def ask(self, address: str) -> bool:
        """Answer as the host would."""
        assert address == HOST
        self.asked += 1
        return self.up

    def tell(self) -> None:
        """Count what the name services were told."""
        self.told += 1

    def check(self, times: int = 1) -> str:
        """Check this often; return the last address."""
        return [self.name.check() for _ in range(times)][-1]


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


def test_nothing_is_touched_while_the_host_answers(bench: Bench) -> None:
    before = bench.hosts.stat().st_mtime_ns
    assert bench.check(5) == HOST
    assert bench.hosts.stat().st_mtime_ns == before
    assert bench.told == 0 and not bench.here.exists()


def test_the_name_moves_here_when_the_host_is_away_and_back(bench: Bench) -> None:
    bench.up = False
    assert bench.check(m.MISSES - 1) == HOST and bench.told == 0
    assert bench.check() == OWN
    assert bench.hosts.read_text() == f"# why\n{OWN} mule.local\n"
    assert bench.here.exists() and bench.told == 1
    assert bench.check(10) == OWN and bench.told == 1
    bench.up = True
    assert bench.check() == HOST
    assert bench.hosts.read_text() == f"# why\n{HOST} mule.local\n"
    assert not bench.here.exists() and bench.told == 2


def test_one_lost_answer_moves_nothing(bench: Bench) -> None:
    for up in (False, False, True, False, False, True):
        bench.up = up
        assert bench.check() == HOST
    assert bench.told == 0


def test_the_file_is_written_in_place(bench: Bench) -> None:
    """avahi-daemon has this very file mounted: a new one it would never see."""
    inode = os.stat(bench.hosts).st_ino
    bench.up = False
    bench.check(m.MISSES)
    assert os.stat(bench.hosts).st_ino == inode


def test_after_a_takeover_the_name_is_the_hosts_again(bench: Bench) -> None:
    bench.up = False
    bench.check(m.MISSES)
    bench.be("authority", HOST)
    asked = bench.asked
    assert bench.check() == HOST
    assert bench.asked == asked, "the host asks nobody"
    assert not bench.here.exists()


def test_a_restart_during_an_outage_does_not_send_phones_to_nothing(
    bench: Bench,
) -> None:
    bench.up = False
    bench.check(m.MISSES)
    bench.name = bench.start()
    assert bench.check() == OWN


@pytest.mark.parametrize("damage", [b"", b"\xff\xfe\x00"])
def test_a_damaged_file_is_written_again(bench: Bench, damage: bytes) -> None:
    """A power cut can leave it empty."""
    bench.hosts.write_bytes(damage)
    assert bench.check() == HOST
    assert bench.hosts.read_text() == f"{HOST} mule.local\n" and bench.told == 1
