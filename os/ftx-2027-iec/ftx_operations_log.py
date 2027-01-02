"""The log of an exercise: what changed, and who wrote to whom (B-116).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). Program Owner, 2027-01-01: "I
want a log of important things over the mesh". ftx_operations.py hands each summary
over; this compares it with the one before and keeps the difference, a line of JSON
each. Emergencies, people who join or go quiet, MULEs and links that come and go,
then pins and messages: who sent them to whom, never the text.

It lives on the host that made it, root's, and is deleted with the exercise record
(ftx_teardown.py). It says when it began, and where it may have a hole.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import ftx_operations_words as words

LOG = Path("/var/lib/fml-ftx/operations/log.jsonl")
READER = "ftx-setup"
#: About 20,000 lines. Then the older half goes.
MOST_BYTES = 2_000_000
#: Lines shown at once.
SHOWN = 300
#: More new ones in one pass are a copy being restored, not people writing.
MOST_SENT = 200

KINDS = {
    "emergency": "Emergencies",
    "people": "People",
    "mules": "Mules and links",
    "sent": "Pins and messages",
    "log": "This log",
}

#: What was sent since a message of the TAK database. {after} is an int.
CHAT_SQL = """
SELECT g.cot_id AS id, g.sender_uid, g.chatroom_id AS room, r.name
  FROM geochat g LEFT JOIN chatrooms r ON r.id = g.chatroom_id
 WHERE g.cot_id > {after} ORDER BY g.cot_id LIMIT {most}
"""
PINS_SQL = """
SELECT m.cot_id AS id, c.sender_uid, m.callsign AS name
  FROM markers m JOIN cot c ON c.id = m.cot_id
 WHERE m.cot_id > {after} ORDER BY m.cot_id LIMIT {most}
