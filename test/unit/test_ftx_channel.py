"""Tests for broker calls kept on the loop's thread (os/ftx-2027-iec/ftx_channel.py)."""

from __future__ import annotations

import importlib.util
import threading
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fc = _load("ftx_channel", ROOT / "ftx_channel.py")


class _Channel:
    """Records which thread made each call."""

    is_open = True

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, tuple]] = []

    def queue_bind(self, **kwargs: object) -> str:
        self.calls.append(
            ("queue_bind", threading.current_thread().name, tuple(kwargs))
        )
        return "bound"

    def basic_consume(self, **kwargs: object) -> str:
        self.calls.append(("basic_consume", threading.current_thread().name, ()))
        return "ctag"

    def add_on_close_callback(self, _cb: object) -> str:
        return "direct"


class _Loop:
    """Stands in for pika's IOLoop: callbacks run later, on its own thread."""

    def __init__(self) -> None:
        self.queued: list = []

    def add_callback_threadsafe(self, cb: object) -> None:
        self.queued.append(cb)


def test_calls_from_another_thread_wait_for_the_loop_in_order() -> None:
    channel, loop = _Channel(), _Loop()
    thread = threading.Thread(name="loop")
    wrapped = fc.LoopChannel(channel, loop, thread)
    assert wrapped.queue_bind(queue="u", exchange="groups") is None
    assert wrapped.basic_consume(queue="u") is None
    assert channel.calls == []  # nothing touched the channel from this thread
    assert wrapped.is_open is True
    assert wrapped.add_on_close_callback(None) == "direct"
    runner = threading.Thread(target=lambda: [cb() for cb in loop.queued], name="loop")
    wrapped._thread = runner
    runner.start()
    runner.join()
    assert [(c[0], c[1]) for c in channel.calls] == [
        ("queue_bind", "loop"),
        ("basic_consume", "loop"),
    ]


def test_the_loop_thread_calls_straight_through() -> None:
    channel = _Channel()
    here = threading.current_thread()
    wrapped = fc.LoopChannel(channel, _Loop(), here)
    assert wrapped.queue_bind(queue="u") == "bound"
    assert channel.calls[0][1] == here.name


def test_a_real_pika_loop_runs_the_call_at_once() -> None:
    """With pika's own IOLoop asleep in its poller, the call runs on its thread."""
    select = pytest.importorskip("pika.adapters.select_connection")
    ioloop = select.IOLoop()
    loop_thread = threading.Thread(target=ioloop.start, name="pika-loop")
    loop_thread.start()
    try:
        channel = _Channel()
        ran = threading.Event()
        original = channel.basic_consume

        def consume(**kwargs: object) -> str:
            ran.set()
            return original(**kwargs)

        channel.basic_consume = consume  # type: ignore[method-assign]
        fc.LoopChannel(channel, ioloop, loop_thread).basic_consume(queue="u")
        assert ran.wait(2)
        assert channel.calls[0][1] == "pika-loop"
    finally:
        ioloop.add_callback_threadsafe(ioloop.stop)
        loop_thread.join(5)
