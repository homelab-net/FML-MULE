#!/usr/bin/env python3
"""Cut and restore a Raspberry Pi 4's USB power, to revive a hung radio.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). On the bench on 2026-12-18
a RAK4631 on firmware 2.7.15 stayed silent on USB after the Pi restarted. A USB
reset did not bring it back; ten seconds without USB power did, twice. Run by
hand, through ``ftx_radio.py power-cycle``; nothing runs it on its own.

All four sockets lose power together: the Pi 4's are switched as one group
(uhubctl README: "USB2 hub `1-1`, 4 ports ganged, dual to USB3 hub `2`"). So
every USB device on the node drops out, including a USB mesh adapter, and this
refuses to run with a USB disk attached. A radio with its own battery does not
lose power and is not helped.
"""

from __future__ import annotations

import signal
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

#: How long the bench needed no power for (10 s worked; shorter was not tried).
OFF_S = 10.0
BOARD = "Raspberry Pi 4"
#: The four sockets' USB 2 and USB 3 halves. Linux ABI, sysfs-bus-usb, port<X>/
#: disable: "controls the state of a USB port, including Vbus power output".
PORT_GLOBS = (
    "sys/bus/usb/devices/1-1:1.0/1-1-port*/disable",
    "sys/bus/usb/devices/2-0:1.0/usb2-port*/disable",
)
PORT_COUNT = 8
GATEWAY = "ftx-lora-gw.service"
MESH_UNITS = "wpa_supplicant@*.service"
#: systemctl stop waits for the gateway to end; anything longer has hung.
SYSTEMCTL_TIMEOUT_S = 60


class PowerError(Exception):
    """The power cut was refused or did not end well."""


def ports(root: Path) -> list[Path]:
    """Return the switch file of every USB socket."""
    return sorted(p for g in PORT_GLOBS for p in root.glob(g))


def check_board(root: Path) -> None:
    """Refuse a board this is not known to work on, or one with a USB disk."""
    model = root / "proc/device-tree/model"
    name = model.read_text().strip("\0\n ") if model.exists() else "unknown"
    if not name.startswith(BOARD):
        raise PowerError(f"only for a {BOARD}; this board is: {name}")
    disks = sorted(
        d.name for d in (root / "sys/block").iterdir() if "/usb" in str(d.resolve())
    )
    if disks:
        raise PowerError(
            f"a USB disk is attached ({', '.join(disks)}); cutting its power can "
            "lose data. Unmount and unplug it first"
        )
    found = len(ports(root))
    if found != PORT_COUNT:
        raise PowerError(f"found {found} USB port switches, expected {PORT_COUNT}")


def restore(switches: list[Path]) -> None:
    """Turn every port on, trying them all before reporting a failure."""
    stuck = []
    for p in switches:
        try:
            p.write_text("0")
        except OSError as e:
            stuck.append(f"{p.parent.name}: {e}")
    if stuck:
        raise PowerError(
            "USB power not restored, restart the node: " + "; ".join(stuck)
        )


def cut(root: Path, seconds: float, sleep: Callable[[float], None]) -> None:
    """Turn every USB port off, wait, and turn them on whatever happens."""
    switches = ports(root)
    try:
        for p in switches:
            p.write_text("1")
        sleep(seconds)
    finally:
        restore(switches)


def systemctl(*args: str) -> str:
    """Run systemctl and return what it printed."""
    return subprocess.run(  # noqa: S603 - fixed program
        ["/usr/bin/systemctl", *args],
        check=True,
        capture_output=True,
        text=True,
        timeout=SYSTEMCTL_TIMEOUT_S,
    ).stdout


def power_cycle(
    root: Path,
    check_radio: Callable[[], None],
    ctl: Callable[..., str] = systemctl,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Cut USB power, check the radio answers, and put the services back.

    The gateway is stopped first, so it does not hold the radio's port. A USB
    mesh adapter's wpa_supplicant@ unit is bound to its device
    (templates/wpa-device.conf), so it stops with the adapter; the device's
    .wants/ link starts it when the adapter is back, and starting the units
    again here covers a node installed before that link.
    """
    check_board(root)
    listed = ctl(
        "list-units", "--plain", "--no-legend", "--state=active", GATEWAY, MESH_UNITS
    )
    active = [line.split()[0] for line in listed.splitlines() if line.strip()]
    mesh = [u for u in active if u != GATEWAY]
    try:
        if GATEWAY in active:
            ctl("stop", GATEWAY)
        try:
            cut(root, OFF_S, sleep)
        finally:
            if mesh:
                ctl("start", "--no-block", *mesh)
        check_radio()
    finally:
        if GATEWAY in active:
            ctl("start", "--no-block", GATEWAY)


def ignore_disconnects() -> None:
    """Finish even if the SSH session that started this drops or is stopped."""
    for s in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(s, signal.SIG_IGN)
