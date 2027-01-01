"""Show a joining phone who is there, and notice a phone that drops (FTX experimental).

Installed beside OpenTAKServer 1.8.4 as ``opentakserver.ftx_presence`` and called
once per connection by patch-ots-position.py, when the phone's first position
says who it is. OpenTAKServer sends a phone only what happens after it connects,
so a late phone showed nobody until each of the others reported again: a real
iPhone that is not moving does that every three minutes (bench, 2026-12-19,
BB-58). It also waits for the operating system to give up on a phone that went
out of range, about 15 minutes, and what it sends meanwhile is lost (BB-60).

A point someone shared while a phone was away was lost to it too. It is now sent
the latest version of each one it missed (TBR-DATA-01, asked for 2026-12-22), and
the administrator's starting points (ftx_start_points.py). The chats it missed come
from ftx_chats.py.

Someone who is away is shown too, at the last place and marked old: "everyone who
joined stays listed when away" (Program Owner, 2026-12-29). A message to them waits
until they are back.
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import logging
import socket
import threading
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

log = logging.getLogger(__name__)

#: Where OpenTAKServer puts people who belong to no group.
NO_GROUP = "__ANON__"
#: Most points sent to one phone when it arrives, the newest first to be kept.
MOST_POINTS = 300
#: The LoRa gateway's sessions (fml-lora-gw.py, GW_PLATFORM). It would send every
#: missed point over LoRa again after a restart, and real pins would wait.
GATEWAY = "FML-LORA-GW"
#: How old a last position may be, in minutes. A phone that is not moving reports
#: every three; a person heard over LoRa may be older and is not worth showing.
LAST_MINUTES = 10
#: How far back to look, in events, so that a long day does not slow a join down.
LAST_EVENTS = 20_000
#: How long ago someone away may have been here, and the most of them shown. Long
#: enough for a weekend; people of an earlier exercise are not listed.
AWAY_DAYS = 3
MOST_AWAY = 100
#: Seconds an away person's position is good for. ATAK 5.5.1 greys a contact when
#: "stale" less "start" has passed since it arrived, however old both are (emulator,
#: 2026-12-29): with a phone's own few minutes, they looked present that long.
AWAY_STALE_S = 1
#: ftx_browser_position.py: a browser's chat name. Its person is here or away by phone.
BROWSER = "fml-web-"
#: Seconds without an answer before a phone counts as gone. Moving from one node
#: to another takes a few seconds and must not count.
GONE_S = 60
#: The eud_handler_ssl unit's RuntimeDirectory.
CONNECTED = Path("/run/fml-ftx-phones")
UID_LIMIT = 200
#: Beside a phone's file there once this connection has sent a position. ftx_go.py
#: reads it, and has the same name.
FIX = ".fix"
#: On each starting point the server shared (ftx_start_points.OURS).
START_TAG = '<ftx_auto made="'


def notice_drop(link: Any) -> None:  # noqa: ANN401
    """Close this connection when its phone stops answering for GONE_S.

    tcp(7): keepalives find a silent phone; TCP_USER_TIMEOUT covers one that
    data is still waiting for, where keepalives are not sent.
    """
    tcp = socket.IPPROTO_TCP
    link.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    link.setsockopt(tcp, socket.TCP_KEEPIDLE, GONE_S // 2)
    link.setsockopt(tcp, socket.TCP_KEEPINTVL, GONE_S // 6)
    link.setsockopt(tcp, socket.TCP_KEEPCNT, 3)
    link.setsockopt(tcp, socket.TCP_USER_TIMEOUT, GONE_S * 1000)


def note_address(handler: Any, folder: Path = CONNECTED) -> None:  # noqa: ANN401
    """Record which TAK client is at this address, for ftx_where.py.

    One file for each address, so two phones arriving together do not meet, and
    the phone that connected from an address last is the one that counts.
    """
    address = str(ipaddress.IPv4Address(handler.request.getpeername()[0]))
    new = folder / f".{address}.{threading.get_ident()}"
    new.write_text(str(handler.uid)[:UID_LIMIT], "utf-8")
    new.replace(folder / address)
    (folder / f"{address}{FIX}").unlink(missing_ok=True)


def note_fix(handler: Any, event: Any, folder: Path = CONNECTED) -> bool:  # noqa: ANN401
    """Record that this phone has said where it is; return whether it is recorded.

    A phone that does not know sends 0, 0, and OpenTAKServer takes that as who it
    is all the same. A marker it shares says nothing about the phone.
    """
    if event.attrs.get("uid") != handler.uid:
        return False
    try:
        point = event.find("point").attrs
        lat, lon = float(point["lat"]), float(point["lon"])
    except (AttributeError, KeyError, ValueError):
        return False
    if not (abs(lat) <= 90 and abs(lon) <= 180) or (lat, lon) == (0.0, 0.0):
        return False
    try:
        address = ipaddress.IPv4Address(handler.request.getpeername()[0])
        (folder / f"{address}{FIX}").touch()
    except (OSError, ValueError):
        log.exception("could not record that %s has a position", handler.uid)
        return False
    return True


def may_see(reader: Iterable[str], sender: Iterable[str]) -> bool:
    """Whether a reader's groups let them see a sender, as live events do."""
    return bool((set(reader) or {NO_GROUP}) & (set(sender) or {NO_GROUP}))


