#!/usr/bin/env python3
"""Say what an operations summary means, in words (FTX 2027, B-116).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). ftx_operations.py measures;
this turns a summary into the sentences on the Operations page. It reads no file and
no clock, so every sentence can be tested against the failure it describes.

It never says that everyone is accounted for: no list of expected people exists
(Program Owner, 2027-01-01).
"""

from __future__ import annotations

import time
from typing import Any

#: Nothing heard for longer than this, by any route, is quiet. Plan, 2027-01-01.
QUIET_S = 600.0
#: A summary comes every 10 s; one older than this is not the present.
STALE_S = 45.0
#: An emergency nobody canceled for a day is listed apart, not as one of today's.
OLD_ALERT_S = 24 * 3600.0
#: Someone silent this long is counted, not listed as quiet: most left the exercise.
GONE_S = 24 * 3600.0
#: After a takeover, what came after the copy may be missing. Said for this long.
TAKEOVER_S = 12 * 3600.0
#: With one of these failed on the host, a new message may not be kept at all.
RECORDING = ("Storage", "TAK messages being recorded", "TAK server process")
#: What to do about a failed check whose name does not say it.
ADVICE = {
    "Storage": "its storage is nearly full. Delete nothing; ask support",
    "TAK messages being recorded": "new messages are not being kept. Use voice radio",
    "TAK server process": "its TAK server stopped. Use voice radio",
    "Clock confirmed": "its clock is not confirmed. Set it on the setup page",
}
RADIOS = {"wifi": "Wi-Fi", "halow": "HaLow", "lora": "LoRa", "cable": "Cable"}
#: What a good link of each kind carries. Hearing a neighbor does not prove it does.
CARRIES = {
    "wifi": "a good one carries video",
    "halow": "a good one carries messages and positions, not video",
}
NO_EMERGENCY = "No emergency received. Someone out of range may not get through."
CLEAR = "Nothing needs you."

Rows = list[dict[str, Any]]


