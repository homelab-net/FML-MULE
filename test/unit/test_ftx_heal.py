"""Tests for os/ftx-2027-iec/ftx_heal.py: restart a TAK process that stopped answering.

The probes are exercised against real local sockets: a TLS server that answers
with an alert, one that accepts a connection and then says nothing (a process
that is running but stuck), an HTTP server that answers 404, and a closed port.
SIMULATED: no OpenTAKServer and no systemd.
"""

from __future__ import annotations

import http.server
import importlib.util
import json
import socket
import ssl
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ftx_heal", ROOT / "os" / "ftx-2027-iec" / "ftx_heal.py"
)
assert _spec is not None and _spec.loader is not None
heal = importlib.util.module_from_spec(_spec)
sys.modules["ftx_heal"] = heal
_spec.loader.exec_module(heal)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def stuck() -> Iterator[int]:
    """Listen on a port whose process accepts connections and never answers."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(8)
        yield s.getsockname()[1]


@pytest.fixture
def tls_server(tmp_path: Path) -> Iterator[int]:
    """Serve TLS wanting a client certificate, as eud_handler_ssl does."""
    key, crt = tmp_path / "k.pem", tmp_path / "c.pem"
    subprocess.run(  # noqa: S603 - fixed argv, a throwaway lab-only certificate
        ["/usr/bin/openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt",
         "ec_paramgen_curve:P-256", "-nodes", "-keyout", str(key), "-out",
         str(crt), "-days", "1", "-subj", "/CN=lab-only"],
        check=True, capture_output=True,
    )  # fmt: skip
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(crt, key)
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(crt)
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)

    def serve() -> None:
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            try:
                with ctx.wrap_socket(conn, server_side=True):
                    pass
            except (ssl.SSLError, OSError):
                pass

    threading.Thread(target=serve, daemon=True).start()
    yield srv.getsockname()[1]
    srv.close()


def test_a_tls_server_answers_even_when_it_refuses_the_probe(tls_server: int) -> None:
    assert heal.tls_answers("127.0.0.1", tls_server, 5)()


def test_a_stuck_process_and_a_closed_port_do_not_answer(stuck: int) -> None:
    assert not heal.tls_answers("127.0.0.1", stuck, 1)()
    assert not heal.http_answers(f"http://127.0.0.1:{stuck}/", 1)()
    assert not heal.tls_answers("127.0.0.1", free_port(), 1)()
    assert not heal.http_answers(f"http://127.0.0.1:{free_port()}/", 1)()


def test_any_http_status_is_an_answer() -> None:
    class NotFound(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_error(404)

        def log_message(self, *_: object) -> None:
            """Quiet."""

    srv = http.server.HTTPServer(("127.0.0.1", 0), NotFound)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert heal.http_answers(f"http://127.0.0.1:{srv.server_port}/", 5)()
    finally:
        srv.shutdown()


def test_restart_only_after_three_silent_runs_past_startup(tmp_path: Path) -> None:
    answers = {"ok": True}
    w = heal.Watched("ots.service", "TAK", lambda: answers["ok"])
    state = tmp_path / "heal.json"
    up: dict[str, float | None] = {"ots.service": heal.STARTUP_GRACE_S + 1}
    restarted: list[str] = []

    def run() -> str:
        return heal.run_once(state, [w], up.get, restarted.append)["ots.service"]

    assert run() == "answers"
    answers["ok"] = False
    assert run() == "no answer (1 of 3)"
    assert run() == "no answer (2 of 3)"
    assert run() == "restarted" and restarted == ["ots.service"]
    saved = json.loads(state.read_text())
    assert saved["restarts"][0]["unit"] == "ots.service"
    assert saved["fails"]["ots.service"] == 0  # counting starts again
    # Still starting: its silence is not held against it.
    up["ots.service"] = 30
    assert run() == "starting" and restarted == ["ots.service"]
    # Not active at all: systemd's own Restart= owns that case.
    up["ots.service"] = None
    assert run() == "left to systemd" and restarted == ["ots.service"]


def test_one_answer_resets_the_count(tmp_path: Path) -> None:
    seq = iter([False, False, True, False, False])
    w = heal.Watched("ots.service", "TAK", lambda: next(seq))
    restarted: list[str] = []
    for _ in range(5):
        heal.run_once(tmp_path / "h.json", [w], lambda _u: 999.0, restarted.append)
    assert restarted == []


def test_only_the_last_restarts_are_kept(tmp_path: Path) -> None:
    w = heal.Watched("ots.service", "TAK", lambda: False)
    for _ in range(heal.FAILS_BEFORE_RESTART * (heal.KEEP_RESTARTS + 5)):
        heal.run_once(tmp_path / "h.json", [w], lambda _u: 999.0, lambda _u: None)
    saved = json.loads((tmp_path / "h.json").read_text())
    assert len(saved["restarts"]) == heal.KEEP_RESTARTS


def test_the_tak_host_runs_it_and_watches_both_tak_ports() -> None:
    units = {w.unit for w in heal.watched()}
    assert units == {"eud_handler_ssl.service", "opentakserver.service"}


def test_a_broker_newer_than_the_tak_server_restarts_the_tak_server(
    tmp_path: Path,
) -> None:
    # Soak, 2026-12-18: after RabbitMQ restarted, phones already connected got
    # nothing until they reconnected, because OpenTAKServer's connection
    # handler never reconnects to the broker.
    state = tmp_path / "heal.json"
    restarted: list[str] = []
    up: dict[str, float | None] = {
        heal.BROKER_UNIT: 600.0,
        heal.TAK_UNIT: 590.0,  # started after the broker, as at boot
    }
    assert heal.run_once(state, [], up.get, restarted.append) == {}
    up[heal.BROKER_UNIT] = 20.0  # the broker restarted 20 s ago
    done = heal.run_once(state, [], up.get, restarted.append)
    assert done == {heal.BROKER_UNIT: "restarted"}
    assert restarted == [heal.TAK_UNIT]
    saved = json.loads(state.read_text())
    assert saved["restarts"][-1]["label"] == heal.BROKER_LABEL


def test_a_broker_or_server_that_is_down_is_left_to_systemd() -> None:
    assert not heal.broker_restarted(None, 500.0)
    assert not heal.broker_restarted(20.0, None)
    assert not heal.broker_restarted(600.0, 590.0)
    assert heal.broker_restarted(20.0, 590.0)


def test_the_restarted_server_is_not_probed_in_the_same_run(tmp_path: Path) -> None:
    w = heal.Watched(heal.TAK_UNIT, "TAK", lambda: False)
    up: dict[str, float | None] = {heal.BROKER_UNIT: 20.0, heal.TAK_UNIT: 999.0}
    restarted: list[str] = []
    done = heal.run_once(tmp_path / "h.json", [w], up.get, restarted.append)
    assert heal.TAK_UNIT not in done and restarted == [heal.TAK_UNIT]