def _groups(session: Any, user_id: int | None, direction: str) -> set[str]:  # noqa: ANN401
    """Return the names of a user's enabled groups in one direction."""
    from opentakserver.models.GroupUser import GroupUser

    if user_id is None:
        return set()
    rows = session.query(GroupUser).filter_by(
        user_id=user_id, direction=direction, enabled=True
    )
    return {row.group.name for row in rows}


def _last_positions(session: Any, reader: str) -> list[tuple[str, int | None, str]]:  # noqa: ANN401
    """Return (phone, user, event) for everyone else who is connected now."""
    from opentakserver.models.CoT import CoT
    from opentakserver.models.EUD import EUD
    from sqlalchemy import func, select, text

    newest = select(func.max(CoT.id)).scalar_subquery()
    last = (
        select(func.max(CoT.id))
        .where(
            CoT.id > newest - LAST_EVENTS,
            CoT.type.like("a-f-%"),
            CoT.start > func.now() - text(f"interval '{LAST_MINUTES} minutes'"),
            CoT.xml.not_like("%<dest %"),
        )
        .group_by(CoT.uid)
    )
    rows = session.execute(
        select(EUD.uid, EUD.user_id, CoT.xml)
        .join(EUD, EUD.uid == CoT.uid)
        .where(CoT.id.in_(last), EUD.last_status == "Connected", EUD.uid != reader)
    )
    return [(uid, user_id, xml) for uid, user_id, xml in rows]


def _away(
    session: Any,  # noqa: ANN401
    reader: str,
    here: Iterable[str],
) -> list[tuple[str, int | None, str]]:
    """Return (phone, user, event) for each person who was here and is not now."""
    from opentakserver.models.CoT import CoT
    from opentakserver.models.EUD import EUD
    from opentakserver.models.user import User
    from sqlalchemy import func, select, text

    last = (
        select(func.max(CoT.id))
        .where(
            CoT.uid == EUD.uid,
            CoT.type.like("a-f-%"),
            CoT.start > func.now() - text(f"interval '{AWAY_DAYS} days'"),
            # The LoRa gateway's own, which is for the server only.
            CoT.xml.not_like("%<dest %"),
        )
        .correlate(EUD)
        .scalar_subquery()
    )
    rows = session.execute(
        select(EUD.uid, EUD.user_id, CoT.xml)
        .join(User, User.id == EUD.user_id)
        .join(CoT, CoT.id == last)
        .where(
            User.active.is_(True),
            EUD.uid.not_in([reader, *here]),
            EUD.uid.not_like(f"{BROWSER}%"),
        )
        .order_by(CoT.id.desc())
        .limit(MOST_AWAY)
    )
    return [(uid, user_id, xml) for uid, user_id, xml in rows]


def last_here(start: str, now: datetime | None = None) -> str:
    """Return an event's time as a person reads it, with the day if not today."""
    seen = datetime.fromisoformat(start)
    seen = (seen if seen.tzinfo else seen.replace(tzinfo=UTC)).astimezone()
    today = (now or datetime.now(UTC)).astimezone().date()
    day = "" if seen.date() == today else f"{seen:%b} {seen.day}, "
    return f"{day}{seen:%H:%M}"


def last_times(session: Any, reader: str) -> dict[str, str]:  # noqa: ANN401
    """Return when each person last said where they were, for the browser's list."""
    times = {}
    for uid, _, xml in _away(session, reader, ()):
        with contextlib.suppress(ET.ParseError, KeyError, ValueError):
            start = ET.fromstring(xml).attrib["start"]  # noqa: S314
            times[uid] = last_here(start)
    return times


