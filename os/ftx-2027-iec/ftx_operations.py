#!/usr/bin/env python3
"""Put who, where and what still works in one summary for the Operations page (B-116).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). Runs as root on the TAK host
(units/ftx-operations.service) and writes SUMMARY every EVERY_S, however many
administrators look. ftx_setup.py reads that file; nothing here is given to phones.

Three rules hold everywhere in it:

- An age is counted here or by the node that heard, never from two clocks.
- What was not read is "unknown". It is never "ok".
- It reads only: the TAK database in a read-only session, and the radios.

ftx_operations_words.py says what the summary means, in words.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

import ftx_operations_links
import ftx_operations_log as logbook
import ftx_operations_words as words
import ftx_radios
import ftx_status
import ftx_where

NODE = Path("/etc/fml-ftx/node.json")
VERSION = Path("/opt/fml-ftx/repo/COMMIT")
STATUS = Path("/var/lib/fml-ftx/www/status.json")
#: LoRa gateway: the people heard on LoRa, and where the nodes are.
HEARD = Path("/var/lib/fml-ftx/gw/heard.json")
PLACES = Path("/var/lib/fml-ftx/gw/places.json")
#: Places an administrator set by hand (ftx_setup.py).
BY_HAND = Path("/var/lib/fml-ftx/setup/mule-places.json")
SUMMARY = Path("/run/fml-ftx/operations.json")
READER = "ftx-setup"

EVERY_S = 10.0
#: The other nodes write their files every 30 s.
PEERS_EVERY_S = 30.0
#: A clock that moved by more than this was set: what it timed moves along.
CLOCK_JUMP_S = 5.0
#: The most rows read at once; the rest come in the next passes.
MOST_ROWS = 5000
QUERY_TIMEOUT_S = 15
#: Printed between the answers of one query(): no row of JSON looks like it.
NEXT = "--next--"

#: The nodes' own TAK clients and markers: not people.
OURS = ("fml-ftx-gw-", "fml-bench-", "fml-mule-")
WEB = "fml-web-"
ALERT = "b-a-o-"
ALERT_OVER = "b-a-o-can"
#: Left in a position the LoRa gateway repeats (fml-lora-gw.py GW_PLATFORM). It
#: carries the time the position was heard, so arriving again is not being heard.
REPEATED = 'platform="FML-LORA-GW"'

DEVICES_SQL = """
SELECT e.uid, e.callsign, u.username, u.active
  FROM euds e LEFT JOIN "user" u ON u.id = e.user_id
"""
#: Each device's newest own position. ftx_cot_uid makes this one step per device.
LAST_SQL = """
SELECT c.id, c.uid, c.sender_uid, c.type, c.xml
  FROM euds e CROSS JOIN LATERAL (
       SELECT id, uid, sender_uid, type, xml FROM cot
        WHERE uid = e.uid AND type LIKE 'a-%' ORDER BY id DESC LIMIT 1) c
"""
ALERTS_SQL = """
SELECT * FROM (SELECT id, uid, sender_uid, type, xml FROM cot
                WHERE type LIKE 'b-a-o-%' ORDER BY id DESC LIMIT 1000) c
 ORDER BY id
"""
TOP_SQL = "SELECT COALESCE(max(id), 0) AS id FROM cot"
#: A t- message is the app or the server itself, not its user.
SINCE_SQL = """
SELECT id, uid, sender_uid, type,
       CASE WHEN type LIKE 'a-%' THEN xml ELSE '' END AS xml
  FROM cot WHERE id > {after} AND type NOT LIKE 't-%' ORDER BY id LIMIT {most}