def ago(seconds: float | None) -> str:
    """Write an age: "38 min", "2 h 5 min", "3 days"."""
    if seconds is None or seconds == float("inf"):
        return "unknown"
    minutes = int(seconds // 60)
    if minutes < 1:
        return "less than 1 min"
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    if hours < 48:
        return f"{hours} h {rest} min" if rest else f"{hours} h"
    return f"{hours // 24} days"


def aged(summary: dict[str, Any], mono: float) -> dict[str, Any]:
    """Return the summary as it is now: every age has grown since it was written."""
    late = mono - float(summary["mono"])
    # A summary from before this boot has a later clock: as old as can be.
    late = late if late >= 0 else float("inf")

    def grow(rows: Rows) -> Rows:
        return [
            {
                k: v + late
                if (k == "for" or k.endswith("age")) and v is not None
                else v
                for k, v in row.items()
            }
            for row in rows
        ]

    lists = ("people", "emergencies", "mules", "links")
    grown = {k: grow(summary[k]) for k in lists}
    # An emergency is also a sign of life: its sender was heard then.
    for e in grown["emergencies"]:
        uid = who(e, grown["people"])
        grown["people"] = [
            {**p, "age": min(e["latest_age"], p["age"] or e["latest_age"])}
            if p["uid"] == uid and e["latest_age"] is not None
            else p
            for p in grown["people"]
        ]
    return {**summary, **grown, "late": late}


def stale(s: dict[str, Any]) -> bool:
    """Whether what is shown is no longer the present."""
    return bool(s["late"] > STALE_S)


def quiet(s: dict[str, Any]) -> Rows:
    """Return who has not been heard for too long, longest first.

    A browser that is closed is not a person in the field, and someone blocked is
    meant to be silent. Not knowing when someone was heard counts as quiet. When the
    TAK data cannot be read nobody is called quiet: not hearing is then our fault.
    """
    if not s["database"]:
        return []
    found = [
        p
        for p in s["people"]
        if not p["web"]
        and not p["blocked"]
        and not p["never"]
        and (p["age"] is None or QUIET_S < p["age"] <= GONE_S)
    ]
    return sorted(
        found, key=lambda p: -(float("inf") if p["age"] is None else p["age"])
    )


def emergencies(s: dict[str, Any]) -> tuple[Rows, Rows]:
    """Return today's emergencies, and those nobody canceled for over a day."""
    new = [e for e in s["emergencies"] if (e["latest_age"] or 0) < OLD_ALERT_S]
    return new, [e for e in s["emergencies"] if e not in new]


def who(e: dict[str, Any], people: Rows) -> str | None:
    """Return the identity of the person who raised an emergency, if known.

    The alert's own id starts with that of the app that raised it. One that came by
    LoRa may not, so its callsign is compared last.
    """
    for p in people:
        if p["uid"] == e["sender"] or e["uid"].startswith(p["uid"]):
            return str(p["uid"])
    same = [
        p["uid"] for p in people if e["callsign"] and p["callsign"] == e["callsign"]
    ]
    return str(same[0]) if len(same) == 1 else None


def emergency_place(
    e: dict[str, Any], people: Rows
) -> tuple[list[float] | None, float | None]:
    """Return the newest place known for an emergency, and its age."""
    uid = who(e, people)
    person = next((p for p in people if p["uid"] == uid and p["point"]), None)
    at, age = e["point"], e["latest_age"] if e["point"] else None
    if person and (age is None or (person["point_age"] or 0) < age):
        return person["point"], person["point_age"]
    return at, age


def quiet_line(people: Rows) -> str:
    """Say who is quiet, longest first, and what to do."""
    count = "1 person" if len(people) == 1 else f"{len(people)} people"
    named = ", ".join(f"{p['callsign']} {ago(p['age'])}" for p in people[:3])
    more = f" and {len(people) - 3} more" if len(people) > 3 else ""
    them = people[0]["callsign"] if len(people) == 1 else "them"
    return f"{count} quiet: {named}{more}. Call {them} by voice radio."


def emergency_line(e: dict[str, Any], s: dict[str, Any]) -> str:
    """Say who raised it, since when, and what to do.

    The TAK apps call one kind "911 Alert", and it reaches nobody but this exercise.
    """
    name = e["callsign"] or "Someone whose name is not known"
    call = f"Call {e['callsign'] or 'everyone'} by voice radio now."
    if unsure(s):
        return (
            f"{name}: emergency, not canceled when last seen at {last_read(s)}. "
            f"{call} Other emergencies since {last_read(s)}: unknown."
        )
    if not s["recording"]:
        return (
            f"{name} raised an emergency {ago(e['raised_age'])} ago. No cancel "
            f"recorded, but new messages may not be kept. This did not call 911. {call}"
        )
    return (
        f"{name} raised an emergency {ago(e['raised_age'])} ago. Not canceled. "
        f"This did not call 911. {call}"
    )


def _stops_record(f: dict[str, Any], s: dict[str, Any]) -> bool:
    """Whether a failed check on this node may keep new messages from being kept."""
    return f["mule"] == s["node"] and f["label"] in RECORDING


def _fault_line(f: dict[str, Any]) -> str:
    """Say which check failed, or what to do when that is known."""
    if advice := ADVICE.get(f["label"]):
        return f"{f['mule']}: {advice}."
    note = f" ({f['note']})" if f["note"] else ""
    return f'{f["mule"]}: failed check "{f["label"]}"{note}.'


def nowhere_line(e: dict[str, Any], s: dict[str, Any]) -> str:
    """Say what is known of where someone is who sent no position."""
    uid = who(e, s["people"])
    p = next((p for p in s["people"] if p["uid"] == uid), None)
    if p and p["wifi"]:
        return f"Position unknown. On the Wi-Fi of {p['wifi']}: start looking there."
    if p and p["was_on"]:
        return (
            f"Position unknown. Last on the Wi-Fi of {p['was_on']}: start looking "
            "there."
        )
    return "Position unknown. Ask by voice radio who saw them last."


def clock_time(at: float) -> str:
    """Return a time of day, with the day when it is not today."""
    then, today = time.localtime(at), time.localtime()
    day = "" if then[:3] == today[:3] else time.strftime("%b %d ", then)
    return day + time.strftime("%H:%M", then)


def last_read(s: dict[str, Any]) -> str:
    """Return the time of day the TAK data was last read."""
    if s["database_age"] is None:
        return "an unknown time"
    return time.strftime("%H:%M", time.localtime(s["at"] - s["database_age"]))


def heard_on(name: str, s: dict[str, Any]) -> list[str]:
    """Return the radios on which a node is heard now."""
    return [
        RADIOS[x["kind"]]
        for x in s["links"]
        if name in (x["a"], x["b"])
        and x["kind"] in ("wifi", "halow")
        and x["state"] in ("ok", "one-way")
    ]


def away_line(m: dict[str, Any], s: dict[str, Any]) -> str:
    """Say what is known of a node whose readings do not arrive."""
    how = "" if m["age"] is None else f" Last reached {ago(m['age'])} ago."
    if radios := heard_on(m["name"], s):
        return (
            f"{m['name']} is heard on {' and '.join(radios)}, but its readings "
            f"stopped.{how} Its programs may have failed. Check {m['name']}."
        )
    if any(x["kind"] == "cable" and m["name"] in (x["a"], x["b"]) for x in s["links"]):
        return (
            f"{m['name']} can't be reached by cable.{how} It may be off, or the cable "
            "may be out. Check both ends."
        )
    return (
        f"{m['name']} can't be reached by Wi-Fi or HaLow.{how} It may be off, or out "
        "of range and still on LoRa. Check both mules."
    )


def link_line(link: dict[str, Any], is_stale: bool = False) -> str:
    """Say what one link does, and its cause only when it is known."""
    radio = RADIOS[link["kind"]]
    a, b, state = link["a"], link["b"], link["state"]
    if is_stale:  # what it did then says nothing about now
        state = "unknown"
    if link["kind"] == "lora":
        return _lora_line(link, state)
    if state == "one-way":
        other = a if link["deaf"] == b else b
        return (
            f"{radio} works one way only: {link['deaf']} does not hear {other}. "
            "Check both mules."
        )
    if state == "none":
        return f"{a} and {b} have not heard each other on {radio} since {a} started."
    if state == "lost":
        first = (
            f"{radio} link lost for {ago(link['for'])}."
            if link["ever"]
            else f"{radio} link down. Not heard since {a} started."
        )
        if link["missing"]:
            who_ = " and ".join(link["missing"])
            return f"{first} The {radio} radio on {who_} is missing."
        return f"{first} Check both mules."
    if state != "ok":
        return f"{radio} link: unknown."
    signal = "" if link["dbm"] is None else f", {link['dbm']} dBm"
    if link["kind"] == "cable":
        return "Cable link up. It carries everything, video too."
    if not link["both"]:
        return f"{radio}: one way heard{signal}. The other way is not known."
    return f"{radio} link up{signal}. Speed not measured; {CARRIES[link['kind']]}."


def _lora_line(link: dict[str, Any], state: str) -> str:
    """Say what is known of LoRa: only whether the far node hears the host."""
    a, b = link["a"], link["b"]
    if state == "ok":
        return f"LoRa: {b} hears {a}. The other way is not known."
    if state == "lost":
        when = (
            f"since {b} started" if link["age"] is None else f"for {ago(link['age'])}"
        )
        return (
            f"LoRa: {b} has not heard {a} {when}. {b} may not be able to take over, "
            "and may miss emergencies sent by LoRa. Check both mules."
        )
    if link.get("waiting"):
        return f"LoRa: unknown. {b} is waiting for its first message from {a}."
    return f"LoRa between {a} and {b}: unknown."


def needs(s: dict[str, Any]) -> list[str]:
    """Return what needs the administrator, most urgent first; emergencies apart.

    Nothing when the page is old: old_line() is then the one thing to act on.
    """
    if stale(s):
        return []
    found = []
    # If nothing is recorded everyone will soon look quiet: say the reason first.
    causes = [f for f in s["faults"] if not s["recording"] and _stops_record(f, s)]
    found += [_fault_line(f) for f in causes]
    people = quiet(s)
    timed = [p for p in people if p["age"] is not None]
    if timed:
        doubt = "" if s["recording"] else " Last-heard times may be wrong."
        found.append(quiet_line(timed) + doubt)
    found += [
        f"{p['callsign']}: time last heard is unknown. Check by voice radio."
        for p in people
        if p["age"] is None
    ]
    found += [away_line(m, s) for m in s["mules"] if not m["here"]]
    away = {m["name"] for m in s["mules"] if not m["here"]}
    found += [
        f"{x['a']} to {x['b']}: {link_line(x)}"
        for x in s["links"]
        # A node that is away has lost every link: that is said once, above.
        if x["state"] in ("lost", "one-way")
        and not (away & {x["a"], x["b"]} and not x["missing"])
    ]
    found += [_fault_line(f) for f in s["faults"] if f not in causes]
    return found


def not_known(s: dict[str, Any]) -> list[str]:
    """Return what could not be read: with any of it, nothing is called clear."""
    found = [] if s["database"] else ["People and emergencies: the TAK data"]
    if not s["listed"]:
        found.append("The list of mules")
    found += [
        f"{x['a']} to {x['b']}: {RADIOS[x['kind']]} link"
        for x in s["links"]
        # Heard by one end, with the other end's reading missing: half known.
        if x["state"] == "unknown" or (x["state"] == "ok" and not x["both"])
        if x["kind"] != "lora" or x["state"] == "unknown"
    ]
    return found + list(s["unknown"])


def unsure(s: dict[str, Any]) -> bool:
    """Whether the emergencies shown are only the last ones known."""
    return stale(s) or not s["database"]


def old_line(s: dict[str, Any]) -> str:
    """Say how old what is shown is."""
    if s["late"] == float("inf"):
        return "Nothing has been read since this mule started."
    return f"This page is {ago(s['late'])} old."


def untracked(s: dict[str, Any]) -> str:
    """Say who is not checked for silence, or ""."""
    blocked = sum(1 for p in s["people"] if p["blocked"])
    web = sum(1 for p in s["people"] if p["web"] and not p["blocked"])
    kinds = [f"{blocked} blocked"] if blocked else []
    kinds += [f"{web} in the browser only"] if web else []
    others = [p for p in s["people"] if not p["blocked"] and not p["web"]]
    never = sum(1 for p in others if p["never"])
    gone = sum(1 for p in others if p["age"] is not None and p["age"] > GONE_S)
    kinds += [f"{gone} not heard for over a day"] if gone else []
    kinds += [f"{never} never heard"] if never else []
    return f"Not checked for silence: {', '.join(kinds)}." if kinds else ""


def headline(s: dict[str, Any]) -> str:
    """Return the one line at the top: CLEAR only when all of it was read and good."""
    active, left = emergencies(s)
    if active:
        names = ", ".join(e["callsign"] or "name not known" for e in active)
        if stale(s):
            return f"Emergency: {names}, when last seen. {old_line(s)}"
        if not s["database"]:
            return (
                f"Emergency: {names}. People and new emergencies: unknown since "
                f"{last_read(s)}."
            )
        if not s["recording"]:
            return f"Emergency: {names}. New messages may not be kept."
        return f"Emergency: {names}"
    if stale(s):
        return f"{old_line(s)} Use voice radio until it is current."
    if not s["database"]:
        return (
            f"People and emergencies: unknown since {last_read(s)}. "
            "Use voice radio and the paper roster."
        )
    if needs(s):
        return needs(s)[0]
    if not_known(s):
        return "Some of this could not be read. See what is unknown."
    if left:
        return "An old emergency was never canceled. Check it below."
    if untracked(s) or after_takeover(s):
        return f"No alerts. {after_takeover(s)} {untracked(s)}".replace(
            "  ", " "
        ).strip()
    return CLEAR


def after_takeover(s: dict[str, Any]) -> str:
    """Say what may be missing since this node took over from a copy, or ""."""
    age = s["takeover_age"]
    if age is None or age > TAKEOVER_S:
        return ""
    at = time.strftime("%H:%M", time.localtime(s["at"] - age))
    return (
        f"{s['node']} took over at {at} from a copy. What was sent in the minutes "
        "before that may be missing."
    )


def no_emergency_line(s: dict[str, Any]) -> str:
    """Say that none was received, only when that was read just now."""
    if unsure(s):
        return f"Emergencies: unknown since {last_read(s)}. Use voice radio."
    if not s["recording"]:
        return "New emergencies may not be recorded. Use voice radio."
    said = NO_EMERGENCY
    deaf = [x["b"] for x in s["links"] if x["kind"] == "lora" and x["state"] == "lost"]
    away = [m["name"] for m in s["mules"] if not m["here"]]
    if cut := list(dict.fromkeys([*away, *deaf])):
        said = (
            f"No emergency received here. One from near {' or '.join(cut)} may not "
            "arrive. Check the people there by voice radio."
        )
    if left := emergencies(s)[1]:
        named = ", ".join(
            f"{e['callsign'] or 'name not known'}, {ago(e['latest_age'])} ago"
            for e in left
        )
        said = said.replace("No emergency", "No new emergency", 1)
        said += f" Never canceled: {named}. Ask by voice radio whether it is over."
    return f"{said} {after_takeover(s)}".strip()
