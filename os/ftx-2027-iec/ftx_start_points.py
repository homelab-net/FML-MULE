"""The administrator's starting points, given to every phone (FTX experimental).

The administrator picks up to MOST places, or drops their own, under one name.
The setup page writes the list (``share``). ftx-start-points.service then puts
each new or changed point through OpenTAKServer's parser as the server's own, so
connected phones get it at once. ftx_presence.py asks ``waiting`` for the ones an
arriving phone has not had, and sends them with fresh times.

Each point carries the number of the save that last changed it. The copy of it in
OpenTAKServer's history carries the same number, so everything is compared by the
order it was stored in and no phone's clock matters:

- someone's later edit is the point from then on, and a later removal removes it;
- sharing the list again numbers only what the administrator changed, so what a
  team wrote on another point is not lost;
- a phone that was away is told of the removals it missed when it returns.

The list is copied to the standby (ftx_replica.STATE_FILES) and does not depend on
how long OpenTAKServer keeps its history. The points carry ftx_team_points.AUTO_TAG,
so the LoRa gateway leaves them out: 20 of them would fill its airtime.
"""

from __future__ import annotations

import json
import logging
import math
import re
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

log = logging.getLogger("OpenTAKServer.ftx_start_points")

LIST = Path("/var/lib/fml-ftx/start/points.json")
#: Beside it while a change waits to be shared; ftx-start-points.service removes it
#: before it reads the list, so a change made during a share starts another.
CHANGED = "changed"
MOST = 50
NAME_MAX = 60
NOTE_MAX = 500
#: How long a phone keeps a point after it was last sent.
LIFE = timedelta(days=365)
#: ftx_team_points.AUTO_TAG, with the number of the save. Not imported from there:
#: this file also runs beside the setup page, outside OpenTAKServer.
TAG = "ftx_auto"
OURS = f'<{TAG} made="'
#: A marker's colour as TAK writes it: a signed 32-bit number.
COLOUR = re.compile(r"-?[0-9]{1,10}")
#: The colour of a point the administrator dropped: opaque orange.
OWN_COLOUR = str(int.from_bytes(bytes.fromhex("ffff8000"), "big", signed=True))
UNKNOWN = "9999999.0"
EMPTY: dict[str, Any] = {"name": "", "points": [], "removed": []}


class ListError(ValueError):
    """The list is not one, in words the setup page can show."""


# --- the list, on the setup page's side --------------------------------------


def _text(value: object, most: int, what: str) -> str:
    if not isinstance(value, str):
        raise ListError(f"{what} is not text")
    clean = "".join(c for c in value if c.isprintable() or c == "\n").strip()
    if len(clean) > most:
        raise ListError(f"{what} is longer than {most} characters")
    return clean


def _degrees(value: object, most: int, what: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):  # type: ignore[arg-type]
        raise ListError(f"{what} is not a number")
    if abs(value) > most:  # type: ignore[arg-type]
        raise ListError(f"{what} is outside {-most} to {most}")
    return round(float(value), 6)  # type: ignore[arg-type]


def checked(raw: object) -> dict[str, Any]:
    """Return one point with only its known fields, or say what is wrong with it."""
    if not isinstance(raw, dict):
        raise ListError("a point is not one")
    label = _text(raw.get("label"), NAME_MAX, "the label").replace("\n", " ")
    if not label:
        raise ListError("a point needs a label")
    try:
        uid = str(uuid.UUID(str(raw.get("uid"))))
    except ValueError:
        raise ListError(f"{label}: its ID is not one") from None
    colour = str(raw.get("colour", OWN_COLOUR))
    if not COLOUR.fullmatch(colour):
        raise ListError(f"{label}: its colour is not one")
    return {
        "uid": uid,
        "label": label,
        "note": _text(raw.get("note", ""), NOTE_MAX, f"{label}: the note"),
        "lat": _degrees(raw.get("lat"), 90, f"{label}: the latitude"),
        "lon": _degrees(raw.get("lon"), 180, f"{label}: the longitude"),
        "colour": colour,
    }


def _number(raw: dict[str, Any]) -> int:
    made = raw.get("made")
    if type(made) is not int or made < 1:
        raise ListError("a point has no number")
    return made


def read(path: Path = LIST) -> dict[str, Any]:
    """Return the list in use, checked; an empty one when there is none."""
    try:
        raw = json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return {**EMPTY}
    except ValueError as e:
        raise ListError(f"the list cannot be read: {e}") from e
    if not isinstance(raw, dict) or not isinstance(raw.get("points"), list):
        raise ListError("the list is not one")
    gone = raw.get("removed", [])
    return {
        "name": _text(raw.get("name", ""), NAME_MAX, "the name"),
        "points": [checked(p) | {"made": _number(p)} for p in raw["points"][:MOST]],
        "removed": [
            {"uid": str(uuid.UUID(str(p["uid"]))), "made": _number(p)} for p in gone
        ],
    }