def as_away(xml: str, now: datetime | None = None) -> str | None:
    """Return someone's last position, already old and saying when it was.

    Nothing for a phone that never knew where it was: it would stand at 0, 0.
    """
    try:
        event = ET.fromstring(xml)  # noqa: S314 (parsed by the server already)
        start = datetime.fromisoformat(event.attrib["start"])
        point = event.find("point")
        at = (float(point.attrib["lat"]), float(point.attrib["lon"]))
    except (ET.ParseError, KeyError, ValueError, AttributeError):
        return None
    detail = event.find("detail")
    if detail is None or at == (0.0, 0.0):
        return None
    start = start if start.tzinfo else start.replace(tzinfo=UTC)
    stale = (start + timedelta(seconds=AWAY_STALE_S)).astimezone(UTC)
    event.set("stale", stale.strftime("%Y-%m-%dT%H:%M:%S.%fZ"))
    when = last_here(event.attrib["start"], now)
    for old in detail.findall("remarks"):
        detail.remove(old)
    ET.SubElement(detail, "remarks").text = f"Away. Last here {when}."
    return ET.tostring(event, encoding="unicode")


#: The one answer to a direct message for someone away (Program Owner's sprint plan,
#: 2026-12-30). It does not promise when.
AWAY_ANSWER = "{callsign} is away. They get your message when they return."
#: Who says it: the TAK server, never the person who is away. iTAK sends to a uid,
#: ATAK and WinTAK to a callsign (OpenTAKServer's route_cot).
ANSWER_UID, ANSWER_CALLSIGN = "FML-MULE", "MULE"
#: Writers already told, by (writer, person away, when that person was last here): a
#: new time is a new absence, and is told again. Kept in memory, so a restart of the
#: CoT parser may tell someone once more.
_answered: dict[tuple[str, str, str], None] = {}
_answered_lock = threading.Lock()
MOST_ANSWERED = 2000


def known_point(xml: str) -> tuple[str, str] | None:
    """Return a message's latitude and longitude as sent, or None for none known.

    A phone that does not know where it is sends 0, 0.
    """
    try:
        point = ET.fromstring(xml).find("point")  # noqa: S314 (parsed by the server)
        lat, lon = point.attrib["lat"], point.attrib["lon"]
        at = (float(lat), float(lon))
    except (ET.ParseError, AttributeError, KeyError, ValueError):
        return None
    if not (abs(at[0]) <= 90 and abs(at[1]) <= 180) or at == (0.0, 0.0):
        return None
    return lat, lon


def dests(xml: str) -> tuple[str, str, list[tuple[str, str]]]:
    """Return (writer's callsign, chat id, [(uid, callsign)]) of a direct chat."""
    try:
        event = ET.fromstring(xml)  # noqa: S314 (parsed by the server already)
    except ET.ParseError:
        return "", "", []
    if event.get("type") != "b-t-f":
        return "", "", []
    chat = event.find("detail/__chat")
    writer = chat.get("senderCallsign", "") if chat is not None else ""
    to = [(d.get("uid", ""), d.get("callsign", "")) for d in event.iter("dest")]
    return writer, event.get("uid", ""), [t for t in to if any(t)]


def _recipients(
    session: Any,  # noqa: ANN401
    to: list[tuple[str, str]],
) -> list[tuple[str, str, int | None, str | None, str, str]]:
    """Return (uid, callsign, user, platform, status, last time) for each one."""
    from opentakserver.models.EUD import EUD
    from sqlalchemy import or_, select

    uids = [u for u, _ in to if u]
    names = [c for _, c in to if c]
    rows = session.execute(
        select(
            EUD.uid,
            EUD.callsign,
            EUD.user_id,
            EUD.platform,
            EUD.last_status,
            EUD.last_event_time,
        ).where(or_(EUD.uid.in_(uids), EUD.callsign.in_(names)))
    )
    return [
        (uid, callsign or uid, user, platform, status or "", str(last))
        for uid, callsign, user, platform, status, last in rows
    ]


