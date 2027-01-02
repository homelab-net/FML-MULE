#!/usr/bin/env python3
"""Decide which links between the nodes work (FTX 2027, B-116).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). Used by ftx_operations.py
on the TAK host. Its own radios say most: they are read every time. The other nodes'
files (ftx_where.py) add what those hear, and who they are.

A link is lost after two fresh readings in which this end did not hear the other, and
works one way only when just one end hears. A reading that is old or missing says
nothing, so the link is then "unknown". With three nodes or more, two that never heard
each other have no direct link: that is no fault.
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
ONE_WAY, NONE = "one-way", "none"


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
        #: Since when this node's own radio has not heard the other, by link.
        self.silent: dict[str, float] = {}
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
        """Move one link to its new state; a fault only at the second fresh reading."""
        old = self.state.get(key, {"state": UNKNOWN, "since": now})
        misses, working = 0, state == OK
        if state in (LOST, ONE_WAY):
            new = stamp != old.get("stamp")
            misses = int(old.get("misses", 0)) + (1 if new else 0)
            if misses < MISSES:
                state = old["state"]
        heard = old.get("heard") if not working else now - float(more["age"] or 0.0)
        # Lost since it was last heard, not since the second reading made it sure.
        begun = heard if state == LOST and heard is not None else now
        since = old["since"] if state == old["state"] else begun
        ever = bool(old.get("ever")) or state in (OK, ONE_WAY)
        new_state = {"state": state, "since": since, "misses": misses, "stamp": stamp}
        new_state |= {"ever": ever, "heard": heard}
        self.state = {**self.state, key: new_state}
        return {"state": state, "for": max(0.0, now - since), "ever": ever, **more}

    def _deaf(
        self, a: dict[str, Any], b: dict[str, Any], kind: str, key: str
    ) -> tuple[dict[str, Any] | None, str | None, bool]:
        """Return the best hearing, who does not hear the other, and if both are known.

        The far node's reading may be a minute old. So what it heard counts only from
        after this node's radio fell silent, or a link just lost would look one-way.
        """
        ra, rb = _radio(a["radios"], kind), _radio(b["radios"], kind)
        mac_a, mac_b = a["macs"].get(kind, ""), b["macs"].get(kind, "")
        near = HEARD_S if a["own"] else HEARD_FAR_S
        mine, theirs = heard(ra, mac_b), heard(rb, mac_a)
        mine = mine if mine and mine["age"] <= near else None
        theirs = theirs if theirs and theirs["age"] <= HEARD_FAR_S else None
        knows_a = bool(ra and ra["read"] and mac_b)
        knows_b = bool(rb and rb["read"] and mac_a)
        if mine or not knows_a:
            self.silent = {k: t for k, t in self.silent.items() if k != key}
        elif key not in self.silent:
            self.silent = {**self.silent, key: a["stamp"]}
        if theirs and key in self.silent:
            if b["stamp"] - theirs["age"] <= self.silent[key]:
                theirs = None
        both = knows_a and knows_b
        deaf = None
        if both and bool(mine) != bool(theirs):
            deaf = b["name"] if mine else a["name"]
        return mine or theirs, deaf, both

    def _mesh(
        self, a: dict[str, Any], b: dict[str, Any], kind: str, now: float, many: bool
    ) -> dict[str, Any]:
        """Judge one radio link between two nodes."""
        key = "|".join((*sorted((a["id"], b["id"])), kind))
        best, deaf, both = self._deaf(a, b, kind, key)
        ra, rb = _radio(a["radios"], kind), _radio(b["radios"], kind)
        ends = ((a, ra), (b, rb))
        missing = [n["name"] for n, r in ends if r and r["present"] is False]
        readings = [n["stamp"] for n, r in ends if r]
        more = {"a": a["name"], "b": b["name"], "kind": kind, "missing": missing}
        more |= {"deaf": None, "both": both, "dbm": None, "age": None}
        if best and not missing:
            more |= {"dbm": best["dbm"], "age": best["age"], "deaf": deaf}
            # A fault of the far node's reading needs two of its readings.
            stamp = b["stamp"] if deaf == b["name"] else a["stamp"]
            return self._step(key, ONE_WAY if deaf else OK, stamp, now, more)
        known = a["macs"].get(kind) and b["macs"].get(kind)
        if missing or (known and any(r and r["read"] for _n, r in ends)):
            if many and not missing and not self.state.get(key, {}).get("ever"):
                return self._step(key, NONE, 0.0, now, more)
            return self._step(key, LOST, max(readings, default=0.0), now, more)
        return self._step(key, UNKNOWN, 0.0, now, more)

    def _lora(
        self, host: dict[str, Any], far: dict[str, Any], now: float
    ) -> dict[str, Any] | None:
        """Judge whether the far node hears the TAK host on LoRa."""
        if not host["lora"]["fitted"]:
            return None
        key = f"{host['id']}>{far['id']}|lora"
        more = {"a": host["name"], "b": far["name"], "kind": "lora", "missing": []}
        more |= {"deaf": None, "both": False, "dbm": None, "age": None}
        said = far["lora"]
        if said is None:
            return self._step(key, UNKNOWN, 0.0, now, more)
        if not said["fitted"]:
            return None
        if said["age"] is None and (said["up"] is None or said["up"] < LORA_S):
            return self._step(key, UNKNOWN, 0.0, now, {**more, "waiting": True})
        more = {**more, "age": said["age"]}
        good = said["age"] is not None and said["age"] <= LORA_S
        return self._step(key, OK if good else LOST, far["stamp"], now, more)

    def _cable(
        self, a: dict[str, Any], b: dict[str, Any], now: float
    ) -> dict[str, Any] | None:
        """Judge the link to a node when neither has a radio for the mesh.

        Then only a cable joins them (ftx_setup.py), and the other node's own file
        came over it. That says nothing when a radio could have carried it.
        """
        key = "|".join((*sorted((a["id"], b["id"])), "cable"))
        if b["radios"] is None and key not in self.state:
            return None
        more = {"a": a["name"], "b": b["name"], "kind": "cable", "missing": []}
        more |= {"deaf": None, "both": True, "dbm": None, "age": None}
        state = LOST if b["radios"] is None else OK
        return self._step(key, state, a["stamp"], now, more)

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
                if kind in kinds:
                    out.append(self._mesh(a, b, kind, now, len(far) > 1))
            if a["own"] and not (kinds or a["radios"] or b["radios"]):
                if link := self._cable(a, b, now):
                    out.append(link)
            if a["own"] and (link := self._lora(a, b, now)):
                out.append(link)
        return out
