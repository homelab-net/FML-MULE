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
"""

from __future__ import annotations

import functools
import threading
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
