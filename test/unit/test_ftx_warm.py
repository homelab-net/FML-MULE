"""Tests for getting ready once for every phone (os/ftx-2027-iec/ftx_warm.py)."""

from __future__ import annotations

import contextlib
import importlib.util
import socket
import socketserver
import ssl
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2] / "os/ftx-2027-iec"


def _load(name: str, path: Path) -> object:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


warm = _load("ftx_warm", ROOT / "ftx_warm.py")
patch = _load("patch_ots_position_warm", ROOT / "patch-ots-position.py")


class Forking(socketserver.ForkingMixIn):
    """A server that starts a process for each phone, without a network."""

    def __init__(self, did: list[str]) -> None:
        """Note in ``did`` what is asked of it."""
        self.socket = SimpleNamespace(listen=lambda n: did.append(f"listen {n}"))


class App:
    """A web application, as far as the warm-up looks."""

    def app_context(self) -> contextlib.AbstractContextManager[None]:
        """Stand in for Flask's."""
        return contextlib.nullcontext()


def database(did: list[str]) -> SimpleNamespace:
    def dispose(close: bool = True) -> None:
        did.append(f"dispose close={close}")

    session = SimpleNamespace(
        rollback=lambda: did.append("rollback"), remove=lambda: did.append("remove")
    )
    return SimpleNamespace(session=session, engine=SimpleNamespace(dispose=dispose))


REAL_FORGET = warm.forget_absent


def test_a_start_ends_the_routes_of_phones_that_are_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BB-112: each kept a copy of every message for a day."""
    ended: list[tuple[str, str, str]] = []
    closed: list[bool] = []
    channel = SimpleNamespace(
        queue_unbind=lambda queue, exchange, routing_key: ended.append(
            (queue, exchange, routing_key)
        )
    )
    broker = SimpleNamespace(channel=lambda: channel, close=lambda: closed.append(True))
    pika = SimpleNamespace(
        PlainCredentials=lambda *_a: None,
        ConnectionParameters=lambda **_k: None,
        BlockingConnection=lambda _p: broker,
    )
    empty = SimpleNamespace()
    for name, module in {
        "pika": pika,
        "opentakserver": empty,
        "opentakserver.models": empty,
        "opentakserver.models.EUD": SimpleNamespace(EUD=SimpleNamespace(uid="uid")),
        "opentakserver.models.Group": SimpleNamespace(Group=SimpleNamespace(name="g")),
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    rows = {"uid": [("phone-1",), ("phone-2",)], "g": [("Blue",)]}
    app, session = SimpleNamespace(config={}), SimpleNamespace(query=rows.get)
    assert REAL_FORGET(app, session) == 2
    group_routes = [("groups", "Blue.OUT"), ("groups", "__ANON__.OUT")]
    # No direct-message route is among them.
    assert ended == [
        (phone, *route)
        for phone in ("phone-1", "phone-2")
        for route in (*group_routes, ("missions", "missions"))
    ]
    assert closed == [True]


@pytest.fixture(autouse=True)
def _alone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(warm, "forget_absent", lambda _app, _session: 0)


@pytest.fixture(autouse=True)
def _no_freeze(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(warm.gc, "freeze", lambda: None)


def test_every_phone_gets_the_parents_application_and_no_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    did: list[str] = []
    server, app, db = Forking(did), App(), database(did)
    monkeypatch.setattr(warm, "_first_uses", lambda _a, _s: [lambda: did.append("use")])
    warm.up(server, app, db)
    assert did == ["listen 128", "use", "remove", "dispose close=True"]
    assert warm.ready_app(server, db) is app
    assert did[-1] == "dispose close=False"  # the parent's stay open for others


def test_one_failed_part_does_not_lose_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    did: list[str] = []
    server, db = Forking(did), database(did)
    parts = [lambda: 1 / 0, lambda: did.append("use")]
    monkeypatch.setattr(warm, "_first_uses", lambda _a, _s: parts)
    warm.up(server, App(), db)
    assert did[1:3] == ["rollback", "use"]
    assert warm.ready_app(server, db) is not None


def test_a_failed_warm_up_leaves_the_old_way(monkeypatch: pytest.MonkeyPatch) -> None:
    did: list[str] = []
    server, db = Forking(did), database(did)

    def broken(_app: object, _session: object) -> list[object]:
        raise ImportError("no such module")

    monkeypatch.setattr(warm, "_first_uses", broken)
    warm.up(server, App(), db)
    assert warm.ready_app(server, db) is None
    assert did[-1] == "dispose close=True"  # nothing for a phone's process to share


def test_a_server_that_does_not_fork_is_left_alone() -> None:
    server = SimpleNamespace()
    warm.up(server, App(), database([]))
    assert warm.ready_app(server, database([])) is None


HANDLER = """class EudHandler:
    def setup(self):
        self.create_app()

        # RabbitMQ
"""
MAIN = """def main():
    try:
        socket_server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down server")
"""


def test_the_patches_apply_once_and_refuse_other_source() -> None:
    for change, source in ((patch.patch_warm, HANDLER), (patch.patch_main, MAIN)):
        out = change(source)
        assert "ftx_warm" in out
        compile(out, "synthetic.py", "exec")
        assert change(out) == out
        with pytest.raises(ValueError, match="differs"):
            change("class Other: pass\n")


@pytest.mark.parametrize("ready", [object(), None])
def test_the_handler_builds_its_own_only_without_a_ready_one(
    ready: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready_one = SimpleNamespace(
        ready_app=lambda _s, _d: ready, stop_if_gone=lambda _request: None
    )
    ots = SimpleNamespace(ftx_warm=ready_one)
    monkeypatch.setitem(sys.modules, "opentakserver", ots)
    monkeypatch.setitem(sys.modules, "opentakserver.ftx_warm", ots.ftx_warm)
    scope: dict = {"db": None}
    exec(compile(patch.patch_warm(HANDLER), "synthetic.py", "exec"), scope)  # noqa: S102
    handler, built = scope["EudHandler"](), []
    handler.server, handler.request = None, None
    handler.create_app = lambda: built.append(1)
    handler.setup()
    assert built == ([] if ready else [1])
    assert not ready or handler.app is ready


def _accepted(call: object) -> ssl.SSLSocket:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    with socket.create_server(("127.0.0.1", 0)) as listening:
        tls = context.wrap_socket(
            listening, server_side=True, do_handshake_on_connect=False
        )
        caller = socket.create_connection(tls.getsockname())
        threading.Thread(target=call, args=(caller,)).start()
        taken, _ = tls.accept()
        tls.close()
    return taken


def test_a_port_check_ends_before_any_work() -> None:
    with _accepted(lambda c: c.close()) as taken, pytest.raises(SystemExit):
        warm.stop_if_gone(taken)


def test_a_phone_that_speaks_keeps_its_first_byte() -> None:
    with _accepted(lambda c: (time.sleep(0.2), c.sendall(b"hello"))) as taken:
        warm.stop_if_gone(taken)
        assert socket.socket.recv(taken, 5) == b"hello"


def test_a_silent_caller_is_left_to_the_handshake(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(warm, "SPEAK_S", 0.1)
    held = []
    with _accepted(held.append) as taken:
        warm.stop_if_gone(taken)
    held[0].close()


def test_the_installer_puts_it_beside_the_server() -> None:
    install = (ROOT / "install.sh").read_text()
    assert 'install -m 0644 "$HERE/ftx_warm.py" "$site/ftx_warm.py"' in install
