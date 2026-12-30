"""Give a returning phone the chats it missed, each one once (FTX experimental).

Installed beside OpenTAKServer 1.8.4 as ``opentakserver.ftx_chats``. OpenTAKServer
stops copying All Chat and team chat to a phone's queue when the phone leaves, so
what was said meanwhile was lost to it, in every TAK app (B-66). A direct message
waits in the broker's queue; one written into a link that was already dead did not.

A phone may show a chat twice when it gets it twice, so this keeps what each phone
has confirmed: Linux knows whether everything written to a connection was
acknowledged. Every connection is a process of its own, so that is kept in a file.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import html
import json
import logging
import re
import socket
import struct
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

log = logging.getLogger(__name__)

CHAT = "b-t-f"
#: Most chats sent to one phone when it arrives; the newest are kept.
MOST_CHATS = 50
#: How many to look through for them. Others' direct messages are among them.
LOOK_AT = 1000
#: How many confirmed chats are remembered for a phone.
REMEMBER = 500
#: Seconds after a chat was written until the phone should have acknowledged it. If
#: it has not, that is asked again whenever something comes from the phone.
CONFIRM_S = 2.0
#: The eud_handler_ssl unit's RuntimeDirectory: kept when the service restarts,
#: gone when the node does, as is everything that waited in the broker.
FOLDER = Path("/run/fml-ftx-phones")
#: struct tcp_info (linux/tcp.h): tcpi_state, tcpi_unacked and tcpi_notsent_bytes.
STATE_AT, UNACKED_AT, NOTSENT_AT, INFO_BYTES = 0, 24, 144, 148
#: TCP_ESTABLISHED and TCP_CLOSE_WAIT. After a reset the counts are cleared, and a
#: zero then says nothing.
COUNTS_HOLD = (1, 8)
EVENT_UID = re.compile(r"<event\b[^>]*?\suid=\"([^\"]*)\"")

_lock = threading.Lock()


def _file(phone: str, folder: Path) -> Path:
    """Return the phone's file; the leading dot keeps ftx_where.py from reading it."""
    return folder / f".chats.{hashlib.sha256(phone.encode()).hexdigest()[:24]}"


@contextlib.contextmanager
def _kept(phone: str, folder: Path) -> Iterator[dict[str, Any]]:
    """Read the phone's file, and write what the caller made of it.

    ``had`` are the confirmed chats and ``open`` the ones that may be lost. A phone
    that comes back may have two processes here at once, so the file is locked.
    """
    with _lock, _file(phone, folder).open("a+", encoding="utf-8") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        file.seek(0)
        kept: dict[str, Any] = {"had": [], "open": [], "new": True}
        with contextlib.suppress(ValueError, KeyError, TypeError):
            old = json.loads(file.read())
            kept = {"had": list(old["had"]), "open": list(old["open"]), "new": False}
        yield kept
        had = list(dict.fromkeys(kept["had"]))[-REMEMBER:]
        left = [u for u in dict.fromkeys(kept["open"]) if u not in had][-REMEMBER:]
        file.seek(0)
        file.truncate()
        file.write(json.dumps({"had": had, "open": left}))


def all_received(link: Any) -> bool:  # noqa: ANN401
    """Whether the phone has acknowledged everything written to this connection."""
    try:
        info = link.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, INFO_BYTES)
    except OSError:
        return False
    if len(info) < UNACKED_AT + 4 or info[STATE_AT] not in COUNTS_HOLD:
        return False
    waiting = struct.unpack_from("I", info, UNACKED_AT)[0]
    if len(info) >= NOTSENT_AT + 4:
        waiting += struct.unpack_from("I", info, NOTSENT_AT)[0]
    return waiting == 0


def deliver(handler: Any, cot: str) -> None:  # noqa: ANN401
    """Write an event to the phone. A chat is noted even if that fails.

    Noted after the write: before it, everything would seem to be acknowledged.
    """
    try:
        handler.request.send(cot.encode())
    finally:
        handed(handler, cot)


