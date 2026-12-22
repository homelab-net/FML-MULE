#!/usr/bin/env python3
"""Forget phones that left without a word, so that they can join again.

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``), BB-74. A phone that
walks out of range, or whose goodbye is lost, stays in the access point's list.
On the bench on 2026-12-21 the Pi's own Wi-Fi then refused that device for as
long as the entry stood, over three minutes, while everyone else could join.
Removing the entry let it in within a second. The driver's own "inactive time"
does not show it: it goes back to zero about every 30 s for a phone that is gone.

A phone has left when nothing more arrives from it (``rx packets``) and either

- the bridge has since heard it from somewhere else, so it is on another node, or
- it stays silent for QUIET_S and does not answer when it is called, or
- it stays silent for UNKNOWN_S and its address is not known, so nobody can call.

Only that phone's entry is removed, with hostapd's DEAUTHENTICATE. A phone that
was there after all is told so and joins again by itself.

ftx-ap-health.service runs this every 30 s on every node, as root.

Usage:
  ftx_ap_left.py --node /etc/fml-ftx/node.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ftx_ap_health

BRIDGE = "br0"
#: Each phone's packet count and since when it has stood still (root-only /run).
SEEN = Path("/run/fml-ftx-ap-phones.json")
#: A phone running TAK sends something far more often than this.
QUIET_S = 60.0
UNKNOWN_S = 300.0
#: A phone that has only just joined may not have sent anything yet.
JUST_JOINED_S = 10
#: Time for a phone, perhaps dozing, to answer.
ANSWER_S = 3.0
COMMAND_TIMEOUT_S = 10
CALLS_AT_ONCE = 16

Run = Callable[[list[str]], str]
#: Each phone's packets received so far, if the driver says so, and the seconds
#: since it joined.
Phones = dict[str, tuple[int | None, int]]


def _run(cmd: list[str]) -> str:
    return subprocess.run(  # noqa: S603
        cmd, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_S, check=False
    ).stdout


def phones(interface: str, run: Run = _run) -> Phones:
    """Read the access point's list of phones."""
    found: Phones = {}
    mac = ""
    for line in run(["iw", "dev", interface, "station", "dump"]).splitlines():
        if got := re.match(r"Station ([0-9a-f:]{17}) ", line):
            mac = got[1]
            found[mac] = (None, 0)
        elif mac and (got := re.match(r"\s*rx packets:\s*(\d+)", line)):
            found[mac] = (int(got[1]), found[mac][1])
        elif mac and (got := re.match(r"\s*connected time:\s*(\d+)", line)):
            found[mac] = (found[mac][0], int(got[1]))
    return found


def elsewhere(interface: str, run: Run = _run) -> set[str]:
    """Return the addresses the bridge last heard through another port."""
    out = set()
    for line in run(["bridge", "fdb", "show", "br", BRIDGE]).splitlines():
        got = re.match(r"([0-9a-f:]{17}) dev (\S+)", line)
        if got and got[2] != interface and "permanent" not in line:
            out.add(got[1])
    return out


def call(mac: str, run: Run = _run) -> bool:
    """Send something the phone has to answer; False if its address is not known."""
    known = False
    for line in run(["ip", "-4", "neigh", "show", "dev", BRIDGE]).splitlines():
        words = line.split()
        if mac in words:
            known = True
            run(["ping", "-c", "2", "-i", "0.5", "-W", "1", "-I", BRIDGE, words[0]])
    return known


def gone(
    interface: str,
    before: dict[str, list[float]],
    now: float,
    run: Run = _run,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, str], dict[str, list[float]]]:
    """Find the phones that left, each with the reason, and what to remember."""
    listed = phones(interface, run)
    moved = elsewhere(interface, run)
    suspects: dict[str, str] = {}
    seen: dict[str, list[float]] = {}
    silent: dict[str, float] = {}
    for mac, (packets, age) in listed.items():
        if packets is None:
            continue  # nothing says that it left
        last = before.get(mac)
        since = last[1] if last and last[0] == packets and last[1] <= now else now
        seen[mac] = [packets, since]
        if age < JUST_JOINED_S:
            continue
        if mac in moved:
            suspects[mac] = "it is on another node"
        elif now - since >= QUIET_S:
            silent[mac] = now - since
    # All at once: each one that is gone takes a second or two to not answer.
    with ThreadPoolExecutor(CALLS_AT_ONCE) as pool:
        called = dict(
            zip(silent, pool.map(lambda m: call(m, run), silent), strict=True)
        )
    for mac, known in called.items():
        if known:
            suspects[mac] = "it does not answer"
        elif silent[mac] >= UNKNOWN_S:
            suspects[mac] = "it has gone quiet"
    if not suspects:
        return {}, seen
    # Look again: whatever arrived meanwhile means that the phone is here.
    sleep(ANSWER_S)
    again = phones(interface, run)
    moved = elsewhere(interface, run)
    left = {
        mac: why
        for mac, why in suspects.items()
        if mac in again
        and again[mac][0] == listed[mac][0]
        and (mac in moved or why != "it is on another node")
    }
    return left, {mac: v for mac, v in seen.items() if mac not in left}


def read_seen(path: Path) -> dict[str, list[float]]:
    """Read what the last run remembered; nothing if there is none."""
    try:
        value = json.loads(path.read_text())
        return {str(m): [float(p), float(s)] for m, (p, s) in value.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description="Forget phones that left without a word.")
    p.add_argument("--node", type=Path, required=True)
    interface = json.loads(p.parse_args(argv).node.read_text())["ap_interface"]
    left, seen = gone(interface, read_seen(SEEN), time.monotonic())
    for mac, why in left.items():
        answer = ftx_ap_health.ask(interface, f"DEAUTHENTICATE {mac}")
        # The last two bytes are enough to follow one phone in a log.
        print(
            json.dumps(
                {"ev": "phone left", "phone": mac[-5:], "why": why, "ap": answer}
            ),
            flush=True,
        )
    new = SEEN.with_suffix(".new")
    new.write_text(json.dumps(seen))
    os.chmod(new, 0o600)
    new.replace(SEEN)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