def answer_away(
    channel: Any,  # noqa: ANN401
    session: Any,  # noqa: ANN401
    xml: str,
    writer: str,
    build: Any = None,  # noqa: ANN401
    now: datetime | None = None,
) -> int:
    """Tell whoever writes to someone away that it waits; return how many were told.

    Once for each absence, not on every message. Not to the LoRa gateway's people,
    whose answer would take radio time, nor to a browser, whose list already says
    "(away)", nor about someone the writer's groups would not let them see. It stands
    where the message was written, and there is none for a message at no place:
    the answer's sender is a contact in the TAK app, which iTAK would show at 0, 0
    and move the map to (BB-138).
    """
    callsign, _, to = dests(xml)
    if not to or not writer or writer.startswith((BROWSER, GATEWAY)):
        return 0
    at = known_point(xml)
    if at is None:
        return 0
    if build is None:
        from opentakserver.ftx_browser_position import group_chat_xml as build
    mine = _recipients(session, [(writer, "")])
    me = next((r for r in mine if r[0] == writer), None)
    if me is None or me[3] == GATEWAY:
        return 0
    reader = _groups(session, me[2], "OUT")
    told = 0
    for uid, name, user, platform, status, last in _recipients(session, to):
        if uid == writer or uid.startswith(BROWSER) or platform == GATEWAY:
            continue
        if status == "Connected" or not may_see(reader, _groups(session, user, "IN")):
            continue
        key = (writer, uid, last)
        with _answered_lock:
            if key in _answered:
                continue
            _answered[key] = None
            while len(_answered) > MOST_ANSWERED:
                del _answered[next(iter(_answered))]
        cot = build(
            ANSWER_UID,
            ANSWER_CALLSIGN,
            AWAY_ANSWER.format(callsign=name),
            now or datetime.now(UTC),
            (writer, callsign or me[1]),
            at,
        )
        channel.basic_publish(
            exchange="",
            routing_key=writer,
            body=json.dumps({"uid": ANSWER_UID, "cot": cot}),
        )
        told += 1
    return told


def show_away(handler: Any, session: Any) -> int:  # noqa: ANN401
    """Queue the last place of each person who is away; return how many.

    Not for the LoRa gateway, which would put old places on the air.
    """
    if _is_gateway(session, handler.uid):
        return 0
    reader = _groups(session, handler.user.id if handler.user else None, "OUT")
    here = [uid for uid, _, _ in _last_positions(session, handler.uid)]
    shown = 0
    for uid, user_id, xml in _away(session, handler.uid, here):
        cot = as_away(xml)
        if cot and may_see(reader, _groups(session, user_id, "IN")):
            handler.rabbit_channel.basic_publish(
                exchange="",
                routing_key=handler.uid,
                body=json.dumps({"uid": uid, "cot": cot}),
            )
            shown += 1
    return shown


def show_others(handler: Any, session: Any) -> int:  # noqa: ANN401
    """Queue everyone's last position for this phone; return how many.

    Through the phone's own queue, so the broker's thread stays the only one
    that writes these to the phone.
    """
    reader = _groups(session, handler.user.id if handler.user else None, "OUT")
    shown = 0
    for uid, user_id, xml in _last_positions(session, handler.uid):
        if may_see(reader, _groups(session, user_id, "IN")):
            handler.rabbit_channel.basic_publish(
                exchange="",
                routing_key=handler.uid,
                body=json.dumps({"uid": uid, "cot": xml}),
            )
            shown += 1
    return shown


def removed(events: Iterable[tuple[int, str]]) -> dict[str, int]:
    """Return the ID of the last event that takes each marker off the map."""
    gone: dict[str, int] = {}
    for number, xml in events:
        try:
            event = ET.fromstring(xml)  # noqa: S314 (parsed by the server already)
        except ET.ParseError:
            continue
        for link in event.iter("link"):
            uid = link.get("uid", "")
            gone[uid] = max(number, gone.get(uid, 0))
    return gone


def _last_seen(session: Any, reader: str) -> int:  # noqa: ANN401
    """Return the place in the history up to which this phone has everything.

    Its position before this one: what came after it may not have arrived. This
    connection's own may or may not be stored yet, so the last but one is used.
    """
    from opentakserver.models.CoT import CoT
    from sqlalchemy import select

    seen = session.scalars(
        select(CoT.id)
        .where(CoT.uid == reader, CoT.sender_uid == reader)
        .order_by(CoT.id.desc())
        .limit(2)
    ).all()
    return seen[1] if len(seen) > 1 else 0


def _missed_points(
    session: Any,  # noqa: ANN401
    reader: str,
    since: int,
) -> list[tuple[str, int | None, str]]:
    """Return (sender, user, event) for each point this phone missed, oldest first.

    Only the latest version sent to everyone. One sent to a person is theirs, and
    the broker keeps it for them. A phone's own position, and a position a
    radio or gateway reports for someone, is not a point.
    """
    from opentakserver.models.CoT import CoT
    from opentakserver.models.EUD import EUD
    from sqlalchemy import func, not_, or_, select

    to_all = CoT.xml.not_like("%<dest %")
    last = (
        select(func.max(CoT.id))
        .where(
            CoT.id > since,
            or_(CoT.type.like("a-%"), CoT.type.like("b-m-p-%")),
            # A pointer being moved about, and video.
            CoT.type.not_like("b-m-p-s-p-%"),
            not_(CoT.type.like("a-f-%") & CoT.how.like("m-%")),
            CoT.xml.not_like("%<takv %"),
            to_all,
        )
        .group_by(CoT.uid)
    )
    rows = session.execute(
        select(CoT.id, CoT.uid, CoT.sender_uid, EUD.user_id, CoT.xml)
        .outerjoin(EUD, EUD.uid == CoT.sender_uid)
        .where(CoT.id.in_(last))
        .order_by(CoT.id)
    ).all()
    gone = removed(
        session.execute(
            select(CoT.id, CoT.xml).where(CoT.id > since, CoT.type == "t-x-d-d", to_all)
        ).all()
    )
    return [
        (sender or "", user_id, xml)
        for number, uid, sender, user_id, xml in rows
        if sender != reader and gone.get(uid, 0) < number
    ]


