"""Run OpenTAKServer's broker calls on the broker loop's own thread (FTX experimental).

Installed beside OpenTAKServer 1.8.4 as ``opentakserver.ftx_channel`` and wrapped
around each EUD connection's channel by patch-ots-position.py. That handler reads
the phone on one thread and runs pika's ``SelectConnection`` I/O loop on another,
and it calls the channel from the reading thread: it declares, binds and starts
consuming the phone's queues there. pika 1.4.4, ``IOLoop.add_callback_threadsafe``:
"NOTE: This is the only thread-safe method in IOLoop. All other manipulations of
IOLoop must be performed from the IOLoop's thread."

What that did (exercise-day soak, lab host, 2026-12-19): after phones reconnected,
a phone's channel at times had one of its two consumers missing for about a
minute, or for good, while its queues were bound, and that phone received
nothing from the others. The frames waited until the loop woke for another
reason, such as a heartbeat.

Calls that send to the broker go through ``add_callback_threadsafe`` from any
other thread, in the order made; the loop's own thread calls straight through.
Everything else (``is_open`` and the like) is the channel's own.

Two sessions for one phone (bench, two Pi 4s, 2026-12-19, BB-50). OpenTAKServer
names a phone's queues after the phone, so a phone that reconnects while its old
session still looks alive has two sessions reading the same queues: it heard 5 of
12 positions. When the old one then closed, it deleted the phone's routes, the
new session's included. ``newest_first`` and ``end_session`` fix the two halves.
"""

from __future__ import annotations

import contextlib
import functools
import socket
import ssl
import threading
import time
from collections.abc import Callable
from typing import Any

#: The channel calls OpenTAKServer 1.8.4's EUD handler makes (EudHandler.py).
CALLS = frozenset(
    {
        "basic_cancel",
        "basic_consume",
        "basic_publish",
        "close",
        "exchange_declare",
        "queue_bind",
        "queue_declare",
        "queue_unbind",
    }
)


#: Seconds a closing session may take. The broker is on this host and answers in
#: milliseconds, but not while 40 phones leave a slow Pi together: with 5 s, 17 of
#: them kept their routes (BB-112). A process that waits costs only its memory.
FINISH_S = 60


class LoopChannel:
    """A pika channel whose sending calls run on its I/O loop's thread."""

    def __init__(self, channel: Any, ioloop: Any, thread: threading.Thread) -> None:  # noqa: ANN401
        """Wrap ``channel``, whose connection's loop runs ``ioloop`` on ``thread``."""
        self._channel, self._ioloop, self._thread = channel, ioloop, thread

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401
        """Return the channel's attribute; a sending call goes through the loop."""
        attr = getattr(self._channel, name)
        if name not in CALLS:
            return attr

        def call(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
            if threading.current_thread() is self._thread:
                return attr(*args, **kwargs)
            self._ioloop.add_callback_threadsafe(
                functools.partial(attr, *args, **kwargs)
            )
            return None

        return call

    def finish(self) -> None:
        """Wait for the loop to send what is left and stop, unless it is calling."""
        if threading.current_thread() is not self._thread:
            self._thread.join(FINISH_S)


def newest_first() -> dict[str, int]:
    """Return the consumer arguments that give the newest session the messages.

    RabbitMQ, "Consumer Priorities": "consumers with a higher priority receive
    messages while they are active, with messages only going to lower priority
    consumers when the high priority consumers are blocked". Tenths of a second
    since boot: setting the clock does not reorder sessions, and it fits the
    32-bit value for six years.
    """
    return {"x-priority": int(time.monotonic() * 10)}


def hang_up(link: Any) -> None:  # noqa: ANN401
    """Make the thread that reads from this phone see the end of the connection.

    Called on the broker loop's thread. OpenTAKServer closed the session from there,
    and closing a link that is already dead raised an error that ended the broker's
    connection first: 12 of 20 phones that left together stayed "connected" (BB-102).

    The socket under the TLS layer is shut, not the layer. Python's
    ``SSLSocket.shutdown`` also drops the layer ("self._sslobj = None"), and the
    next read then returned what had arrived still encrypted. That crashed the
    reader before it could end the session, and the phone's routes stayed (BB-112).
    """
    with contextlib.suppress(OSError):
        if isinstance(link, ssl.SSLSocket):
            socket.socket.shutdown(link, socket.SHUT_RDWR)
        else:
            link.shutdown(socket.SHUT_RDWR)


def end_session(
    channel: Any,  # noqa: ANN401
    uid: str | None,
    bindings: list[dict[str, str]],
    tell: Callable[[], None],
) -> None:
    """Close a phone's session, leaving its routes if a newer session reads them.

    ``tell`` reports the phone as disconnected; it is not called while another
    session is reading the phone's queue.

    OpenTAKServer runs each connection in its own process, which ends as soon as
    the handler returns, so this returns only when the broker has been told. It
    did not at first: a phone that went silent was reported gone in two of five
    tries (virtual node, 2026-12-19, BB-59).
    """
    if not getattr(channel, "ftx_ending", False):
        # Both of the handler's threads can get here.
        channel.ftx_ending = True
        _end(channel, uid, bindings, tell)
    if isinstance(channel, LoopChannel):
        channel.finish()


def _end(
    channel: Any,  # noqa: ANN401
    uid: str | None,
    bindings: list[dict[str, str]],
    tell: Callable[[], None],
) -> None:
    """Start the steps; each waits for the broker's answer to the last."""
    if not uid:
        tell()
        channel.close()
        return
    # The broker takes one of these at a time and drops what still waits when the
    # channel closes, so each step starts from the last one's answer.
    # The direct-message routes stay, as they did before this (the close overtook
    # them): what is sent to a phone out of reach waits in its queue.
    shared = [b for b in bindings if b["queue"] == uid and b["exchange"] != "dms"]

    def unbind(left: list[dict[str, str]]) -> None:
        if not left:
            channel.close()
            return
        channel.queue_unbind(
            queue=left[0]["queue"],
            exchange=left[0]["exchange"],
            routing_key=left[0]["routing_key"],
            callback=lambda _frame: unbind(left[1:]),
        )

    def found(frame: Any) -> None:  # noqa: ANN401
        # Its own reader counts as one.
        if frame.method.consumer_count > 1:
            channel.close()
            return
        tell()
        unbind(shared)

    channel.queue_declare(queue=uid, passive=True, callback=found)