def updated(
    old: dict[str, Any],
    name: str,
    points: list[dict[str, Any]],
    now: float,
) -> dict[str, Any]:
    """Return the list with these points, numbering what is new or changed."""
    new = [checked(p) for p in points]
    if len(new) > MOST:
        raise ListError(f"at most {MOST} points, not {len(new)}")
    if len({p["uid"] for p in new}) != len(new):
        raise ListError("a point is in the list twice")
    title = _text(name, NAME_MAX, "the name").replace("\n", " ")
    if new and not title:
        raise ListError("the list needs a name")
    numbers = [p["made"] for p in (*old["points"], *old["removed"])]
    made = max(int(now), max(numbers, default=0) + 1)
    before = {p["uid"]: p for p in old["points"]}
    listed = []
    for p in new:
        had = before.get(p["uid"])
        same = had is not None and had == p | {"made": had["made"]}
        listed.append(p | {"made": had["made"] if same and had else made})
    kept = {p["uid"] for p in new}
    left = [{"uid": u, "made": made} for u in before if u not in kept]
    earlier = [p for p in old["removed"] if p["uid"] not in kept]
    return {"name": title, "points": listed, "removed": [*earlier, *left][-MOST:]}


def share(
    name: str,
    points: list[dict[str, Any]],
    path: Path = LIST,
    clock: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Save the list for ftx-start-points.service to share, and return it."""
    from ftx_durable import publish_bytes

    listed = updated(read(path), name, points, clock())
    text = json.dumps(listed, indent=1, ensure_ascii=False)
    # The folder lets only the setup page and OpenTAKServer in.
    publish_bytes(path, text.encode("utf-8"), public=True)
    path.with_name(CHANGED).touch()
    return listed


# --- the messages phones get ---------------------------------------------------


def spot(
    point: dict[str, Any], start: datetime, stale: datetime
) -> tuple[ET.Element, ET.Element]:
    """Return a spot marker and its detail, as TAK apps write one."""
    stamp = "%Y-%m-%dT%H:%M:%S.000Z"
    began = start.strftime(stamp)
    event = ET.Element(
        "event", version="2.0", uid=point["uid"], type="b-m-p-s-m", how="h-g-i-g-o",
        time=began, start=began, stale=stale.strftime(stamp),
    )  # fmt: skip
    ET.SubElement(
        event, "point", lat=str(point["lat"]), lon=str(point["lon"]),
        hae=UNKNOWN, ce=UNKNOWN, le=UNKNOWN,
    )  # fmt: skip
    detail = ET.SubElement(event, "detail")
    ET.SubElement(detail, "contact", callsign=point["label"])
    ET.SubElement(detail, "remarks").text = point["note"]
    ET.SubElement(detail, "archive")
    ET.SubElement(detail, "color", argb=point["colour"])
    icon = f"COT_MAPPING_SPOTMAP/b-m-p-s-m/{point['colour']}"
    ET.SubElement(detail, "usericon", iconsetpath=icon)
    return event, detail


def message(point: dict[str, Any], now: datetime) -> str:
    """Return a starting point as it is sent, with times that start now."""
    event, detail = spot(point, now, now + LIFE)
    ET.SubElement(detail, TAG, made=str(point["made"]))
    return ET.tostring(event, "unicode")


def removal(point: dict[str, Any], now: datetime) -> str:
    """Return the message that takes a point off the map.

    In the form a TAK app sends when a person deletes something for everyone: the
    mark asks other phones to remove it although they did not get it from the
    sender (BB-93). Not seen working on an iPhone yet.
    """
    stamp = now.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    stale = (now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    event = ET.Element(
        "event", version="2.0", uid=str(uuid.uuid4()), type="t-x-d-d", how="m-g",
        time=stamp, start=stamp, stale=stale,
    )  # fmt: skip
    ET.SubElement(event, "point", lat="0", lon="0", hae="0", ce=UNKNOWN, le=UNKNOWN)
    detail = ET.SubElement(event, "detail")
    ET.SubElement(detail, "link", uid=point["uid"], relation="none", type="none")
    ET.SubElement(detail, "__forcedelete")
    ET.SubElement(detail, TAG, made=str(point["made"]))
    return ET.tostring(event, "unicode")


# --- inside OpenTAKServer --------------------------------------------------------


def _numbered(xml: str, made: int) -> bool:
    return f'{OURS}{made}"' in xml


def due(
    points: Iterable[dict[str, Any]],
    versions: Iterable[tuple[int, str, str]],
    gone: dict[str, int],
    since: int,
) -> list[dict[str, Any]]:
    """Return the points a phone that was last here at ``since`` has not had.

    ``versions`` is (place in the history, ID, event) of all that was said of them
    to everyone, and ``gone`` the place of each one's last removal.
    """
    said: dict[str, list[tuple[int, str]]] = {}
    for number, uid, xml in versions:
        said.setdefault(uid, []).append((number, xml))
    out = []
    for p in points:
        mine = said.get(p["uid"], [])
        shared = max((n for n, xml in mine if _numbered(xml, p["made"])), default=0)
        if shared:
            newest = max(gone.get(p["uid"], 0), *(n for n, _ in mine))
            wanted = since < shared and newest == shared
        else:
            # The history no longer goes back that far, unless what somebody else
            # did with the point is still in it.
            wanted = p["uid"] not in gone and all(OURS in xml for _, xml in mine)
        if wanted:
            out.append(p)
    return out


def _missed_removals(
    gone_points: list[dict[str, Any]],
    versions: Iterable[tuple[int, str, str]],
    gone: dict[str, int],
    since: int,
) -> list[dict[str, Any]]:
    """Return what was taken off the list while a phone seen before was away.

    Not one that somebody has put back since.
    """
    newest: dict[str, int] = {}
    for number, uid, _ in versions:
        newest[uid] = max(number, newest.get(uid, 0))
    return [
        p
        for p in gone_points
        if 0 < since < gone.get(p["uid"], 0) > newest.get(p["uid"], 0)
    ]


def _versions(session: Any, uids: list[str]) -> list[tuple[int, str, str]]:  # noqa: ANN401
    """Return what everyone was told of these points: place, ID and event."""
    from opentakserver.models.CoT import CoT
    from sqlalchemy import select

    rows = session.execute(
        select(CoT.id, CoT.uid, CoT.xml).where(
            CoT.uid.in_(uids), CoT.xml.not_like("%<dest %")
        )
    )
    return [(number, uid, xml) for number, uid, xml in rows]


def _removals(session: Any) -> list[tuple[int, str]]:  # noqa: ANN401
    """Return every message to everyone that took something off the map."""
    from opentakserver.models.CoT import CoT
    from sqlalchemy import select

    rows = session.execute(
        select(CoT.id, CoT.xml).where(
            CoT.type == "t-x-d-d", CoT.xml.not_like("%<dest %")
        )
    )
    return [(number, xml) for number, xml in rows]


def waiting(
    session: Any,  # noqa: ANN401
    since: int,
    removed: Callable[[Iterable[tuple[int, str]]], dict[str, int]],
    path: Path = LIST,
) -> dict[str, str]:
    """Return the message for each point or removal an arriving phone missed, by ID."""
    listed = read(path)
    points, off = listed["points"], listed["removed"]
    if not points and not off:
        return {}
    versions = _versions(session, [p["uid"] for p in (*points, *off)])
    gone = removed(_removals(session))
    now = datetime.now(UTC)
    return {p["uid"]: message(p, now) for p in due(points, versions, gone, since)} | {
        p["uid"]: removal(p, now) for p in _missed_removals(off, versions, gone, since)
    }


def unshared(session: Any, listed: dict[str, Any]) -> list[str]:  # noqa: ANN401
    """Return the message for each point and removal not in the history yet."""
    now = datetime.now(UTC)
    versions = _versions(session, [p["uid"] for p in listed["points"]])
    out = [
        message(p, now)
        for p in listed["points"]
        if not any(u == p["uid"] and _numbered(x, p["made"]) for _, u, x in versions)
    ]
    if listed["removed"]:
        told = [xml for _, xml in _removals(session) if OURS in xml]
        out += [
            removal(p, now)
            for p in listed["removed"]
            if not any(p["uid"] in x and _numbered(x, p["made"]) for x in told)
        ]
    return out


def give(channel: Any, server: str, xml: str) -> None:  # noqa: ANN401
    """Store one message in the history, then hand it to every connected phone.

    The parser stores what comes from the server's own ID but passes it to nobody,
    taking it for one already sent.
    """
    body = json.dumps({"uid": server, "cot": xml})
    # With mandatory, this fails while the parser is not there yet, and the unit
    # tries again.
    channel.basic_publish(
        exchange="cot_parser", routing_key="cot_parser", body=body, mandatory=True
    )
    channel.basic_publish(exchange="groups", routing_key="__ANON__.OUT", body=body)


def main() -> int:
    """Store and send what is new, as the server's own."""
    import pika
    from opentakserver.cot_parser.cot_parser import app, db

    listed = read()
    with app.app_context():
        messages = unshared(db.session, listed)
        db.session.close()
    if not messages:
        print("nothing new to share")
        return 0
    config = app.config
    link = pika.BlockingConnection(
        pika.ConnectionParameters(
            host=config["OTS_RABBITMQ_SERVER_ADDRESS"],
            credentials=pika.PlainCredentials(
                config["OTS_RABBITMQ_USERNAME"], config["OTS_RABBITMQ_PASSWORD"]
            ),
        )
    )
    try:
        channel = link.channel()
        channel.confirm_delivery()
        for xml in messages:
            give(channel, config["OTS_NODE_ID"], xml)
    finally:
        link.close()
    print(f"shared {len(messages)} points and removals")
    return 0


if __name__ == "__main__":
    sys.exit(main())
