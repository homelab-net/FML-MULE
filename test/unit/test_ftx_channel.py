"""Tests for broker calls kept on the loop's thread (os/ftx-2027-iec/ftx_channel.py)."""

from __future__ import annotations

import contextlib
import importlib.util
import queue
import socket
import ssl
import subprocess
import threading
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace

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


class _Broker:
    """A channel that answers a passive declare with each queue's readers."""

    def __init__(self, readers: dict[str, int]) -> None:
        self.readers, self.unbound, self.closed = readers, [], 0

    def queue_declare(self, queue: str, passive: bool, callback: object) -> None:
        assert passive  # looks, never creates
        method = SimpleNamespace(consumer_count=self.readers[queue])
        callback(SimpleNamespace(method=method))  # type: ignore[operator]

    def queue_unbind(
        self, queue: str, exchange: str, routing_key: str, callback: object
    ) -> None:
        assert not self.closed  # the broker drops what waits at the close
        self.unbound.append((queue, exchange, routing_key))
        callback(None)  # type: ignore[operator]

    def close(self) -> None:
        self.closed += 1


BINDINGS = [
    {"queue": "UID", "exchange": "groups", "routing_key": "__ANON__.OUT"},
    {"queue": "UID", "exchange": "missions", "routing_key": "missions"},
    {"queue": "UID", "exchange": "dms", "routing_key": "UID"},
    {"queue": "CALL", "exchange": "dms", "routing_key": "CALL"},
]


def test_the_last_session_of_a_phone_removes_its_routes() -> None:
    broker, told = _Broker({"UID": 1, "CALL": 1}), []
    fc.end_session(broker, "UID", BINDINGS, lambda: told.append(1))
    # Direct messages to a phone out of reach wait in its queue.
    assert [e for _, e, _ in broker.unbound] == ["groups", "missions"]
    assert told == [1] and broker.closed == 1


def test_an_old_session_leaves_the_routes_a_newer_one_reads() -> None:
    """BB-50: closing the old session silenced the phone's new one."""
    broker, told = _Broker({"UID": 2, "CALL": 2}), []
    fc.end_session(broker, "UID", BINDINGS, lambda: told.append(1))
    assert broker.unbound == [] and told == [] and broker.closed == 1
    fc.end_session(broker, "UID", BINDINGS, lambda: told.append(1))
    assert broker.closed == 1  # the handler's other thread got here too


def test_a_session_that_never_named_a_phone_just_closes() -> None:
    broker, told = _Broker({}), []
    fc.end_session(broker, None, [], lambda: told.append(1))
    assert broker.closed == 1 and told == [1]


def test_a_newer_session_outranks_an_older_one_and_fits_the_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ranks = []
    for since_boot in (90.0, 91.0, 86_400.0 * 365):
        monkeypatch.setattr(fc.time, "monotonic", lambda at=since_boot: at)
        ranks.append(fc.newest_first()["x-priority"])
    assert ranks == sorted(set(ranks)) and ranks[-1] < 2**31


def test_a_session_ends_only_once_the_broker_has_been_told() -> None:
    """The connection's process exits when end_session returns (BB-59)."""
    import queue
    import time

    work: queue.Queue = queue.Queue()
    loop = SimpleNamespace(add_callback_threadsafe=work.put)

    def run() -> None:
        while (job := work.get()) is not None:
            time.sleep(0.05)  # the broker's answer takes a moment
            job()

    class Slow:
        def queue_declare(self, callback: object, **_: object) -> None:
            count = SimpleNamespace(method=SimpleNamespace(consumer_count=1))
            work.put(lambda: callback(count))  # type: ignore[operator]

        def queue_unbind(self, callback: object, **_: object) -> None:
            work.put(lambda: callback(None))  # type: ignore[operator]

        def close(self) -> None:
            work.put(None)  # closing the connection stops the loop

    thread = threading.Thread(target=run)
    thread.start()
    told: list[int] = []
    channel = fc.LoopChannel(Slow(), loop, thread)
    fc.end_session(channel, "UID", BINDINGS, lambda: told.append(1))
    assert told == [1] and not thread.is_alive()
    # The loop's own thread must not wait for itself.
    own = fc.LoopChannel(Slow(), loop, threading.current_thread())
    own.finish()


def test_a_failed_write_wakes_the_reader_and_raises_nothing() -> None:
    """Everyone is told when a phone that is being written to leaves (BB-102)."""
    import socket

    near, far = socket.socketpair()
    read: list[bytes] = []
    reader = threading.Thread(target=lambda: read.append(near.recv(10)))
    reader.start()
    fc.hang_up(near)
    reader.join(5)
    assert read == [b""]
    near.close()
    fc.hang_up(near)  # already dead
    far.close()


def _tls_pair(folder: Path) -> tuple[ssl.SSLSocket, ssl.SSLSocket]:
    cert, key = folder / "cert.pem", folder / "key.pem"
    subprocess.run(  # noqa: S603 - fixed arguments
        [  # noqa: S607 - the test machine's own openssl
            "openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt",
            "ec_paramgen_curve:prime256v1", "-nodes", "-subj", "/CN=test",
            "-days", "1", "-keyout", str(key), "-out", str(cert),
        ],
        check=True,
        capture_output=True,
    )  # fmt: skip
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)
    client = ssl.create_default_context(cafile=str(cert))
    client.check_hostname = False
    near, far = socket.socketpair()
    link = server.wrap_socket(near, server_side=True, do_handshake_on_connect=False)
    greeting = threading.Thread(target=link.do_handshake)
    greeting.start()
    phone = client.wrap_socket(far)
    greeting.join(5)
    return link, phone


def test_a_hang_up_never_shows_the_reader_encrypted_bytes(tmp_path: Path) -> None:
    """BB-112: they crashed the reader, and the phone's routes stayed for a day."""
    link, phone = _tls_pair(tmp_path)
    phone.sendall(b"<event/>")
    fc.hang_up(link)
    read = []
    # EudHandler.handle reads until nothing comes or recv fails ("except
    # Exception ... break"); both end the session as they should.
    with contextlib.suppress(OSError):
        while part := link.recv(100):
            read.append(part)
    assert b"".join(read) in (b"<event/>", b"")
    link.close()
    phone.close()


def test_a_loop_stuck_sending_to_a_phone_that_left_still_ends_its_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BB-112: 9 of 23 phones kept their routes when the Wi-Fi stopped under them."""
    monkeypatch.setattr(fc, "FINISH_S", 3)
    link, phone = _tls_pair(tmp_path)
    work: queue.Queue = queue.Queue()
    broker, told, stuck = _Broker({"UID": 1}), [], threading.Event()

    def send_on() -> None:  # as EudHandler.on_message: nobody reads the other end
        stuck.set()
        with contextlib.suppress(OSError):
            while True:
                link.send(b"x" * 65536)

    def run() -> None:
        while not broker.closed:
            work.get()()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    work.put(send_on)
    assert stuck.wait(2)
    time.sleep(0.2)
    loop = SimpleNamespace(add_callback_threadsafe=work.put)
    channel = fc.LoopChannel(broker, loop, thread)
    fc.hang_up(link)  # what patch-ots-position.py puts first
    fc.end_session(channel, "UID", BINDINGS, lambda: told.append(1))
    assert [e for _, e, _ in broker.unbound] == ["groups", "missions"]
    assert told == [1]
    phone.close()