"""


def query(*sql: str) -> list[list[dict[str, Any]]]:
    """Run read-only queries on the TAK database in one go; return each one's rows.

    With setpriv, not runuser: that opens a login session, three lines in the log
    each time, which at every pass would fill it.
    """
    asked: list[str] = []
    for one in sql:
        text = f"SELECT row_to_json(t) FROM ({' '.join(one.split())}) t"  # noqa: S608
        asked += ["-c", text, "-c", f"\\echo {NEXT}"]
    done = subprocess.run(  # noqa: S603 - fixed queries; the one value is an int
        [
            *("/usr/bin/setpriv", "--reuid=postgres", "--regid=postgres"),
            *("--init-groups", "/usr/bin/psql", "-d", "ots"),
            *("-qAt", "-v", "ON_ERROR_STOP=1"),
            *("-c", "SET default_transaction_read_only = on", *asked),
        ],
        check=True,
        capture_output=True,
        text=True,
        cwd="/",
        timeout=QUERY_TIMEOUT_S,
    )
    parts = done.stdout.split(NEXT + "\n")[:-1]
    return [[json.loads(x) for x in part.splitlines() if x] for part in parts]


def event(xml: str) -> ET.Element | None:
    """Parse one stored TAK message."""
    try:
        return ET.fromstring(xml)  # noqa: S314 - stored by our own TAK server
    except ET.ParseError:
        return None


def said_at(ev: ET.Element) -> float | None:
    """Return the message's own time, in epoch seconds."""
    try:
        return datetime.fromisoformat(ev.get("time", "")).timestamp()
    except (ValueError, OverflowError):
        return None


def point_of(ev: ET.Element) -> list[float] | None:
    """Return [latitude, longitude]; None when the sender did not know."""
    at = ev.find("point")
    if at is None:
        return None
    try:
        lat, lon = float(at.get("lat", "nan")), float(at.get("lon", "nan"))
    except ValueError:
        return None
    # A phone that does not know where it is sends 0, 0.
    if not (abs(lat) <= 90 and abs(lon) <= 180) or (lat, lon) == (0.0, 0.0):
        return None
    return [lat, lon]


def alert_name(ev: ET.Element) -> str:
    """Return who raised it, as test/bench/tak_alerts.py person() reads it."""
    raised = ev.find("detail/emergency")
    if raised is not None and (raised.text or "").strip():
        return (raised.text or "").strip()
    contact = ev.find("detail/contact")
    name = contact.get("callsign", "") if contact is not None else ""
    return name.removesuffix("-Alert").split(".", 1)[0].strip()


class Alerts:
    """The emergencies, each followed by its own id until that one is canceled.

    OpenTAKServer's own "canceled" marks the sender's newest emergency, whichever
    was meant. So this reads the messages themselves.
    """

    def __init__(self) -> None:
        """Start with none."""
        #: When each new message arrived here, by message number.
        self.arrived: dict[int, float] = {}
        self.first = True

    def shift(self, by: float) -> None:
        """Move the times counted here along with a clock that was set."""
        self.arrived = {n: t if t < 0 else t + by for n, t in self.arrived.items()}

    def active(self, rows: Iterable[dict[str, Any]], now: float) -> list[dict]:
        """Return the emergencies not canceled, newest first."""
        known: dict[str, dict[str, Any]] = {}
        ids = set()
        for row in rows:
            number = int(row["id"])
            ids.add(number)
            if number not in self.arrived:
                self.arrived[number] = -1.0 if self.first else now
            ev = event(row["xml"])
            if ev is None:
                continue
            raised = ev.find("detail/emergency")
            over = row["type"] == ALERT_OVER or (
                raised is not None and raised.get("cancel", "").lower() == "true"
            )
            when = said_at(ev)
            uid = str(row["uid"] or ev.get("uid"))
            old = known.get(uid)
            if over:
                known[uid] = {"over": True, "when": when}
                continue
            # The raise it ended, relayed again late: iTAK 2.12.3 ends an alert with
            # the time it was raised at, so equal counts as ended too.
            if old and old["over"] and when and old["when"] and when <= old["when"]:
                continue
            # Heard live, it is timed here. From before this started, by its sender.
            at = self.arrived[number]
            at = min(when or now, now) if at < 0 else at
            again = old is not None and not old["over"]
            known[uid] = {
                "over": False,
                "when": when,
                "uid": uid,
                "sender": str(row["sender_uid"] or ""),
                "callsign": alert_name(ev),
                "kind": raised.get("type", "") if raised is not None else "",
                "point": point_of(ev) or (old["point"] if again and old else None),
                "raised": old["raised"] if again and old else at,
                "latest": at,
            }
        self.arrived = {n: t for n, t in self.arrived.items() if n in ids}
        self.first = False
        live = [a for a in known.values() if not a["over"]]
        return sorted(live, key=lambda a: -a["raised"])


