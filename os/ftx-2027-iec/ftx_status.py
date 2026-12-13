#!/usr/bin/env python3
"""Write the FTX 2027 node status page that participants and the admin read.

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). A stand-in for the
production status aggregator (FML-ADR-046), which stays a placeholder: this is a
oneshot a systemd timer runs every 30 s, it decides nothing, and it only
reports what it can observe from this node.

Each check answers ``ok``, ``bad`` or ``unknown``. ``unknown`` is a real answer:
a check that could not run says so instead of guessing ``ok`` (AGENTS.md,
characteristic failure 5).

Usage:
  ftx_status.py --node /etc/fml-ftx/node.json --out /var/lib/fml-ftx/www
"""

from __future__ import annotations

import argparse
import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

#: The OpenTAKServer SSL CoT port participants connect to (OTS default,
#: OTS_SSL_STREAMING_PORT in opentakserver/defaultconfig.py at 1.8.4).
OTS_SSL_PORT = 8089
#: Certificate enrollment port (OpenTAKServer-Installer nginx config, 0381aac).
OTS_ENROLL_PORT = 8446
#: Below this free space the map and database stores are at risk.
MIN_FREE_BYTES = 1_000_000_000
#: A clock earlier than this cannot be right: it predates this software. A Pi 4
#: has no real-time clock, so a node booted without a time source starts at its
#: last saved time; TLS certificate checks depend on it.
EARLIEST_PLAUSIBLE = datetime(2026, 12, 1, tzinfo=UTC)

Check = Callable[[], str]


def unit_active(unit: str) -> Check:
    """Check that a systemd unit is active; ``unknown`` if systemctl cannot say."""

    def run() -> str:
        try:
            r = subprocess.run(  # noqa: S603 (fixed argv, no shell)
                ["/usr/bin/systemctl", "is-active", unit],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return "unknown"
        state = r.stdout.strip()
        if state == "active":
            return "ok"
        if state in ("inactive", "failed", "deactivating"):
            return "bad"
        return "unknown"

    return run


def tcp_open(host: str, port: int) -> Check:
    """Something accepts a TCP connection at host:port."""

    def run() -> str:
        try:
            with socket.create_connection((host, port), timeout=3):
                return "ok"
        except OSError:
            return "bad"

    return run


def http_ok(url: str) -> Check:
    """Check that an HTTP GET returns 2xx."""

    def run() -> str:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:  # noqa: S310 (local http)
                return "ok" if 200 <= r.status < 300 else "bad"
        except OSError:
            return "bad"

    return run


def clock_plausible(now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> Check:
    """Check that the node's clock is not obviously in the past."""
    return lambda: "ok" if now() >= EARLIEST_PLAUSIBLE else "bad"


def disk_free(path: str) -> Check:
    """At least MIN_FREE_BYTES free where the stores live."""

    def run() -> str:
        try:
            return "ok" if shutil.disk_usage(path).free >= MIN_FREE_BYTES else "bad"
        except OSError:
            return "unknown"

    return run


def checks_for(node: dict[str, Any], authority: str) -> list[tuple[str, Check]]:
    """Return the checks one node runs, from its manifest."""
    out: list[tuple[str, Check]] = [
        ("Wi-Fi access point", unit_active("ftx-hostapd.service")),
        ("Maps on this node", unit_active("ftx-martin.service")),
        (
            "TAK server reachable",
            tcp_open(authority, OTS_SSL_PORT),
        ),
        ("Enrollment reachable", tcp_open(authority, OTS_ENROLL_PORT)),
        ("Node clock", clock_plausible()),
        ("Storage", disk_free("/var/lib")),
    ]
    if node.get("role") == "authority":
        out.insert(2, ("TAK server process", unit_active("opentakserver.service")))
    if node.get("lora"):
        out.append(("Meshtastic gateway", unit_active("ftx-lora-gw.service")))
    return out


def evaluate(checks: list[tuple[str, Check]]) -> list[dict[str, str]]:
    """Run every check; a check that raises is ``unknown``, never ``ok``."""
    results = []
    for label, check in checks:
        try:
            state = check()
        except Exception:
            state = "unknown"
        if state not in ("ok", "bad", "unknown"):
            state = "unknown"
        results.append({"label": label, "state": state})
    return results


def write(node: dict[str, Any], results: list[dict[str, str]], out: Path) -> Path:
    """Write status.json atomically, so the page never reads half a file."""
    doc = {
        "node": node.get("node", "?"),
        "role": node.get("role", "?"),
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "age_note": time.strftime("%H:%M:%S node time"),
        "checks": results,
    }
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / ".status.json.tmp"
    tmp.write_text(json.dumps(doc, indent=2) + "\n", "utf-8")
    final = out / "status.json"
    tmp.replace(final)
    return final


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--node", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument(
        "--authority", help="authority address (default: ots.<domain> lookup)"
    )
    a = p.parse_args(argv)
    node = json.loads(a.node.read_text("utf-8"))
    authority = a.authority or f"ots.{node.get('domain', 'invalid')}"
    write(node, evaluate(checks_for(node, authority)), a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
