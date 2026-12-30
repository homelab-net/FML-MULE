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
"""

from __future__ import annotations

import ipaddress
import json
import logging
import socket
import threading
from collections.abc import Iterable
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
        )
        .group_by(CoT.uid)
    )
    rows = session.execute(
        select(EUD.uid, EUD.user_id, CoT.xml)
        .join(EUD, EUD.uid == CoT.uid)
        .where(CoT.id.in_(last), EUD.last_status == "Connected", EUD.uid != reader)
    )
    return [(uid, user_id, xml) for uid, user_id, xml in rows]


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
                show_others(handler, db.session)
                show_points(handler, db.session)
                show_chats(handler, db.session)
            finally:
                db.session.close()
                db.engine.dispose()
    except Exception:
        log.exception("could not show %s who is there", handler.uid)
