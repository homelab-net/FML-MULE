"""Get the TAK connection service ready once, not for each phone (FTX experimental).

Installed beside OpenTAKServer 1.8.4 as ``opentakserver.ftx_warm``; the calls to it
are added by patch-ots-position.py. That service starts a process for each phone
(``EudServer(socketserver.ForkingTCPServer)``), and ``EudHandler.create_app`` then
builds the web application again in it. So every phone's process loaded the same
modules and prepared the same database queries from nothing: 4.0 s of processor
time a phone on a Pi 4 held at 600 MHz by low voltage (2026-12-27). A process
starts as a copy of its parent, so what the parent has done is done for all.

``up`` runs in the parent, once it listens and before it takes the first phone:
phones that call meanwhile wait in the kernel's queue. ``ready_app`` gives a phone's
process the parent's application. If ``up`` failed, it gives nothing and the handler
builds its own as before, so the worst case is the old speed.

No database connection crosses to a phone's process. SQLAlchemy 2.0, "Using
Connection Pools with Multiprocessing or os.fork()": the child calls
``Engine.dispose(close=False)``, "so that the new process will not touch any of the
parent process' connections".
"""

from __future__ import annotations

import gc
import logging
import select
import socket
import socketserver
import ssl
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

#: Phones the kernel holds while the service is busy. Python's socketserver
#: default is 5 (``request_queue_size``), fewer than return after a takeover.
WAITING_PHONES = 128
#: A place in the history no message has, so a search from there finds nothing.
AFTER_ALL = 2**31 - 1
#: Seconds a caller may take to say something: the TLS handshake's own limit in
#: OpenTAKServer 1.8.4 (EudHandlerSSL.setup, ``settimeout(10)``).
SPEAK_S = 10
#: The group OpenTAKServer puts a phone in that has none (EudHandler.py).
NO_GROUP = "__ANON__"
#: Not a user, a phone or a group.
NOBODY = "-"


def _first_uses(app: Any, session: Any) -> list[Callable[[], Any]]:  # noqa: ANN401
    """Return what each phone's process does first, as reads that find nothing."""
    from opentakserver import ftx_chats, ftx_presence, ftx_start_points
    from opentakserver.models.Chatrooms import Chatroom
    from opentakserver.models.EUD import EUD
    from opentakserver.models.Team import Team

    return [
        lambda: app.security.datastore.find_user(username=NOBODY),
        lambda: session.query(EUD).filter_by(uid=NOBODY).first(),
        lambda: session.query(Team).filter_by(name=NOBODY).first(),
        lambda: session.query(Chatroom).filter_by(name=NOBODY).first(),
        lambda: ftx_presence._groups(session, 0, "OUT"),
        lambda: ftx_presence._last_positions(session, NOBODY),
        lambda: ftx_presence._away(session, NOBODY, ()),
        lambda: ftx_presence._last_seen(session, NOBODY),
        lambda: ftx_presence._missed_points(session, NOBODY, AFTER_ALL),
        lambda: ftx_chats._stored(session, NOBODY, AFTER_ALL, []),
        lambda: ftx_start_points.waiting(session, AFTER_ALL, ftx_presence.removed),
    ]


def forget_absent(app: Any, session: Any) -> int:  # noqa: ANN401
    """Stop copying everyone's messages for phones that are not connected.

    A phone's process takes its routes away when the phone leaves, but not when it
    is stopped with the phone still there, as at a restart. The broker then copies
    every later message into that phone's queue (BB-112). Only the service itself
    may call this, before it takes a phone: a phone connected through another copy
    of it would go silent. Direct messages keep their route and wait for a phone.
    """
    import pika
    from opentakserver.models.EUD import EUD
    from opentakserver.models.Group import Group

    phones = [uid for (uid,) in session.query(EUD.uid)]
    groups = {NO_GROUP, *(name for (name,) in session.query(Group.name))}
    routes = [("groups", f"{name}.OUT") for name in sorted(groups)]
    login = pika.PlainCredentials(
        app.config.get("OTS_RABBITMQ_USERNAME"), app.config.get("OTS_RABBITMQ_PASSWORD")
    )
    host = app.config.get("OTS_RABBITMQ_SERVER_ADDRESS")
    broker = pika.BlockingConnection(
        pika.ConnectionParameters(host=host, credentials=login)
    )
    try:
        channel = broker.channel()
        for uid in phones:
            for exchange, key in (*routes, ("missions", "missions")):
                channel.queue_unbind(queue=uid, exchange=exchange, routing_key=key)
    finally:
        broker.close()
    return len(phones)


def up(server: Any, app: Any, db: Any) -> None:  # noqa: ANN401
    """Do once, in the parent, what every phone's process would do first."""
    if not isinstance(server, socketserver.ForkingMixIn):
        return  # only a forked process is a copy
    began = time.monotonic()
    try:
        server.socket.listen(WAITING_PHONES)
        with app.app_context():
            try:
                uses = _first_uses(app, db.session)
                for use in (lambda: forget_absent(app, db.session), *uses):
                    try:
                        use()
                    except Exception:
                        # One left cold costs each phone a little, no more.
                        db.session.rollback()
                        log.exception("one part of the warm-up failed")
            finally:
                db.session.remove()
                db.engine.dispose()
        gc.collect()
        gc.freeze()  # gc docs: "If a process will fork() without exec()"
        server.ftx_app = app
    except Exception:
        log.exception("not warmed up; each phone's process starts from nothing")
        return
    log.info("ready for phones after %.1f s", time.monotonic() - began)


def stop_if_gone(request: Any) -> None:  # noqa: ANN401
    """End this process if the caller hung up without a word.

    The nodes' own checks only see whether the port answers. For each, the handler
    connected to the broker and the database before it found nobody there. A TLS
    client speaks first, so its first byte is looked at and left where it is.
    ``SystemExit`` passes socketserver's ``except Exception``, and its ``finally``
    then closes the connection and ends the forked process.
    """
    if not isinstance(request, ssl.SSLSocket):
        return
    readable, _, _ = select.select([request], [], [], SPEAK_S)
    if not readable:
        return  # silent, but there: the handshake's limit deals with it
    try:
        # Below the TLS layer, whose own recv takes no flags.
        first = socket.socket.recv(request, 1, socket.MSG_PEEK)
    except OSError:
        first = b""
    if not first:
        raise SystemExit(0)


def ready_app(server: Any, db: Any) -> Any | None:  # noqa: ANN401
    """Return the parent's application for this process, or None if there is none."""
    app = getattr(server, "ftx_app", None)
    if app is None:
        return None
    with app.app_context():
        db.engine.dispose(close=False)
    return app
