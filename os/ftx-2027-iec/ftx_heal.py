#!/usr/bin/env python3
"""Restart an OpenTAKServer process that is running but no longer answers.

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). systemd already starts
a process again when it exits (``Restart=on-failure``); this covers the other
case, a process that is still running but has stopped answering on its port, so
participants lose the TAK server while systemd sees nothing wrong. It is a
recorded deviation for ``TBR-HA-01`` (INITIAL-CAPABILITY.md section 3), made on
the Program Owner's 2026-12-14 direction, and decides nothing that trade decides:
no failover, no second server, one restart of one local process.

It also covers a third case found by the exercise-day soak (2026-12-18): when
RabbitMQ restarts, OpenTAKServer's connection handler stops relaying for every
phone already connected, and starts again only when each phone reconnects.
OpenTAKServer 1.8.4 eud_handler/EudHandler.py: its broker connection's
on_close only stops that connection's loop, and publish_cot then logs
"RabbitMQ channel is closed, not publishing cot" and keeps the event. Nothing
reconnects. The phone's own TCP connection stays up, so it shows connected
and receives nothing. When RabbitMQ became active after OpenTAKServer did,
this restarts OpenTAKServer, which systemd carries to the connection handler
and the CoT parser (their units' PartOf=opentakserver.service); every phone
then reconnects by itself.

A systemd timer on the TAK host runs it every 30 s, as root. For each watched
process: if its unit has been active for at least STARTUP_GRACE_S and its port
has not answered FAILS_BEFORE_RESTART runs in a row, the unit is restarted once
and the count starts again. A unit systemd does not report active is left to
systemd. Every restart is logged to the journal and kept in the state file,
which the status page reads.

Usage:
  ftx_heal.py --state /var/lib/fml-ftx/heal.json
"""

from __future__ import annotations

import argparse
import json
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

#: Consecutive unanswered checks, 30 s apart, before a restart: about 90 s,
#: long enough that one slow answer under load does not restart the server.
FAILS_BEFORE_RESTART = 3
#: Seconds a unit must have been active before its port is held against it.
#: OpenTAKServer's start (database migrations, then the web API) has no
#: measured duration on the selected board; this is a margin, not a figure.
STARTUP_GRACE_S = 180
#: Seconds a port has to answer in.
ANSWER_TIMEOUT_S = 10
#: Restarts kept in the state file for the status page.
KEEP_RESTARTS = 20

Probe = Callable[[], bool]


@dataclass(frozen=True)
class Watched:
    """One process to watch: its unit and how to ask whether it answers."""

    unit: str
    label: str
    probe: Probe


def tls_answers(host: str, port: int, timeout: float = ANSWER_TIMEOUT_S) -> Probe:
    """Answer True if a TLS server at host:port takes part in a handshake.

    The server asks for a client certificate this probe does not have, so it
    may end the handshake with an alert: that is still an answer. A process
    that is running but stuck accepts the TCP connection (the kernel does) and
    then says nothing, which is what this detects.
    """

    def run() -> bool:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            with (
                socket.create_connection((host, port), timeout=timeout) as raw,
                ctx.wrap_socket(raw, do_handshake_on_connect=False) as s,
            ):
                s.settimeout(timeout)
                try:
                    s.do_handshake()
                except ssl.SSLError:
                    return True  # an alert is an answer
                return True
        except (TimeoutError, OSError):
            return False

    return run


def http_answers(url: str, timeout: float = ANSWER_TIMEOUT_S) -> Probe:
    """Answer True if an HTTP server answers url at all, with any status."""

    def run() -> bool:
        try:
            with urllib.request.urlopen(url, timeout=timeout):  # noqa: S310 (local http)
                return True
        except urllib.error.HTTPError:
            return True  # a 404 or 401 is an answer
        except (TimeoutError, OSError):
            return False

    return run


def watched() -> list[Watched]:
    """Return the processes watched on the TAK host.

    Ports: the SSL CoT listener (OTS_SSL_STREAMING_PORT, opentakserver
    defaultconfig.py at 1.8.4, 8089) and the web API nginx proxies to
    (templates/nginx-ots.conf, 127.0.0.1:8081).
    """
    return [
        Watched(
            "eud_handler_ssl.service",
            "TAK connections (8089)",
            tls_answers("127.0.0.1", 8089),
        ),
        Watched(
            "opentakserver.service",
            "TAK server API (8081)",
            http_answers("http://127.0.0.1:8081/"),
        ),
    ]