def _is_gateway(session: Any, uid: str) -> bool:  # noqa: ANN401
    """Whether this connection is the LoRa gateway's, for itself or for a person."""
    from opentakserver.models.EUD import EUD

    row = session.query(EUD).filter_by(uid=uid).first()
    return row is not None and row.platform == GATEWAY


def _start_points(session: Any, since: int) -> dict[str, str]:  # noqa: ANN401
    """Return the administrator's points this phone has not had, by ID."""
    from opentakserver import ftx_start_points

    try:
        return ftx_start_points.waiting(session, since, removed)
    except Exception:
        # A list that cannot be read must not cost the phone the other points.
        session.rollback()
        log.exception("could not read the starting points")
        return {}


def show_points(handler: Any, session: Any) -> int:  # noqa: ANN401
    """Queue the points this phone missed; return how many.

    It may see a point if it would have heard its sender live.
    """
    if _is_gateway(session, handler.uid):
        return 0
    reader = _groups(session, handler.user.id if handler.user else None, "OUT")
    since = _last_seen(session, handler.uid)
    # They come from the server itself, so from nobody's group.
    start = _start_points(session, since) if may_see(reader, ()) else {}
    senders: dict[int | None, bool] = {}
    points = []
    for uid, user_id, xml in _missed_points(session, handler.uid, since):
        if START_TAG in xml:
            continue  # a starting point as it was shared; "start" has it, if due
        if user_id not in senders:
            senders[user_id] = may_see(reader, _groups(session, user_id, "IN"))
        if senders[user_id]:
            points.append((uid, xml))
    if len(points) > MOST_POINTS:
        log.warning(
            "%s missed %d points, sending the newest %d",
            handler.uid, len(points), MOST_POINTS,
        )  # fmt: skip
    for uid, xml in [*(("", xml) for xml in start.values()), *points[-MOST_POINTS:]]:
        handler.rabbit_channel.basic_publish(
            exchange="",
            routing_key=handler.uid,
            body=json.dumps({"uid": uid, "cot": xml}),
        )
    return len(start) + len(points[-MOST_POINTS:])


def show_chats(handler: Any, session: Any) -> int:  # noqa: ANN401
    """Queue the chats this phone missed; return how many.

    Not for the LoRa gateway, which would send them all over LoRa again.
    """
    from opentakserver import ftx_chats

    if _is_gateway(session, handler.uid):
        return 0
    reader = _groups(session, handler.user.id if handler.user else None, "OUT")
    chats = ftx_chats.missed(
        session,
        (handler.uid, handler.callsign),
        _last_seen(session, handler.uid),
        lambda user: may_see(reader, _groups(session, user, "IN")),
        given=lambda: list(handler.__dict__.get("ftx_handed", [])),
    )
    for sender, xml in chats:
        handler.rabbit_channel.basic_publish(
            exchange="",
            routing_key=handler.uid,
            body=json.dumps({"uid": sender, "cot": xml}),
        )
    return len(chats)


def arrived(handler: Any, db: Any) -> None:  # noqa: ANN401
    """Run these for a phone that has just said who it is; never break its link."""
    try:
        note_address(handler)
    except Exception:
        log.exception("could not record where %s is", handler.uid)
    try:
        notice_drop(handler.request)
        with handler.app.app_context():
            try:
                # First: anyone who comes back meanwhile is then shown as here.
                try:
                    show_away(handler, db.session)
                except Exception:
                    # Those who are here, and what was missed, matter more.
                    db.session.rollback()
                    log.exception("could not show %s who is away", handler.uid)
                show_others(handler, db.session)
                show_points(handler, db.session)
                show_chats(handler, db.session)
            finally:
                db.session.close()
                db.engine.dispose()
    except Exception:
        log.exception("could not show %s who is there", handler.uid)
