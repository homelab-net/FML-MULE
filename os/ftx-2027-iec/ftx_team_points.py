"""Share an edited team point with everyone, without a Send (BB-82).

Installed into OpenTAKServer on the TAK host and called by its parser for every
event, before the event is stored (patch-ots-position.py). When someone edits a
place that is in a Data Sync mission, iTAK 2.12.3 sends the new version by itself,
addressed to the phone it came from. OpenTAKServer 1.8.4 stores that and passes it
to nobody. Taking the address away before it is stored makes it an ordinary shared
point: connected phones get it, and a late one is sent it (ftx_presence.py).

Only for the team's own mission. The Program Owner chose on 2026-12-22 that edits
to team points are shared by themselves, and that a note on anything else stays
private until its author sends it. So an event is left alone unless its only
address is its own sender, it is a point, and that point is in TEAM_MISSION. While
there is no such mission, nothing changes.

A phone may also send back a version it only received. One that says nothing new
is not shared again, so phones cannot answer each other for ever.

These versions carry AUTO_TAG and the LoRa gateway leaves them out: one noted
place can take a third of its ten minutes' worth of pins, and people edit often. A
point someone sends themselves goes over LoRa as before.
"""

from __future__ import annotations

from typing import Any

#: The mission whose points are the team's.
TEAM_MISSION = "Team points"
#: Marks a version shared without a Send (fml-lora-gw.py, AUTO_TAG).
AUTO_TAG = "ftx_auto"


def is_point(event: Any, sender: str) -> bool:  # noqa: ANN401
    """Whether the event is a point, not a person, a pointer or a video."""
    kind = event.attrs.get("type", "")
    return (
        kind.startswith(("a-", "b-m-p-"))
        and not kind.startswith("b-m-p-s-p-")
        and event.attrs.get("uid") not in (None, "", sender)
        and event.find("takv") is None
    )


def only_to_itself(event: Any, sender: str) -> bool:  # noqa: ANN401
    """Whether the event's one address is the phone that sent it."""
    addresses = event.find_all("dest")
    return len(addresses) == 1 and addresses[0].attrs == {"uid": sender}


#: TAK's figure for a height that is not known.
UNKNOWN = 9999999.0


def says(event: Any) -> tuple[object, ...]:  # noqa: ANN401
    """Return what people see of a point, to tell a new version from an old one."""
    where = event.find("point")
    at = tuple(
        round(float(where.attrs[axis]), 6) if where is not None else None
        for axis in ("lat", "lon")
    )
    height = float(where.attrs.get("hae", UNKNOWN)) if where is not None else UNKNOWN
    name, note = event.find("contact"), event.find("remarks")
    icon, color = event.find("usericon"), event.find("color")
    return (
        event.attrs.get("type"),
        at,
        round(height) if height < UNKNOWN else None,
        name.attrs.get("callsign") if name is not None else None,
        note.get_text().strip() if note is not None else "",
        icon.attrs.get("iconsetpath") if icon is not None else None,
        color.attrs.get("argb") if color is not None else None,
    )


def in_team_mission(session: Any, uid: str) -> bool:  # noqa: ANN401
    """Whether the point is in the team's mission, and that is open to all."""
    from opentakserver.models.Mission import Mission
    from opentakserver.models.MissionUID import MissionUID
    from sqlalchemy import select

    mission = session.scalar(
        select(Mission)
        .join(MissionUID, MissionUID.mission_name == Mission.name)
        .where(MissionUID.uid == uid, Mission.name == TEAM_MISSION)
    )
    return mission is not None and not mission.password_protected


def last_shared(session: Any, uid: str) -> str | None:  # noqa: ANN401
    """Return the last version of the point that went to everyone."""
    from opentakserver.models.CoT import CoT
    from sqlalchemy import select

    xml: str | None = session.scalar(
        select(CoT.xml)
        .where(CoT.uid == uid, CoT.xml.not_like("%<dest %"))
        .order_by(CoT.id.desc())
        .limit(1)
    )
    return xml


def share_edit(soup: Any, event: Any, sender: str | None, session: Any) -> bool:  # noqa: ANN401
    """Make an edit of a team point one for everyone; say whether it did."""
    if not sender:
        return False  # the server's own, such as a starting point: it keeps its tag
    # A phone can keep the tag of a version it received. Its own Send is a Send.
    for old in event.find_all(AUTO_TAG):
        old.decompose()
    if (
        not is_point(event, sender)
        or not only_to_itself(event, sender)
        or not in_team_mission(session, event.attrs["uid"])
    ):
        return False
    before = last_shared(session, event.attrs["uid"])
    if before is not None:
        known = type(soup)(before, "xml").find("event")
        if known is not None and says(known) == says(event):
            return False
    address = event.find("dest")
    holder = address.parent
    address.decompose()
    if holder.name == "marti" and holder.find(True) is None:
        holder.decompose()
    event.find("detail").append(soup.new_tag(AUTO_TAG))
    return True