class People:
    """Who was heard, when and where, by any route."""

    def __init__(self, ask: Callable[..., list[list[dict[str, Any]]]] = query) -> None:
        """Start with nobody: the first read takes each device's last position."""
        self.ask = ask
        self.top: int | None = None
        #: Whether the last read found another database than the one before.
        self.replaced = False
        #: By device: when it was heard, its message's own time, its last place.
        self.known: dict[str, dict[str, Any]] = {}

    def _position(self, row: dict[str, Any], now: float, live: bool) -> None:
        ev = event(row["xml"])
        if ev is None:
            return
        when, place = said_at(ev), point_of(ev)
        old = self.known.get(row["uid"], {})
        # A later time than now is a phone whose clock is wrong: when it was heard
        # is then not known until it is heard again.
        said = when if when is not None and when <= now + 60 else None
        heard = now if live and REPEATED not in row["xml"] else said
        if heard is not None:
            heard = min(heard, now)
        was = old.get("heard")
        newest = max((t for t in (heard, was) if t is not None), default=None)
        # Timed by this node's clock, and so moved with it: see shift().
        mine = heard is not None and (live or REPEATED in row["xml"])
        new = {**old, "heard": newest}
        new["ours"] = mine if newest == heard else old.get("ours", False)
        if place and (heard or 0) >= (old.get("placed") or 0):
            new |= {"point": place, "placed": heard, "placed_ours": mine}
        self.known[row["uid"]] = new

    def shift(self, by: float) -> None:
        """Move the times counted here along with a clock that was set.

        Otherwise someone silent for an hour reads as just heard. A phone's own time
        for its message does not change with this node's clock.
        """

        def moved(p: dict[str, Any]) -> dict[str, Any]:
            new = dict(p)
            for key, ours in (("heard", "ours"), ("placed", "placed_ours")):
                if p.get(ours) and p.get(key) is not None:
                    new[key] = p[key] + by
            return new

        self.known = {uid: moved(p) for uid, p in self.known.items()}

    def read(self, now: float) -> list[dict[str, Any]]:
        """Read what is new; return every device with an account or a callsign."""
        devices, newest = self.ask(DEVICES_SQL, TOP_SQL)
        uids = {d["uid"] for d in devices}
        top = int(newest[0]["id"])
        self.replaced = self.top is not None and top < self.top
        if self.top is None or self.replaced:
            self.known = {}
            for row in self.ask(LAST_SQL)[0]:
                self._position(row, now, live=False)
            self.top = top
        else:
            sql = SINCE_SQL.format(after=int(self.top), most=MOST_ROWS)
            # Most passes have nothing new: then nothing more is asked.
            for row in self.ask(sql)[0] if top > self.top else []:
                self.top = max(self.top, int(row["id"]))
                if row["uid"] in uids:
                    self._position(row, now, live=True)
                elif row["sender_uid"] in uids:
                    # A chat or a pin: its sender is there, without a new place.
                    old = self.known.get(row["sender_uid"], {})
                    self.known[row["sender_uid"]] = {**old, "heard": now, "ours": True}
        return [
            {
                "uid": d["uid"],
                "callsign": d["callsign"] or d["username"] or d["uid"],
                "user": d["username"],
                "blocked": d["active"] is False,
                "web": d["uid"].startswith(WEB),
                # Known only as an account's device: no message of it is kept.
                "never": d["uid"] not in self.known,
                **{"heard": None, "point": None, "placed": None},
                **self.known.get(d["uid"], {}),
            }
            for d in devices
            if not d["uid"].startswith(OURS)
        ]


