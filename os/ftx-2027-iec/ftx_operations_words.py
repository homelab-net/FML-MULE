#!/usr/bin/env python3
"""Say what an operations summary means, in words (FTX 2027, B-116).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). ftx_operations.py measures;
this turns a summary into the sentences on the Operations page. It reads no file and
no clock, so every sentence can be tested against the failure it describes.

It never says that everyone is accounted for: no list of expected people exists
(Program Owner, 2027-01-01).
"""

from __future__ import annotations

from typing import Any

#: Nothing heard for longer than this, by any route, is quiet. Plan, 2027-01-01.
QUIET_S = 600.0
#: A summary comes every 10 s; one older than this is not the present.
STALE_S = 45.0
#: An emergency nobody canceled for a day is listed apart, not as one of today's.
OLD_ALERT_S = 24 * 3600.0
RADIOS = {"wifi": "Wi-Fi", "halow": "HaLow", "lora": "LoRa"}
CARRIES = {
    "wifi": "normally carries video",
    "halow": "normally carries messages and positions, not video",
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
    return {**summary, **{k: grow(summary[k]) for k in lists}, "late": late}


def stale(s: dict[str, Any]) -> bool:
    """Whether what is shown is no longer the present."""
    return bool(s["late"] > STALE_S)


def quiet(s: dict[str, Any]) -> Rows:
    """Return who has not been heard for too long, longest first.

    A browser that is closed is not a person in the field, and someone blocked is
    meant to be silent. Not knowing when someone was heard counts as quiet.
    """
    found = [
        p
        for p in s["people"]
        if not p["web"]
        and not p["blocked"]
        and (p["age"] is None or p["age"] > QUIET_S)
    ]
    return sorted(
        found, key=lambda p: -(float("inf") if p["age"] is None else p["age"])
    )


def emergencies(s: dict[str, Any]) -> tuple[Rows, Rows]:
    """Return today's emergencies, and those nobody canceled for over a day."""
    new = [e for e in s["emergencies"] if (e["latest_age"] or 0) < OLD_ALERT_S]
    return new, [e for e in s["emergencies"] if e not in new]


def quiet_line(people: Rows) -> str:
    """Say how many are quiet, who longest, and what to do."""
    first = people[0]
    what = "time not known" if first["age"] is None else ago(first["age"])
    if len(people) == 1:
        return f"{first['callsign']} is quiet: {what}. Call by voice radio."
    return (
        f"{len(people)} people quiet. Longest: {first['callsign']}, {what}. "
        "Call them by voice radio."
    )


def emergency_line(e: dict[str, Any], clock: str = "", is_stale: bool = False) -> str:
    """Say who raised it and since when; with the time when it is not the present."""
    who = e["callsign"] or "Unknown sender"
    if is_stale:
        return (
            f"{who}: emergency, not canceled when last seen at {clock}. "
            "Check by voice radio now."
        )
    kind = f" ({e['kind']})" if e["kind"] else ""
    return f"{who}: emergency{kind}, {ago(e['raised_age'])} ago, not canceled."


def link_line(link: dict[str, Any], is_stale: bool = False) -> str:
    """Say what one link does, and its cause only when it is known."""
    radio = RADIOS[link["kind"]]
    a, b, state = link["a"], link["b"], link["state"]
    if is_stale:  # what it did then says nothing about now
        state = "unknown"
    if link["kind"] == "lora":
        if state == "ok":
            return f"{b} hears {a} on LoRa. The other way is not known."
        if state == "lost":
            when = (
                f"for {ago(link['age'])}"
                if link["age"] is not None
                else "since its LoRa program started"
            )
            return f"{b} has not heard {a} on LoRa {when}. Check both mules."
        return f"LoRa between {a} and {b}: unknown."
    if state == "ok":
        return f"{radio} link working; {CARRIES[link['kind']]}."
    if state == "lost":
        for_how_long = f"{radio} link lost for {ago(link['for'])}."
        if link["missing"]:
            who = " and ".join(link["missing"])
            return f"{for_how_long} The {radio} radio on {who} is missing."
        return f"{for_how_long} Check both mules."
    return f"{radio} link: unknown."


def needs(s: dict[str, Any]) -> list[str]:
    """Return what needs the administrator, most urgent first; emergencies apart.

    Nothing when the page is old: old_line() is then the one thing to act on.
    """
    if stale(s):
        return []
    found = []
    people = quiet(s)
    if people:
        found.append(quiet_line(people))
    for m in s["mules"]:
        if not m["here"]:
            how = "" if m["age"] is None else f" Last reached {ago(m['age'])} ago."
            found.append(
                f"{m['name']} can't be reached by Wi-Fi or HaLow.{how} "
                "It may be off, or out of range and still on LoRa. Check both mules."
            )
    away = {m["name"] for m in s["mules"] if not m["here"]}
    found += [
        f"{x['a']} to {x['b']}: {link_line(x)}"
        for x in s["links"]
        # A node that is away has lost every link: that is said once, above.
        if x["state"] == "lost" and not (away & {x["a"], x["b"]} and not x["missing"])
    ]
    for f in s["faults"]:
        note = f" ({f['note']})" if f["note"] else ""
        found.append(f'{f["mule"]}: failed check "{f["label"]}"{note}.')
    return found


def not_known(s: dict[str, Any]) -> list[str]:
    """Return what could not be read: with any of it, nothing is called clear."""
    found = [] if s["database"] else ["People and emergencies: the TAK data"]
    found += [
        f"{x['a']} to {x['b']}: {RADIOS[x['kind']]} link"
        for x in s["links"]
        if x["state"] == "unknown"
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


def headline(s: dict[str, Any]) -> str:
    """Return the one line at the top: CLEAR only when all of it was read and good."""
    if stale(s):
        return f"{old_line(s)} Use voice radio until it is current."
    active, left = emergencies(s)
    if active:
        names = ", ".join(e["callsign"] or "unknown sender" for e in active)
        return f"Emergency: {names}"
    if needs(s):
        return needs(s)[0]
    if not_known(s):
        return "Some of this could not be read. See what is unknown."
    if left:
        return "An old emergency was never canceled. Check it below."
    return CLEAR


def no_emergency_line(s: dict[str, Any]) -> str:
    """Say that none was received, only when that was read just now."""
    if stale(s):
        return "Emergencies: unknown. This page is not current."
    if not s["database"]:
        return "Emergencies: unknown. The TAK data could not be read."
    return NO_EMERGENCY
