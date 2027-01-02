#!/usr/bin/env python3
"""Keep mule.local answering while the TAK host is away (FTX 2027, B-115).

mule.local is the TAK host's address on every node, so with the host switched off it
led nowhere for the five minutes a takeover needs: a browser waited, then gave up,
and no page could say why (found on two virtual nodes, 2027-01-01). So while the host
does not answer, this node gives the name its own address and its web server answers
with the start page, which says what is happening (ftx_go.home_page,
nginx-portal.conf). The host's first answer gives the name back.

Only the name moves. Takeover is ftx_failover.py's, which this neither reads nor
changes, and ots.<domain>, the address TAK apps use, never moves here.

Runs all the time, as root, on every node (units/ftx-web-name.service).
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import ftx_look

NODE = Path("/etc/fml-ftx/node.json")
#: One line, "address name". avahi-daemon and dnsmasq both read it.
HOSTS = Path("/etc/fml-ftx/avahi-hosts")
#: There while this node answers for the name (nginx-portal.conf).
HERE = Path("/run/fml-ftx/web-here")
#: Both read HOSTS again on SIGHUP.
READERS = ("avahi-daemon", "dnsmasq")
#: How often the host is asked, and how long it has to answer. Judgements.
EVERY_S = 5.0
ANSWER_S = 2.0
#: Misses in a row before the name moves: one lost packet must not move it.
MISSES = 3


def answers(address: str) -> bool:
    """Whether the host's own web pages, the https ones, take a connection."""
    try:
        with socket.create_connection((address, 443), ANSWER_S):
            return True
    except OSError:
        return False


def read_again() -> None:
    """Have both name services read HOSTS again."""
    for unit in READERS:
        subprocess.run(  # noqa: S603 - fixed argv
            ["/usr/bin/systemctl", "kill", "--kill-who=main", "-s", "HUP", unit],
            check=False,
            timeout=10,
        )


def point(address: str, hosts: Path = HOSTS) -> bool:
    """Give the name this address; return whether that was a change.

    Written in place, never replaced: avahi-daemon has this very file mounted over
    its own (units/avahi-ftx.conf), and would go on reading a replaced one.
    """
    line = f"{address} {ftx_look.WEB}"
    try:
        old = hosts.read_text("utf-8")
    except (OSError, UnicodeDecodeError):
        old = ""
    notes = [x for x in old.splitlines() if x.startswith("#")]
    new = "\n".join([*notes, line]) + "\n"
    if new == old:
        return False
    with hosts.open("w", encoding="utf-8") as f:
        f.write(new)
        f.flush()
        os.fsync(f.fileno())
    return True


class Name:
    """Who answers for the name now, judged once every EVERY_S."""

    def __init__(
        self,
        node: Path = NODE,
        hosts: Path = HOSTS,
        here: Path = HERE,
        ask: Callable[[str], bool] = answers,
        tell: Callable[[], None] = read_again,
    ) -> None:
        """Start with no misses: a node that starts first asks before it answers."""
        self.node, self.hosts, self.here = node, hosts, here
        self.ask, self.tell = ask, tell
        self.misses = 0

    def check(self) -> str:
        """Ask once, move the name if that is due, and return its address."""
        # Read each time: a takeover changes this node's role.
        node = json.loads(self.node.read_text("utf-8"))
        own, host = str(node["address"]), str(node["authority"])
        is_host = node["role"] == "authority" or own == host
        self.misses = 0 if is_host or self.ask(host) else self.misses + 1
        away = self.misses >= MISSES
        if not away and self.misses and self.here.exists():
            away = True  # restarted during an outage: no flapping back
        if away:
            # The page first, then the name that leads to it.
            self.here.parent.mkdir(parents=True, exist_ok=True)
            self.here.touch()
        else:
            self.here.unlink(missing_ok=True)
        address = own if away else host
        if point(address, self.hosts):
            print(f"{ftx_look.WEB} is {address} now", flush=True)
            self.tell()
        return address


def main() -> None:
    """Check until stopped."""
    argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0]).parse_args()
    name = Name()
    while True:
        try:
            name.check()
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
            print(f"not checked: {type(e).__name__}: {e}", flush=True)
        time.sleep(EVERY_S)


if __name__ == "__main__":
    main()