def systemctl(*args: str) -> str:
    """Run systemctl and return what it printed; empty if it could not run."""
    try:
        r = subprocess.run(  # noqa: S603 (fixed argv, no shell)
            ["/usr/bin/systemctl", *args],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.strip()


def active_for(unit: str) -> float | None:
    """Seconds the unit has been active; None if it is not active or unknown."""
    if systemctl("is-active", unit) != "active":
        return None
    since = systemctl("show", "-P", "ActiveEnterTimestampMonotonic", unit)
    if not since.isdigit() or int(since) == 0:
        return None
    # systemd's monotonic timestamps are CLOCK_MONOTONIC microseconds, the
    # clock time.monotonic() reads on Linux.
    return time.monotonic() - int(since) / 1_000_000


#: The broker the TAK services publish through, and the unit whose restart
#: systemd carries to the connection handler and the CoT parser.
BROKER_UNIT = "rabbitmq-server.service"
TAK_UNIT = "opentakserver.service"
BROKER_LABEL = "TAK services, after RabbitMQ restarted"


def broker_restarted(broker_up_for: float | None, tak_up_for: float | None) -> bool:
    """Whether RabbitMQ became active after OpenTAKServer did.

    Both are seconds active; None for a unit that is not active, which is left
    to systemd. A broker active for less time than OpenTAKServer started after
    it, so every connection OpenTAKServer opened at its start was to the old
    broker.
    """
    if broker_up_for is None or tak_up_for is None:
        return False
    return broker_up_for < tak_up_for


def step(
    state: dict[str, Any],
    w: Watched,
    up_for: float | None,
    restart: Callable[[str], None],
    now: str,
) -> str:
    """Advance one watched process by one run; return what was done."""
    fails = state.setdefault("fails", {})
    if up_for is None:
        fails[w.unit] = 0
        return "left to systemd"
    if up_for < STARTUP_GRACE_S:
        fails[w.unit] = 0
        return "starting"
    if w.probe():
        fails[w.unit] = 0
        return "answers"
    fails[w.unit] = fails.get(w.unit, 0) + 1
    if fails[w.unit] < FAILS_BEFORE_RESTART:
        return f"no answer ({fails[w.unit]} of {FAILS_BEFORE_RESTART})"
    restart(w.unit)
    fails[w.unit] = 0
    restarts = state.setdefault("restarts", [])
    restarts.append({"unit": w.unit, "label": w.label, "at": now})
    del restarts[:-KEEP_RESTARTS]
    return "restarted"


def run_once(
    state_path: Path,
    items: list[Watched],
    up: Callable[[str], float | None] = active_for,
    restart: Callable[[str], None] = lambda u: print(systemctl("restart", u)),
) -> dict[str, str]:
    """Run every watched process once and save the state."""
    try:
        state = json.loads(state_path.read_text("utf-8"))
    except (OSError, ValueError):
        state = {}
    now = datetime.now(UTC).isoformat(timespec="seconds")
    done = {}
    if broker_restarted(up(BROKER_UNIT), up(TAK_UNIT)):
        restart(TAK_UNIT)
        restarts = state.setdefault("restarts", [])
        restarts.append({"unit": TAK_UNIT, "label": BROKER_LABEL, "at": now})
        del restarts[:-KEEP_RESTARTS]
        done[BROKER_UNIT] = "restarted"
        # Its own probes run at the next timer run, once it is back up.
        items = [w for w in items if w.unit != TAK_UNIT]
    done.update({w.unit: step(state, w, up(w.unit), restart, now) for w in items})
    for unit, what in done.items():
        if what == "restarted":
            print(json.dumps({"ev": "restarted", "unit": unit, "at": now}), flush=True)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_path.with_name(state_path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2) + "\n", "utf-8")
    tmp.replace(state_path)
    return done


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--state", type=Path, default=Path("/var/lib/fml-ftx/heal.json"))
    a = p.parse_args(argv)
    run_once(a.state, watched())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