def handed(handler: Any, cot: str, folder: Path = FOLDER) -> None:  # noqa: ANN401
    """Note a chat as open, and ask soon whether the phone has it. Never raises."""
    try:
        if f'type="{CHAT}"' in cot and (found := EVENT_UID.search(cot)):
            chat = html.unescape(found[1])
            with _kept(handler.uid, folder) as kept:
                kept["open"].append(chat)
                handler.__dict__.setdefault("ftx_handed", []).append(chat)
            soon = threading.Timer(CONFIRM_S, confirm, (handler, folder))
            soon.daemon = True
            soon.start()
    except Exception:
        log.exception("could not note a chat")


def confirm(handler: Any, folder: Path = FOLDER) -> None:  # noqa: ANN401
    """Keep the chats that the phone has acknowledged. Never raises."""
    try:
        if not handler.__dict__.get("ftx_handed"):
            return
        with _kept(handler.uid, folder) as kept:
            if all_received(handler.request):
                kept["had"] += handler.ftx_handed
                handler.ftx_handed = []
    except Exception:
        log.exception("could not keep what %s has read", handler.uid)


def to_me(xml: str, uid: str, callsign: str | None) -> bool | None:
    """Whether a chat is addressed to this phone, or None if it is to everyone."""
    try:
        dests = list(ET.fromstring(xml).iter("dest"))  # noqa: S314 (parsed by the server)
    except ET.ParseError:
        return False
    if not dests:
        return None
    # ATAK and WinTAK use the callsign, iTAK the uid (OpenTAKServer's route_cot).
    return any(
        (callsign and d.get("callsign") == callsign) or d.get("uid") == uid
        for d in dests
    )


def _stored(
    session: Any,  # noqa: ANN401
    reader: str,
    since: int,
    lost: list[str],
) -> list[tuple[str, str, int | None, str]]:
    """Return (chat, sender, user, event) of others' chats, oldest first."""
    from opentakserver.models.CoT import CoT
    from opentakserver.models.EUD import EUD
    from sqlalchemy import or_, select

    rows = session.execute(
        select(CoT.uid, CoT.sender_uid, EUD.user_id, CoT.xml)
        .outerjoin(EUD, EUD.uid == CoT.sender_uid)
        .where(
            CoT.type == CHAT,
            or_(CoT.id > since, CoT.uid.in_(lost)),
            CoT.sender_uid != reader,
        )
        .order_by(CoT.id.desc())
        .limit(LOOK_AT)
    ).all()
    return [(uid, sender or "", user, xml) for uid, sender, user, xml in rows][::-1]


def missed(
    session: Any,  # noqa: ANN401
    phone: tuple[str, str | None],
    since: int,
    hears: Callable[[int | None], bool],
    folder: Path = FOLDER,
    given: Callable[[], list[str]] = list,
) -> list[tuple[str, str]]:
    """Return (sender, event) for each chat this phone has not had, oldest first.

    A phone that was never here has missed nothing. ``hears`` says whether it would
    have heard a user live. ``given`` returns the chats written to it since it came
    back: the broker hands over a waiting direct message at once, often before this
    looks, and it then came twice (virtual node, 2026-12-29).
    """
    uid, callsign = phone
    with _kept(uid, folder) as kept:
        # From here on the broker keeps what is sent to this phone alone.
        new, lost = kept["new"], kept["open"][:]
    if not since:
        return []
    chats: dict[str, tuple[str, str]] = {}
    stored = _stored(session, uid, since, lost)
    with _kept(uid, folder) as kept:
        # After the search, which takes a moment. The lock is the one of handed().
        had = [*kept["had"], *given()]
    for chat, sender, user, xml in stored:
        mine = to_me(xml, uid, callsign)
        # One to this phone alone waits in the broker, unless it was lost on the way
        # or the broker was started again.
        due = hears(user) if mine is None else mine and (new or chat in lost)
        if due and chat not in had:
            chats[chat] = (sender, xml)
    if len(chats) > MOST_CHATS:
        log.warning("%s missed %d chats: the newest %d", uid, len(chats), MOST_CHATS)
    due_now = list(chats)[-MOST_CHATS:]
    with _kept(uid, folder) as kept:
        # Open until confirmed: the link may end before the broker hands them over.
        kept["open"] += due_now
    return [chats[chat] for chat in due_now]