def load(path: Path) -> Any:  # noqa: ANN401
    """Return a JSON file's content, or None when it cannot be read."""
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def with_lora(people: list[dict[str, Any]], heard: Any) -> list[dict[str, Any]]:  # noqa: ANN401
    """Add who the LoRa gateway heard, and when."""
    times: dict[str, tuple[str, float]] = {}
    for row in heard if isinstance(heard, list) else []:
        try:
            uid, at = str(row["uid"]), float(row["last_heard"])
            times[uid] = (str(row["callsign"]), at)
        except (KeyError, TypeError, ValueError):
            continue
    out = []
    for p in people:
        _name, at = times.pop(p["uid"], ("", 0.0))
        newer = at > 0 and at >= (p["heard"] or 0)
        never = p["never"] and not at
        heard_at = at if newer else p["heard"]
        out.append({**p, "heard": heard_at, "lora": at or None, "never": never})
    for uid, (name, at) in times.items():
        if uid and not uid.startswith(OURS):
            blank = {"user": None, "blocked": False, "web": False, "never": False}
            where = {"point": None, "placed": None, "heard": at, "lora": at}
            out.append({"uid": uid, "callsign": name or uid, **blank, **where})
    return out


def still_here(
    people: list[dict[str, Any]], alerts: list[dict[str, Any]], now: float
) -> list[dict[str, Any]]:
    """Leave out a device whose account was deleted, once it is silent (BB-198).

    The TAK server keeps the device. It is no one to call, unless it is still heard,
    is known on LoRa, or raised an emergency.
    """
    raised = {a["sender"] for a in alerts}
    return [
        p
        for p in people
        if p["user"]
        or p["lora"]
        or p["uid"] in raised
        or (p["heard"] is not None and now - p["heard"] <= words.QUIET_S)
    ]


def on_wifi(phones: Any, mono: float) -> dict[str, str]:  # noqa: ANN401
    """Return which node's Wi-Fi each device is on now, by TAK identity."""
    try:
        if not 0 <= mono - float(phones["mono"]) < ftx_where.STALE_S:
            return {}
        return {str(u): str(n["node"]) for n in phones["nodes"] for u, _ in n["phones"]}
    except (KeyError, TypeError, ValueError):
        return {}


def places(auto: Any, hand: Any, now: float) -> dict[str, dict[str, Any]]:  # noqa: ANN401
    """Return where each node is, by box: as set by hand, else as its phones say."""
    found: dict[str, dict[str, Any]] = {}
    for how, source in (("phone", auto), ("hand", hand)):
        for box, place in source.items() if isinstance(source, dict) else ():
            try:
                lat, lon = (float(x) for x in place["point"][:2])
                age = max(0.0, now - float(place["at"]))
            except (KeyError, TypeError, ValueError):
                continue
            found[str(box)] = {"point": [lat, lon], "placed_age": age, "how": how}
    return found


def faults(status: Any, name: str) -> tuple[list[dict[str, str]], list[str]]:  # noqa: ANN401
    """Return one node's failed checks, and what it could not check."""
    bad, unknown = [], []
    rows = status.get("checks") if isinstance(status, dict) else None
    if not isinstance(rows, list):
        return [], [f"{name}: its own checks"]
    for row in rows:
        label = str(row.get("label", ""))[:100] if isinstance(row, dict) else ""
        # Links between nodes have a list of their own.
        if not label or label.startswith("Link to "):
            continue
        if row.get("state") == "bad":
            note = str(row.get("note", ""))[:300]
            bad.append({"mule": name, "label": label, "note": note})
        elif row.get("state") != "ok":
            unknown.append(f"{name}: {label}")
    return bad, unknown


