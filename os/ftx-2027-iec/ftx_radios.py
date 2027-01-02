#!/usr/bin/env python3
"""Read what this node's mesh radios hear of the other nodes (FTX 2027, B-116).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). The Operations page shows
each link between two nodes. Every node measures its own radios and how long ago it
heard each neighbor, and ftx_where.py puts that in the file only other nodes may
read. An age is measured by the node that heard, so two clocks that differ do not
matter.

batman-adv's "last seen" says when a neighbor was last heard: its own messages come
every few seconds on every link. ``iw station dump`` gives the signal. Both are
reads; nothing is set and nothing is sent.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ftx_render
import ftx_status

#: "halow0" -> "halow", "wmesh0" -> "wifi".
KINDS = {v: k for k, v in ftx_render.MESH_NAMES.items()}
MAC = re.compile(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}")
#: The most neighbors taken from one radio: more than an exercise has nodes.
MOST_PEERS = 32


def last_seen(text: str | None) -> dict[str, dict[str, float]]:
    """Read ``batctl meshif bat0 neighbors -H``: seconds since each was heard."""
    found: dict[str, dict[str, float]] = {}
    for line in (text or "").splitlines():
        got = re.match(r"\s*(\S+)\s+([0-9a-f:]{17})\s+(\d+(?:\.\d+)?)s\b", line)
        if got:
            found.setdefault(got[1], {})[got[2]] = float(got[3])
    return found


def signals(text: str | None) -> dict[str, int]:
    """Read each neighbor's signal in dBm from ``iw dev <radio> station dump``."""
    found: dict[str, int] = {}
    mac = ""
    for line in (text or "").splitlines():
        if line.startswith("Station "):
            mac = line.split()[1].lower()
        elif mac and (got := re.match(r"\s*signal:\s*(-\d+)", line)):
            found[mac] = int(got[1])
    return found


def measure(
    node: dict[str, Any], output: Callable[[list[str]], str | None] = ftx_status.output
) -> list[dict[str, Any]]:
    """Return this node's mesh radios and the neighbors each one hears.

    ``present`` is None when the list of radios could not be read: that is not
    known, which is not the same as missing.
    """
    names = [n for n in node.get("mesh_links", []) if n in KINDS]
    if not names:
        return []
    try:
        links = {
            x["ifname"]: x
            for x in json.loads(output([ftx_status.IP, "-j", "link", "show"]) or "")
        }
    except (ValueError, KeyError, TypeError):
        links = None
    seen = output([ftx_status.BATCTL, "meshif", "bat0", "neighbors", "-H"])
    ages = last_seen(seen)
    found = []
    for name in names:
        dbm = signals(output([ftx_status.IW, "dev", name, "station", "dump"]))
        found.append(
            {
                "kind": KINDS[name],
                "present": None if links is None else name in links,
                "mac": str((links or {}).get(name, {}).get("address", "")).lower(),
                # No answer from batctl is not "no neighbor".
                "read": seen is not None,
                "peers": [
                    {"mac": mac, "age": age, "dbm": dbm.get(mac)}
                    for mac, age in ages.get(name, {}).items()
                ],
            }
        )
    return found


def lora(
    node: dict[str, Any],
    path: Path = ftx_status.HEARTBEAT,
    now: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Return how long ago this node heard the TAK host on LoRa, None if never.

    Only a node that is not the host hears that: the host's heartbeat goes one way.
    ``up`` is how long this node has been on. The reading is gone after a restart,
    and a heartbeat comes once a minute, so "never" means nothing at first.
    """
    if not node.get("lora"):
        return {"fitted": False, "age": None, "up": now()}
    try:
        age = now() - float(json.loads(path.read_text("utf-8"))["heard_monotonic"])
    except (OSError, ValueError, KeyError, TypeError):
        return {"fitted": True, "age": None, "up": now()}
    age = round(age, 1) if age >= 0 else None
    return {"fitted": True, "age": age, "up": now()}


def _peer(value: Any) -> dict[str, Any] | None:  # noqa: ANN401
    try:
        mac, age, dbm = str(value["mac"]).lower(), float(value["age"]), value["dbm"]
    except (KeyError, TypeError, ValueError):
        return None
    if not MAC.fullmatch(mac) or not 0 <= age < 1e7:
        return None
    return {"mac": mac, "age": age, "dbm": dbm if isinstance(dbm, int) else None}


def read_radios(value: Any) -> list[dict[str, Any]] | None:  # noqa: ANN401
    """Check another node's radios; None when it sent none, as older ones do."""
    if not isinstance(value, list):
        return None
    found = []
    for radio in value[: len(KINDS)]:
        if not isinstance(radio, dict) or radio.get("kind") not in KINDS.values():
            continue
        mac = str(radio.get("mac", "")).lower()
        peers = radio.get("peers")
        peers = peers[:MOST_PEERS] if isinstance(peers, list) else []
        present = radio.get("present")
        found.append(
            {
                "kind": radio["kind"],
                "present": present if isinstance(present, bool) else None,
                "mac": mac if MAC.fullmatch(mac) else "",
                "read": radio.get("read") is True,
                "peers": [p for p in map(_peer, peers) if p],
            }
        )
    return found


def read_lora(value: Any) -> dict[str, Any] | None:  # noqa: ANN401
    """Check another node's LoRa reading; None when it sent none."""
    if not isinstance(value, dict) or not isinstance(value.get("fitted"), bool):
        return None

    def seconds(key: str) -> float | None:
        got = value.get(key)
        good = isinstance(got, int | float) and not isinstance(got, bool) and got >= 0
        return float(got) if good else None

    return {"fitted": value["fitted"], "age": seconds("age"), "up": seconds("up")}


def older(radios: list[dict[str, Any]], by: float) -> list[dict[str, Any]]:
    """Add the time since the reading to every age in it."""
    return [
        {**r, "peers": [{**p, "age": p["age"] + by} for p in r["peers"]]}
        for r in radios
    ]