"""
EVERYONE = "All Chat Rooms"

Event = dict[str, Any]


def _name(e: dict[str, Any]) -> str:
    return str(e["callsign"] or "Someone whose name is not known")


def _emergencies(old: dict[str, Any], new: dict[str, Any]) -> list[Event]:
    was = {e["uid"]: e for e in old["emergencies"]}
    now = {e["uid"]: e for e in new["emergencies"]}
    said = [f"{_name(e)} raised an emergency" for u, e in now.items() if u not in was]
    said += [f"{_name(e)}'s emergency ended" for u, e in was.items() if u not in now]
    return [{"kind": "emergency", "text": t} for t in said]


def _people(old: dict[str, Any], new: dict[str, Any]) -> list[Event]:
    before = {p["uid"]: p for p in old["people"] if not p["never"]}
    hushed = {p["uid"] for p in words.quiet(old)}
    still = {p["uid"] for p in words.quiet(new)}
    said = []
    for p in new["people"]:
        uid, name = p["uid"], p["callsign"]
        if p["never"]:
            continue
        if uid not in before:
            if p["age"] is not None and p["age"] < words.QUIET_S:
                said.append(f"{name} was heard for the first time")
        elif uid in still and uid not in hushed:
            said.append(f"{name} went quiet: not heard for {words.ago(p['age'])}")
        elif uid in hushed and uid not in still and (p["age"] or 0) < words.QUIET_S:
            said.append(f"{name} was heard again")
        if uid in before and p["blocked"] != before[uid]["blocked"]:
            said.append(f"{name} was {'blocked' if p['blocked'] else 'let in again'}")
    return [{"kind": "people", "text": t} for t in said]


def _mules(old: dict[str, Any], new: dict[str, Any]) -> list[Event]:
    was = {m["id"]: m["here"] for m in old["mules"]}
    said = []
    for m in new["mules"]:
        if was.get(m["id"]) is False and m["here"]:
            said.append(f"{m['name']} can be reached again")
        elif was.get(m["id"]) and not m["here"]:
            said.append(f"{m['name']} can't be reached by Wi-Fi or HaLow")
    links = {(x["a"], x["b"], x["kind"]): x["state"] for x in old["links"]}
    for x in new["links"]:
        before = links.get((x["a"], x["b"], x["kind"]))
        what = f"{words.RADIOS[x['kind']]} from {x['a']} to {x['b']}"
        if before == x["state"] or before is None:
            continue
        if x["state"] in ("lost", "one-way"):
            said.append(f"{what}: {'lost' if x['state'] == 'lost' else 'one way only'}")
        elif x["state"] == "ok" and before in ("lost", "one-way"):
            said.append(f"{what}: back")
    return [{"kind": "mules", "text": t} for t in said]


def changes(
    old: dict[str, Any], new: dict[str, Any], known: dict[str, Any] | None
) -> list[Event]:
    """Return what happened between two summaries of one run.

    ``known`` is the last one that had the TAK data, None if none had. People and
    emergencies are compared with that, so that a hole is not written down as
    everyone leaving, or as everyone going quiet when it ends.
    """
    found: list[Event] = []
    if new["database"] and known:
        found += _emergencies(known, new) + _people(known, new)
    found += _mules(old, new)
    if old["database"] != new["database"]:
        text = (
            "TAK data can be read again. What happened since it stopped may be missing"
            if new["database"]
            else "TAK data can't be read: people, emergencies and messages aren't logged"
        )
        found.append({"kind": "log", "text": text})
    return found


def sent(
    chats: list[dict[str, Any]], pins: list[dict[str, Any]], names: dict[str, str]
) -> list[Event]:
    """Say who sent pins and messages to whom. The text is not read at all."""

    def who(uid: str) -> str:
        return names.get(uid) or "Someone not on the list"

    found = []
    for c in chats:
        if c["room"] == EVERYONE:
            to = "everyone"
        else:
            to = names.get(c["room"]) or c["name"] or "someone not on the list"
        found.append((c["id"], f"{who(c['sender_uid'])} wrote to {to}"))
    for p in pins:
        name = f'"{p["name"]}"' if p["name"] else "without a name"
        found.append((p["id"], f"{who(p['sender_uid'])} sent a pin {name}"))
    return [{"kind": "sent", "text": t} for _id, t in sorted(found)]


class Log:
    """Appends to the log, and says when it began."""

    def __init__(self, path: Path = LOG) -> None:
        """Keep the path; nothing is written until the first summary."""
        self.path = path
        self.last: dict[str, Any] | None = None
        self.known: dict[str, Any] | None = None

    def begin(self, now: float, node: str) -> None:
        """Say that it begins, or that it may have a hole."""
        earlier = read(self.path, 1)
        text = f"The log on {node} begins. Earlier events are not in it"
        if earlier:
            at = words.clock_time(earlier[0]["at"])
            text = (
                f"{node} started again. Anything after {at} and before now may be "
                "missing"
            )
        self.add(now, [{"kind": "log", "text": text}])

    def follow(self, summary: dict[str, Any], more: list[Event]) -> None:
        """Write down what changed since the last summary, and what was sent."""
        now = summary["at"]
        aged = words.aged(summary, summary["mono"])
        if self.last is None:
            self.begin(now, summary["node"])
            found = [
                {"kind": "emergency", "text": f"{_name(e)}'s emergency is active"}
                for e in words.emergencies(aged)[0]
            ]
        else:
            found = changes(self.last, aged, self.known)
        self.last = aged
        self.known = aged if aged["database"] else self.known
        self.add(now, [*found, *more])

    def add(self, now: float, events: list[Event]) -> None:
        """Append these."""
        if not events:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and self.path.stat().st_size > MOST_BYTES:
            self.shorten()
        text = "".join(json.dumps({"at": int(now), **e}) + "\n" for e in events)
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o640)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(text)
        shutil.chown(self.path, group=READER)

    def shorten(self) -> None:
        """Keep the newer half."""
        lines = self.path.read_text("utf-8").splitlines(keepends=True)
        tmp = self.path.with_suffix(".new")
        tmp.write_text("".join(lines[len(lines) // 2 :]), "utf-8")
        tmp.chmod(0o640)
        tmp.replace(self.path)


def read(path: Path = LOG, most: int = SHOWN, kind: str = "") -> list[Event]:
    """Return the newest events, newest first. A torn last line is left out."""
    try:
        lines = path.read_text("utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    found: list[Event] = []
    for line in reversed(lines):
        try:
            e = json.loads(line)
            ok = isinstance(e["at"], int) and isinstance(e["text"], str)
        except (ValueError, KeyError, TypeError):
            continue
        if ok and (not kind or e.get("kind") == kind):
            found.append(e)
        if len(found) == most:
            break
    return found
