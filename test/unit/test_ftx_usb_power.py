"""Tests for os/ftx-2027-iec/ftx_usb_power.py: a USB power cut for a hung radio.

SIMULATED: a fake /sys tree. They say nothing about a real hub or radio.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
_spec = importlib.util.spec_from_file_location(
    "ftx_usb_power", HERE / "ftx_usb_power.py"
)
assert _spec and _spec.loader
up = importlib.util.module_from_spec(_spec)
sys.modules["ftx_usb_power"] = up
_spec.loader.exec_module(up)

PI4 = "Raspberry Pi 4 Model B Rev 1.4\0"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """Return a Pi 4's USB ports and model under a scratch root."""
    for hub, name in (("1-1:1.0", "1-1"), ("2-0:1.0", "usb2")):
        for n in range(1, 5):
            p = tmp_path / f"sys/bus/usb/devices/{hub}/{name}-port{n}"
            p.mkdir(parents=True)
            (p / "disable").write_text("0\n")
    (tmp_path / "sys/block/mmcblk0").mkdir(parents=True)
    model = tmp_path / "proc/device-tree/model"
    model.parent.mkdir(parents=True)
    model.write_text(PI4)
    return tmp_path


def values(root: Path) -> list[str]:
    """Return what every port's switch holds."""
    return [p.read_text().strip() for p in up.ports(root)]


def test_every_port_goes_off_then_on(root: Path) -> None:
    during: list[list[str]] = []
    up.cut(root, 10, lambda s: during.append([*values(root), str(s)]))
    assert during == [["1"] * 8 + ["10"]]
    assert values(root) == ["0"] * 8


def test_power_returns_when_interrupted(root: Path) -> None:
    def interrupted(_s: float) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        up.cut(root, 10, interrupted)
    assert values(root) == ["0"] * 8


def test_one_stuck_port_does_not_leave_the_others_off(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stuck = up.ports(root)[0]
    real = Path.write_text

    def write(self: Path, data: str, *a: object, **k: object) -> int:
        if self == stuck and data == "0":
            raise OSError("stuck")
        return real(self, data)

    monkeypatch.setattr(Path, "write_text", write)
    with pytest.raises(up.PowerError, match="1-1-port1"):
        up.cut(root, 10, lambda _s: None)
    assert values(root) == ["1"] + ["0"] * 7


def test_refuses_another_board(root: Path) -> None:
    (root / "proc/device-tree/model").write_text("Raspberry Pi 5 Model B\0")
    with pytest.raises(up.PowerError, match="Raspberry Pi 4"):
        up.check_board(root)


def test_refuses_with_a_usb_disk(root: Path) -> None:
    up.check_board(root)
    disk = root / "sys/devices/usb2/2-1/block/sda"
    disk.mkdir(parents=True)
    (root / "sys/block/sda").symlink_to(disk)
    with pytest.raises(up.PowerError, match="sda"):
        up.check_board(root)


def test_refuses_when_ports_are_missing(root: Path) -> None:
    (root / "sys/bus/usb/devices/2-0:1.0/usb2-port4/disable").unlink()
    with pytest.raises(up.PowerError, match="expected 8"):
        up.check_board(root)


class Units:
    """A systemctl that remembers what it was asked."""

    def __init__(self, active: str) -> None:
        """Start with these active units."""
        self.active, self.calls = active, []

    def __call__(self, *args: str) -> str:
        """Record the call; list the active units."""
        self.calls.append(args)
        return self.active if args[0] == "list-units" else ""


def test_the_gateway_and_mesh_links_are_put_back(root: Path) -> None:
    ctl = Units(
        "ftx-lora-gw.service loaded active running x\n"
        "wpa_supplicant@wlan1.service loaded active running x\n"
    )
    seen: list[str] = []
    up.power_cycle(root, lambda: seen.append("radio"), ctl, lambda _s: None)
    assert [c[0] for c in ctl.calls] == ["list-units", "stop", "start", "start"]
    assert ctl.calls[1][-1] == "ftx-lora-gw.service"
    # The mesh link's unit stops with its adapter and nothing else starts it.
    assert ctl.calls[2][-1] == "wpa_supplicant@wlan1.service"
    assert ctl.calls[3][-1] == "ftx-lora-gw.service"
    assert seen == ["radio"]


def test_services_return_even_if_the_radio_does_not(root: Path) -> None:
    ctl = Units("ftx-lora-gw.service loaded active running x\n")

    def dead() -> None:
        raise up.PowerError("no answer")

    with pytest.raises(up.PowerError, match="no answer"):
        up.power_cycle(root, dead, ctl, lambda _s: None)
    assert ctl.calls[-1] == ("start", "--no-block", "ftx-lora-gw.service")
    assert values(root) == ["0"] * 8


def test_nothing_is_stopped_on_a_board_it_refuses(root: Path) -> None:
    (root / "proc/device-tree/model").write_text("Something else\0")
    ctl = Units("ftx-lora-gw.service loaded active running x\n")
    with pytest.raises(up.PowerError):
        up.power_cycle(root, lambda: None, ctl, lambda _s: None)
    assert ctl.calls == []
