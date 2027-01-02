#!/usr/bin/env python3
"""Decide which links between the nodes work (FTX 2027, B-116).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). Used by ftx_operations.py
on the TAK host. Its own radios say most: they are read every time. The other nodes'
files (ftx_where.py) add what those hear, and who they are.

A link is lost after two fresh readings in which neither end heard the other. A
reading that is old or missing says nothing, so the link is then "unknown".
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

#: A neighbor heard this lately is there. The nodes' own messages come every few
#: seconds (ftx_radios.py).
HEARD_S = 30.0
#: The same for a link this node is not on: the other node's reading is up to 30 s
#: old, and was fetched up to 30 s ago.
HEARD_FAR_S = 90.0
#: A node's file says something for this long after it was fetched.
FRESH_S = 75.0
#: As ftx_status.HEARTBEAT_FRESH_S: heartbeats come each minute, two may be lost.
LORA_S = 180.0
MISSES = 2
OK, LOST, UNKNOWN = "ok", "lost", "unknown"


def _radio(radios: Iterable[dict[str, Any]] | None, kind: str) -> dict[str, Any] | None:
    return next((r for r in radios or [] if r["kind"] == kind), None)


def heard(one: dict[str, Any] | None, other: str) -> dict[str, Any] | None:
    """Return what this radio heard of the radio with that address."""
    peers = one["peers"] if one else []
    return next((p for p in peers if other and p["mac"] == other), None)


class Links:
    """The nodes this one knows, and the state of each link between them."""

    def __init__(self, last: dict[str, Any]) -> None:
        """Go on from the last summary's memory, if it can be read."""
        known = last.get("known")
        known = known if isinstance(known, dict) else {}
        nodes, links = known.get("nodes"), known.get("links")
        #: By box: name, address, radio addresses by kind.
        self.nodes: dict[str, dict[str, Any]] = nodes if isinstance(nodes, dict) else {}
        self.state: dict[str, dict[str, Any]] = links if isinstance(links, dict) else {}
        #: By box: its last file and when it was fetched here.
        self.files: dict[str, tuple[float, dict[str, Any]]] = {}
        #: Nodes that should be there, as (name, address).
        self.expected: list[tuple[str, str]] = []

    def memory(self) -> dict[str, Any]:
        """Return what the next start needs."""
        return {"nodes": self.nodes, "links": self.state}

    def heard_from(
        self,
        peers: list[tuple[str, str]],
        files: list[dict[str, Any] | None],
        mono: float,
    ) -> None:
        """Take in the other nodes' files; None is a node that did not answer."""
        self.expected = peers
        for (_name, address), file in zip(peers, files, strict=True):
            if file is None:
                continue
            box = file["id"]
            self.files = {**self.files, box: (mono, file)}
            radios = file.get("radios") or []
            macs = {r["kind"]: r["mac"] for r in radios if r["mac"]}
            old = self.nodes.get(box, {})
            # One address is one node: a box that moved is not also where it was.
            others = {
                b: n
                for b, n in self.nodes.items()
                if b != box and n.get("address") != address
            }
            self.nodes = {
                **others,
                box: {
                    "name": file["node"],
                    "address": address,
                    "macs": {**old.get("macs", {}), **macs},
                    "seen": mono,
                },
            }

    def _file(self, box: str, mono: float) -> dict[str, Any] | None:
        at, file = self.files.get(box, (float("-inf"), None))
        return file if mono - at <= FRESH_S else None

    def mules(self, own: dict[str, Any], mono: float) -> list[dict[str, Any]]:
        """Return every node: this one, those known, and those never heard from."""
        found = [{"id": own["id"], "name": own["node"], "here": True, "age": 0.0}]
        addresses = {a for _n, a in self.expected}
        known = {n.get("address") for n in self.nodes.values()}
        for box, n in self.nodes.items():
            if box == own["id"] or n.get("address") not in addresses:
                continue
            age = max(0.0, mono - float(n.get("seen", mono)))
            here = self._file(box, mono) is not None
            found.append({"id": box, "name": n["name"], "here": here, "age": age})
        for listed, address in self.expected:
            # After a takeover the list gives this node's old place, and so its
            # name, to the node that is away.
            name = "The other mule" if listed == own["node"] else listed
            if address not in known:
                found.append({"id": address, "name": name, "here": False, "age": None})
        return found

    def _step(
        self, key: str, state: str, stamp: float, now: float, more: dict[str, Any]
    ) -> dict[str, Any]:
        """Move one link to its new state; LOST only at the second fresh miss."""
        old = self.state.get(key, {"state": UNKNOWN, "since": now})
        misses = 0
        if state == LOST:
            new = stamp != old.get("stamp")
            misses = int(old.get("misses", 0)) + (1 if new else 0)
            if misses < MISSES:
                state = old["state"]
        since = old["since"] if state == old["state"] else now
        new_state = {"state": state, "since": since, "misses": misses, "stamp": stamp}
        self.state = {**self.state, key: new_state}
        return {"state": state, "for": max(0.0, now - since), **more}

    def _mesh(
        self, a: dict[str, Any], b: dict[str, Any], kind: str, now: float
    ) -> dict[str, Any] | None:
        """Judge one radio link between two nodes."""
        ra, rb = _radio(a["radios"], kind), _radio(b["radios"], kind)
        mac_a = a["macs"].get(kind, "")
        mac_b = b["macs"].get(kind, "")
        limit = HEARD_S if a["own"] else HEARD_FAR_S
        found = [
            p
            for p in (heard(ra, mac_b), heard(rb, mac_a))
            if p is not None
            and p["age"] <= (limit if p is heard(ra, mac_b) else HEARD_FAR_S)
        ]
        # The node's own radio is read now; the far one's reading may be a minute
        # old, so it does not overrule a fresh "not heard" here.
        mine = heard(ra, mac_b)
        if a["own"] and ra and ra["read"] and (mine is None or mine["age"] > limit):
            found = []
        missing = [
            n["name"] for n, r in ((a, ra), (b, rb)) if r and r["present"] is False
        ]
        readings = [n["stamp"] for n, r in ((a, ra), (b, rb)) if r and r["read"]]
        key = "|".join((*sorted((a["id"], b["id"])), kind))
        about = {"a": a["name"], "b": b["name"], "kind": kind, "missing": missing}
        if found and not missing:
            best = max(found, key=lambda p: (p["dbm"] is not None, -p["age"]))
            more = {**about, "dbm": best["dbm"], "age": best["age"]}
            return self._step(key, OK, max(readings, default=0.0), now, more)
        more = {**about, "dbm": None, "age": None}
        if missing or (readings and mac_a and mac_b):
            stamp = max([*readings, *(n["stamp"] for n in (a, b) if n["radios"])])
            # Three nodes or more need not all hear each other: a pair that never
            # did is not a link.
            if not a["own"] and not missing and key not in self.state:
                return None
            return self._step(key, LOST, stamp, now, more)
        if not a["own"] and key not in self.state:
            return None
        return self._step(key, UNKNOWN, 0.0, now, more)

    def _lora(
        self, host: dict[str, Any], far: dict[str, Any], now: float
    ) -> dict[str, Any] | None:
        """Judge whether the far node hears the TAK host on LoRa."""
        if not host["lora"]["fitted"]:
            return None
        key = f"{host['id']}>{far['id']}|lora"
        more = {"a": host["name"], "b": far["name"], "kind": "lora", "missing": []}
        said = far["lora"]
        if said is None:
            return self._step(
                key, UNKNOWN, 0.0, now, {**more, "dbm": None, "age": None}
            )
        if not said["fitted"]:
            return None
        more = {**more, "dbm": None, "age": said["age"]}
        good = said["age"] is not None and said["age"] <= LORA_S
        return self._step(key, OK if good else LOST, far["stamp"], now, more)

    def judge(
        self, own: dict[str, Any], mono: float, now: float
    ) -> list[dict[str, Any]]:
        """Return every link, this node's own first."""
        macs = {r["kind"]: r["mac"] for r in own["radios"] if r["mac"]}
        known = self.nodes.get(own["id"], {}).get("macs", {})
        me = {
            "id": own["id"],
            "name": own["node"],
            "own": True,
            "radios": own["radios"],
            "macs": {**known, **macs},
            "lora": own["lora"],
            "stamp": mono,
        }
        if macs:  # a radio that is pulled out is still known by its address
            entry = {"name": own["node"], "address": "", "macs": me["macs"]}
            self.nodes = {**self.nodes, own["id"]: {**entry, "seen": mono}}
        far = []
        addresses = {a for _n, a in self.expected}
        for box, n in self.nodes.items():
            if box == own["id"] or n.get("address") not in addresses:
                continue
            file = self._file(box, mono)
            far.append(
                {
                    "id": box,
                    "name": n["name"],
                    "own": False,
                    "radios": file.get("radios") if file else None,
                    "macs": n.get("macs", {}),
                    "lora": file.get("lora") if file else None,
                    "stamp": self.files[box][0] if file else 0.0,
                }
            )
        pairs = [(me, f) for f in far]
        pairs += [(f, g) for i, f in enumerate(far) for g in far[i + 1 :]]
        out = []
        for a, b in pairs:
            kinds = {*a["macs"], *b["macs"]}
            for kind in ("wifi", "halow"):
                if kind in kinds and (link := self._mesh(a, b, kind, now)):
                    out.append(link)
            if a["own"] and (link := self._lora(a, b, now)):
                out.append(link)
        return out