class Collector:
    """Everything the summary is made from, kept between passes."""

    def __init__(self, summary: Path = SUMMARY) -> None:
        """Go on from the last summary, so a restart forgets no node."""
        self.summary = summary
        self.people, self.alerts = People(), Alerts()
        old = load(summary)
        self.links = ftx_operations_links.Links(old if isinstance(old, dict) else {})
        self.asked = float("-inf")
        self.listed = True
        self.status: dict[str, Any] = {}
        self.last_people: list[dict[str, Any]] | None = None
        self.last_alerts: list[dict[str, Any]] | None = None
        self.read_at: float | None = None
        #: The newest message of the TAK database in the log; None until read once.
        self.logged: int | None = None
        #: The node whose Wi-Fi each person was last seen on, since this started.
        self.was_on: dict[str, str] = {}
        #: Wall clock less the time since boot: changes only when the clock is set.
        self.offset: float | None = None

    def ask_nodes(self, node: dict[str, Any], mono: float) -> None:
        """Read the other nodes' own files, all at once."""
        peers = ftx_status.peers(node)
        # peers() gives an empty list for one it cannot read: that is not "no mules".
        self.listed = bool(peers) or not ftx_status.REGISTRY.exists()
        if not self.listed:
            self.listed = isinstance(
                (load(ftx_status.REGISTRY) or {}).get("nodes"), dict
            )
        addresses = [a for _n, a in peers if a != node["address"]]
        with ThreadPoolExecutor(max_workers=8) as pool:
            files = list(pool.map(ftx_where.fetch, addresses))
            states = list(
                pool.map(
                    lambda x: ftx_where.fetch_json(x[0], STATUS.name) if x[1] else None,
                    zip(addresses, files, strict=True),
                )
            )
        self.links.heard_from(
            [(n, a) for n, a in peers if a != node["address"]], files, mono
        )
        self.status = {
            f["id"]: got[0] if got else None
            for f, got in zip(files, states, strict=True)
            if f
        }

    def read_database(self, now: float, mono: float) -> bool:
        """Read people and emergencies; keep the last ones when that fails."""
        try:
            people = self.people.read(now)
            if self.people.replaced:  # a copy was restored: nothing in it is new
                self.alerts = Alerts()
            alerts = self.alerts.active(self.people.ask(ALERTS_SQL)[0], now)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError):
            return False
        self.last_alerts, self.last_people, self.read_at = alerts, people, mono
        return True

    def sent(self) -> list[dict[str, Any]]:
        """Return who sent pins and messages to whom since the last pass."""
        top = self.people.top
        if self.logged is None or top is None or top < self.logged:
            self.logged = top  # first pass, or a restored copy: none of it is new
            return []
        if top == self.logged:
            return []
        limits = {"after": int(self.logged), "most": logbook.MOST_SENT}
        try:
            chats, pins = self.people.ask(
                logbook.CHAT_SQL.format(**limits), logbook.PINS_SQL.format(**limits)
            )
        except (OSError, subprocess.SubprocessError, ValueError):
            return []  # asked again at the next pass
        self.logged = top
        names = {p["uid"]: p["callsign"] for p in self.last_people or []}
        ours = (*OURS, WEB)
        chats = [c for c in chats if not c["sender_uid"].startswith(OURS)]
        pins = [p for p in pins if not (p["sender_uid"] or "").startswith(ours)]
        return logbook.sent(chats, pins, names)

    def follow_clock(self, now: float, mono: float) -> None:
        """Move what this node timed when its clock is set."""
        offset = now - mono
        by = 0.0 if self.offset is None else offset - self.offset
        if abs(by) > CLOCK_JUMP_S:
            self.people.shift(by)
            self.alerts.shift(by)
        if self.offset is None or abs(by) > CLOCK_JUMP_S:
            self.offset = offset

    def summarize(self) -> dict[str, Any]:
        """Make one summary."""
        node = json.loads(NODE.read_text("utf-8"))
        now, mono = time.time(), time.monotonic()
        box = ftx_where.identity() or node["node"]
        if mono - self.asked >= PEERS_EVERY_S:
            self.asked = mono
            self.ask_nodes(node, mono)
        own = {
            "id": box,
            "node": node["node"],
            "radios": ftx_radios.measure(node),
            "lora": {"fitted": bool(node.get("lora")), "age": None},
        }
        self.follow_clock(now, mono)
        links = self.links.judge(own, mono, now)
        fresh = self.read_database(now, mono)
        people = with_lora(self.last_people or [], load(HEARD))
        wifi = on_wifi(load(ftx_where.PHONES), mono)
        self.was_on = {**self.was_on, **wifi}

        def age(at: float | None) -> float | None:
            return None if at is None else max(0.0, now - at)

        mules = self.links.mules(own, mono)
        where = places(load(PLACES), load(BY_HAND), now)
        own_status = load(STATUS)
        if not _recent(STATUS, now):
            own_status = None
        bad, unknown = faults(own_status, node["node"])
        for m in mules:
            if m["id"] in self.status and m["here"]:
                more, less = faults(self.status[m["id"]], m["name"])
                bad, unknown = bad + more, unknown + less
        alerts = self.last_alerts or []
        people = still_here(people, alerts, now)
        return {
            "mono": mono,
            "at": now,
            "node": node["node"],
            "id": box,
            "version": _first_line(VERSION)[:8],
            "clock": ftx_status.evaluate([("c", ftx_status.clock_confirmed())])[0][
                "state"
            ],
            "listed": self.listed,
            "database": fresh,
            "database_age": None if self.read_at is None else mono - self.read_at,
            "people": [
                {
                    "uid": p["uid"],
                    "callsign": p["callsign"],
                    "user": p["user"],
                    "blocked": p["blocked"],
                    "web": p["web"],
                    "never": p["never"],
                    "age": age(p["heard"]),
                    "lora_age": age(p["lora"]),
                    "point": p["point"],
                    "point_age": age(p["placed"]),
                    "wifi": wifi.get(p["uid"]),
                    "was_on": self.was_on.get(p["uid"]),
                }
                for p in people
            ],
            "emergencies": [
                {
                    "uid": a["uid"],
                    "sender": a["sender"],
                    "callsign": a["callsign"],
                    "kind": a["kind"],
                    "point": a["point"],
                    "raised_age": age(a["raised"]),
                    "latest_age": age(a["latest"]),
                }
                for a in alerts
            ],
            "mules": [
                {
                    **m,
                    "point": None,
                    "placed_age": None,
                    "how": None,
                    **where.get(m["id"], {}),
                }
                for m in mules
            ],
            "links": links,
            "recording": not any(
                f["mule"] == node["node"] and f["label"] in words.RECORDING for f in bad
            ),
            "takeover_age": took_over(now),
            "faults": bad,
            "unknown": unknown,
            "known": self.links.memory(),
        }


