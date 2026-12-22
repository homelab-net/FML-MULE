"""Show a joining phone who is there, and notice a phone that drops (FTX experimental).

Installed beside OpenTAKServer 1.8.4 as ``opentakserver.ftx_presence`` and called
once per connection by patch-ots-position.py, when the phone's first position
says who it is. OpenTAKServer sends a phone only what happens after it connects,
so a late phone showed nobody until each of the others reported again: a real
iPhone that is not moving does that every three minutes (bench, 2026-12-19,
BB-58). It also waits for the operating system to give up on a phone that went
out of range, about 15 minutes, and what it sends meanwhile is lost (BB-60).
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

log = logging.getLogger(__name__)

#: Where OpenTAKServer puts people who belong to no group.
NO_GROUP = "__ANON__"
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
            finally:
                db.session.close()
                db.engine.dispose()
    except Exception:
        log.exception("could not show %s who is there", handler.uid)
