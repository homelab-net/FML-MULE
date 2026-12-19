#!/usr/bin/env python3
"""Restart a node's access point when it stops taking phones; say so on the status page.

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). On the bench on
2026-12-19 pi-mule-2's access point stopped accepting phones about two minutes
after it started, while the node ran on and its LoRa heartbeat went out every
minute. systemd starts hostapd again only when it exits, and the status page
checked only that its unit was active, so it stayed green. The Program Owner
asked on 2026-12-19 for "a check that restarts a node's Wi-Fi when it stops
taking phones, and show it as red on the status page".

What it can see, with no phone and no second radio: whether the access
point's interface is up, whether hostapd answers on its control socket, and
whether hostapd reports the access point enabled. hostapd.conf:
"ctrl_interface ... hostapd will create this directory and a UNIX domain
socket for listening to requests from external programs (CLI/GUI, etc.) for
status information and configuration" (templates/hostapd.conf). It cannot see
a radio whose driver reports the access point up but sends nothing: whether
the bench fault was of that kind is not known (UNVERIFIED until the Pi's
kernel log from that boot is read).

A systemd timer runs it every 30 s on every node, as root. After
FAILS_BEFORE_RESTART bad checks in a row it restarts ftx-hostapd.service, at
most MAX_RESTARTS times in RESTART_WINDOW_S, and then leaves the access point
to a person. What it found goes to STATE, which the status page reads.

Usage:
  ftx_ap_health.py --node /etc/fml-ftx/node.json
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

#: What the last check found, for the status page (root-only /run).
STATE = Path("/run/fml-ftx-ap.json")
#: hostapd's control sockets (templates/hostapd.conf ctrl_interface).
CTRL_DIR = Path("/run/hostapd")
SYSFS_NET = Path("/sys/class/net")
UNIT = "ftx-hostapd.service"
#: Bad checks in a row, 30 s apart, before a restart: about a minute.
FAILS_BEFORE_RESTART = 2
#: Restarts allowed in RESTART_WINDOW_S before it stops and leaves it red.
MAX_RESTARTS = 3
RESTART_WINDOW_S = 900
#: Seconds the unit must have been active before it is held against it.
STARTUP_GRACE_S = 30
#: Seconds hostapd has to answer on its control socket.
ANSWER_TIMEOUT_S = 2.0


def ask(interface: str, command: str, ctrl_dir: Path = CTRL_DIR) -> str | None:
    """Send one command to hostapd's control socket; None if it does not answer.

    The control interface is a UNIX datagram socket: the client binds a socket
    of its own, which is where hostapd sends the reply.
    """
    target = ctrl_dir / interface
    with tempfile.TemporaryDirectory(prefix="ftx-ap-") as tmp:
        own = os.path.join(tmp, "client")
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.bind(own)
            s.settimeout(ANSWER_TIMEOUT_S)
            try:
                s.sendto(command.encode(), str(target))
                return s.recv(4096).decode(errors="replace").strip()
            except OSError:
                return None


def operstate(interface: str, sysfs: Path = SYSFS_NET) -> str | None:
    """Return the interface's operational state from sysfs; None if it is gone."""
    try:
        return (sysfs / interface / "operstate").read_text().strip()
    except OSError:
        return None


def judge(state: str | None, pong: str | None, status: str | None) -> tuple[bool, str]:
    """Decide from what was read whether the access point can take phones."""
    if state is None:
        return False, "the Wi-Fi radio is gone"
    if state != "up":
        return False, f"the Wi-Fi radio is {state}"
    if pong != "PONG":
        return False, "hostapd does not answer"
    fields = dict(
        line.split("=", 1) for line in (status or "").splitlines() if "=" in line
    )
    if fields.get("state") != "ENABLED":
        return False, f"the access point is {fields.get('state') or 'not reporting'}"
    return True, "taking phones"


def check(
    interface: str, ctrl_dir: Path = CTRL_DIR, sysfs: Path = SYSFS_NET
) -> tuple[bool, str]:
    """Read the access point's state and judge it."""
    state = operstate(interface, sysfs)
    pong = ask(interface, "PING", ctrl_dir)
    status = ask(interface, "STATUS", ctrl_dir) if pong == "PONG" else None
    return judge(state, pong, status)


def step(
    state: dict[str, Any],
    ok: bool,
    why: str,
    up_for_s: float | None,
    restart: Callable[[], None],
    now: float,
) -> str:
    """Update state from one check; restart when due. Return what was done."""
    state["ok"], state["why"], state["checked"] = ok, why, now
    restarts = [t for t in state.get("restarts", []) if now - t < RESTART_WINDOW_S]
    state["restarts"] = restarts
    if ok:
        state["fails"] = 0
        state["gave_up"] = False
        return "ok"
    if up_for_s is not None and up_for_s < STARTUP_GRACE_S:
        return "starting"
    state["fails"] = state.get("fails", 0) + 1
    if state["fails"] < FAILS_BEFORE_RESTART:
        return "watching"
    if len(restarts) >= MAX_RESTARTS:
        state["gave_up"] = True
        return "gave up"
    restart()
    restarts.append(now)
    state["fails"] = 0
    return "restarted"


def active_for_s(unit: str = UNIT) -> float | None:
    """Seconds the unit has been active; None when it is not active."""
    try:
        out = subprocess.run(  # noqa: S603 - fixed argv
            [
                "/usr/bin/systemctl",
                "show",
                unit,
                "-P",
                "ActiveState",
                "-P",
                "ActiveEnterTimestampMonotonic",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        ).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return None
    if len(out) != 2 or out[0] != "active" or not out[1].isdigit():
        return None
    return time.monotonic() - int(out[1]) / 1e6


def main(argv: list[str]) -> int:
    """Run one check (the timer)."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--node", type=Path, default=Path("/etc/fml-ftx/node.json"))
    p.add_argument("--state", type=Path, default=STATE)
    a = p.parse_args(argv)
    interface = json.loads(a.node.read_text())["ap_interface"]
    try:
        state = json.loads(a.state.read_text())
    except (OSError, ValueError):
        state = {}
    ok, why = check(interface)

    def restart() -> None:
        subprocess.run(  # noqa: S603 - fixed argv
            ["/usr/bin/systemctl", "restart", UNIT], check=False, timeout=60
        )

    done = step(state, ok, why, active_for_s(), restart, time.time())
    tmp = a.state.with_suffix(".new")
    tmp.write_text(json.dumps(state) + "\n")
    tmp.chmod(0o644)
    os.replace(tmp, a.state)
    event = {"ev": "ap check", "done": done, "why": why}
    event["at"] = datetime.now(UTC).isoformat(timespec="seconds")
    print(json.dumps(event), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