def took_over(now: float, path: Path = ftx_status.TAKEOVER) -> float | None:
    """Return how long ago this node took over as TAK host from a copy, if it did."""
    try:
        return max(0.0, now - path.stat().st_mtime)
    except OSError:
        return None


def _recent(path: Path, now: float) -> bool:
    try:
        return -60 < now - path.stat().st_mtime < ftx_where.STALE_S
    except OSError:
        return False


def _first_line(path: Path) -> str:
    try:
        got = re.match(r"[0-9a-f]{8,40}", path.read_text("utf-8"))
    except (OSError, UnicodeDecodeError):
        return ""
    return got[0] if got else ""


def write(summary: dict[str, Any], path: Path = SUMMARY) -> None:
    """Replace the summary. It holds positions: only the setup pages may read it."""
    import shutil

    tmp = path.with_suffix(".new")
    with os.fdopen(
        os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640), "w"
    ) as f:
        f.write(json.dumps(summary) + "\n")
    shutil.chown(tmp, group=READER)
    tmp.replace(path)


def main() -> int:
    """Write a summary every EVERY_S until stopped."""
    collector, log = Collector(), logbook.Log()
    while True:
        began = time.monotonic()
        summary = collector.summarize()
        write(summary)
        try:
            log.follow(summary, collector.sent())
        except OSError as e:  # a full disk stops the log, never the page
            print(f"operations: the log could not be written: {e}", flush=True)
        time.sleep(max(1.0, EVERY_S - (time.monotonic() - began)))


if __name__ == "__main__":
    raise SystemExit(main())
