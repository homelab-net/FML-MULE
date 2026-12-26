"""The load run counts what is missing, and excuses only what it should."""

from __future__ import annotations

import socket
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "ftx-2027-iec"))

import live_picture_run as live
import load_run


def three() -> load_run.Tally:
    tally = load_run.Tally({"ann", "bob", "cy"})
    for who in ("ann", "bob", "cy"):
        tally.connected(who, 0)
        tally.hears(who, 0)
    return tally


def test_a_message_everyone_got_passes_and_a_missing_one_fails() -> None:
    tally = three()
    tally.message("m1", "ann", 10)
    tally.heard("bob", "m1", 10.2)
    tally.heard("bob", "m1", 10.3)  # a repeat counts once
    tally.heard("cy", "m1", 10.4)
    tally.sweep(26)
    assert tally.result()["ok"]
    tally.message("m2", "ann", 30)
    tally.heard("bob", "m2", 30.2)
    tally.sweep(30 + load_run.MESSAGE_S + 1)
    told = tally.result()
    assert (told["deliveries_due"], told["deliveries_lost"]) == (4, 1)
    assert told["lost_first"][0][0] == "cy"
    assert not told["ok"]


def test_a_phone_the_server_does_not_know_yet_is_timed_not_blamed() -> None:
    tally = three()
    tally.connected("cy", 10)
    tally.message("m1", "ann", 12)
    tally.heard("bob", "m1", 12.1)
    tally.seen("cy", "ann", 14)
    tally.sweep(40)
    told = tally.result()
    assert (told["deliveries_due"], told["deliveries_lost"]) == (1, 0)
    assert told["slowest_start_s"] == 4
    tally.message("m2", "ann", 41)  # known now, so this one counts
    tally.heard("bob", "m2", 41.1)
    tally.sweep(60)
    assert tally.result()["deliveries_lost"] == 1


def test_a_phone_that_was_moved_is_excused_and_one_cut_off_is_not() -> None:
    tally = three()
    tally.message("m1", "ann", 10)
    tally.heard("bob", "m1", 10.1)
    tally.cut("cy", 11, meant=True)
    tally.sweep(40)
    assert tally.result()["ok"]
    assert tally.result()["moves"] == 1
    tally.cut("bob", 41, meant=False)
    assert tally.result()["cut_off"] == 1
    assert not tally.result()["ok"]


def test_a_position_that_never_comes_is_a_gap() -> None:
    tally = three()
    tally.message("m1", "ann", 2)
    tally.heard("bob", "m1", 2.1)
    tally.heard("cy", "m1", 2.1)
    for at in range(0, 100, 10):
        for who, sender in (("ann", "bob"), ("bob", "ann"), ("ann", "cy")):
            tally.seen(who, sender, at)
    tally.sweep(load_run.GAP_S + 1)
    assert tally.result()["longest_gap_s"] > load_run.GAP_S
    assert not tally.result()["ok"]


def test_people_are_deleted_when_the_run_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    deleted: list[str] = []
    monkeypatch.setattr(
        load_run.onboarding, "clean_up", lambda _b, _p, prefix: deleted.append(prefix)
    )

    def broken(*_: object) -> list[bytes]:
        raise RuntimeError("no")

    monkeypatch.setattr(load_run, "sign_up", broken)
    secret = tmp_path / "pw"
    secret.write_text("PW=x")
    monkeypatch.setattr(sys, "argv", ["load_run.py", "--password-file", str(secret)])
    with pytest.raises(RuntimeError):
        load_run.main()
    assert deleted == [load_run.PREFIX] * 2


def free_port() -> int:
    """Return a port for the relay. Ask while the server holds its own.

    Asked before, the server was once given the same one (GitHub, 2026-12-26).
    """
    with socket.create_server(("127.0.0.1", 0)) as spare:
        return int(spare.getsockname()[1])


def test_the_relay_hangs_up_when_the_server_takes_no_more(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A phone whose data cannot be passed on is told, not left waiting."""

    class Stuck(socket.socket):
        def sendall(self, *_: object) -> None:
            raise TimeoutError("timed out")

    real = socket.create_connection
    with socket.create_server(("127.0.0.1", 0)) as server:
        target, port = server.getsockname(), free_port()
        monkeypatch.setattr(
            live.socket,
            "create_connection",
            lambda address, timeout: Stuck(
                fileno=real(address, timeout=timeout).detach()
            ),
        )
        thread = threading.Thread(
            target=live.relay, args=(("127.0.0.1", port), target, 3), daemon=True
        )
        thread.start()
        time.sleep(0.3)
        with real(("127.0.0.1", port), timeout=2) as phone:
            phone.sendall(b"hello")
            assert phone.recv(1) == b""
        thread.join(6)
    assert not thread.is_alive()


def test_the_relay_outlives_a_server_it_cannot_reach(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One failed connection must not end the relay for everyone after it."""
    real, tries = socket.create_connection, []

    def connect(address: tuple[str, int], timeout: float) -> socket.socket:
        tries.append(address)
        if len(tries) == 1:
            raise TimeoutError("timed out")
        return real(address, timeout=timeout)

    with socket.create_server(("127.0.0.1", 0)) as server:
        target, port = server.getsockname(), free_port()
        monkeypatch.setattr(live.socket, "create_connection", connect)
        thread = threading.Thread(
            target=live.relay, args=(("127.0.0.1", port), target, 4), daemon=True
        )
        thread.start()
        time.sleep(0.3)
        with real(("127.0.0.1", port), timeout=3) as first:
            assert first.recv(1) == b"", "the phone is told, so it tries again"
        with real(("127.0.0.1", port), timeout=3) as second:
            server.settimeout(3)
            far, _ = server.accept()
            with far:
                second.sendall(b"hello")
                far.settimeout(3)
                assert far.recv(5) == b"hello"
        thread.join(6)
    assert not thread.is_alive()
