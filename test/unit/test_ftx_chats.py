"""Tests for the chats a returning phone is given (ftx_chats.py)."""

from __future__ import annotations

import importlib.util
import json
import socket
import struct
import sys
import time
import types
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2] / "os/ftx-2027-iec"


def _load(name: str, path: Path) -> Any:  # noqa: ANN401
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ch = _load("ftx_chats", ROOT / "ftx_chats.py")
pr = _load("ftx_presence_ch", ROOT / "ftx_presence.py")
patch = _load("patch_ots_position_ch", ROOT / "patch-ots-position.py")

ME = ("PHONE-1", "ALPHA")


def _chat(uid: str, dest: str = "") -> str:
    return f'<event uid="{uid}" type="b-t-f"><detail>{dest}</detail></event>'


def _missed(
    monkeypatch: pytest.MonkeyPatch,
    folder: Path,
    rows: list[tuple[str, str, int | None, str]],
    *,
    since: int = 5,
    hears: bool = True,
) -> list[str]:
    monkeypatch.setattr(ch, "_stored", lambda *_: rows)
    got = ch.missed(None, ME, since, lambda _user: hears, folder)
    return [ch.EVENT_UID.search(xml)[1] for _sender, xml in got]


def _row(uid: str, dest: str = "") -> tuple[str, str, int, str]:
    return (uid, "PHONE-2", 2, _chat(uid, dest))


def _link(state: int = 1, unacked: int = 0, notsent: int = 0) -> Any:  # noqa: ANN401
    info = bytearray(ch.INFO_BYTES)
    info[ch.STATE_AT] = state
    struct.pack_into("I", info, ch.UNACKED_AT, unacked)
    struct.pack_into("I", info, ch.NOTSENT_AT, notsent)
    return types.SimpleNamespace(getsockopt=lambda *_: bytes(info))


def _handler(link: Any) -> Any:  # noqa: ANN401
    return types.SimpleNamespace(
        uid=ME[0],
        request=link,
    )


def _deliver(
    monkeypatch: pytest.MonkeyPatch,
    folder: Path,
    handler: Any,  # noqa: ANN401
    cot: str,
) -> None:
    note = ch.handed
    monkeypatch.setattr(ch, "handed", lambda who, what: note(who, what, folder))
    ch.deliver(handler, cot)


@pytest.fixture(autouse=True)
def _linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "TCP_INFO", 11, raising=False)


def test_missed_chats_come_once_and_oldest_first(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rows = [_row("a"), _row("b"), _row("b")]
    assert _missed(monkeypatch, tmp_path, rows) == ["a", "b"]
    handler = _handler(_link())
    ch.handed(handler, _chat("a"), tmp_path)
    ch.handed(handler, _chat("b"), tmp_path)
    ch.confirm(handler, tmp_path)
    assert _missed(monkeypatch, tmp_path, [*rows, _row("c")]) == ["c"]


def test_a_chat_the_phone_did_not_confirm_comes_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    mine = '<dest callsign="ALPHA"/>'
    _missed(monkeypatch, tmp_path, [], since=0)
    handler = _handler(_link(unacked=1))
    ch.handed(handler, _chat("dm", mine), tmp_path)
    ch.confirm(handler, tmp_path)
    # The other waits in the broker, which would make it two.
    rows = [_row("dm", mine), _row("waiting", mine)]
    assert _missed(monkeypatch, tmp_path, rows) == ["dm"]
    # Sent again, but never handed over before the link ended.
    assert _missed(monkeypatch, tmp_path, rows) == ["dm"]


def test_a_chat_that_could_not_be_written_comes_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    mine = '<dest callsign="ALPHA"/>'
    _missed(monkeypatch, tmp_path, [], since=0)
    link = _link(state=7)

    def broken(_data: bytes) -> int:
        raise BrokenPipeError

    link.send = broken
    handler = _handler(link)
    with pytest.raises(BrokenPipeError):  # the server still hangs up
        _deliver(monkeypatch, tmp_path, handler, _chat("dm", mine))
    ch.confirm(handler, tmp_path)
    assert _missed(monkeypatch, tmp_path, [_row("dm", mine)]) == ["dm"]


def test_a_chat_is_confirmed_without_another_word_from_the_phone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(ch, "CONFIRM_S", 0.0)
    _missed(monkeypatch, tmp_path, [], since=0)
    handler = _handler(_link())
    handler.request.send = lambda _data: 1
    _deliver(monkeypatch, tmp_path, handler, _chat("a"))
    end = time.monotonic() + 5
    while handler.ftx_handed and time.monotonic() < end:
        time.sleep(0.01)
    assert _missed(monkeypatch, tmp_path, [_row("a")]) == []


def test_a_phone_that_is_back_before_its_old_link_ended_gets_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The old link is given up only after a minute, and must not undo it then."""
    mine = '<dest callsign="ALPHA"/>'
    _missed(monkeypatch, tmp_path, [], since=0)
    old, new = _handler(_link(unacked=9)), _handler(_link())
    ch.handed(old, _chat("dm", mine), tmp_path)
    rows = [_row("dm", mine)]
    assert _missed(monkeypatch, tmp_path, rows) == ["dm"]
    ch.handed(new, _chat("dm", mine), tmp_path)
    ch.confirm(new, tmp_path)
    ch.confirm(old, tmp_path)
    assert _missed(monkeypatch, tmp_path, rows) == []


def test_direct_chats_come_from_the_history_after_the_node_restarted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rows = [
        _row("by-callsign", '<dest callsign="ALPHA"/>'),
        _row("by-uid", '<dest uid="PHONE-1"/>'),
        _row("others", '<dest callsign="BRAVO"/>'),
    ]
    assert _missed(monkeypatch, tmp_path, rows) == ["by-callsign", "by-uid"]


def test_a_new_phone_leaves_its_direct_chats_to_the_broker(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Its first visit has nothing to give, but must be known at the second."""
    assert _missed(monkeypatch, tmp_path, [_row("old")], since=0) == []
    rows = [_row("dm", '<dest callsign="ALPHA"/>')]
    assert _missed(monkeypatch, tmp_path, rows) == []


def test_a_phone_is_not_given_what_it_would_not_have_heard(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rows = [_row("a"), _row("b", '<dest callsign="BRAVO"/>')]
    assert _missed(monkeypatch, tmp_path, rows, hears=False) == []


def test_the_newest_chats_are_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    rows = [_row(str(n)) for n in range(ch.MOST_CHATS + 3)]
    got = _missed(monkeypatch, tmp_path, rows)
    assert got == [str(n) for n in range(3, ch.MOST_CHATS + 3)]
    assert ME[0] in caplog.text


@pytest.mark.parametrize(
    ("link", "received"),
    [
        (_link(), True),
        (_link(unacked=1), False),
        (_link(notsent=9), False),
        (_link(state=7), False),
        (types.SimpleNamespace(getsockopt=lambda *_: b""), False),
    ],
)
def test_only_an_acknowledged_link_counts(link: Any, received: bool) -> None:  # noqa: ANN401
    assert ch.all_received(link) is received


@pytest.mark.skipif(sys.platform != "linux", reason="Linux only")
def test_the_kernel_says_when_the_other_end_has_it() -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        with socket.create_connection(server.getsockname()) as near:
            far, _ = server.accept()
            with far:
                near.sendall(b"hello")
                far.recv(5)
                assert ch.all_received(near)
                # Nobody reads: what does not fit stays unsent.
                near.setblocking(False)
                with pytest.raises(BlockingIOError):
                    while True:
                        near.send(b"x" * 65536)
                assert not ch.all_received(near)


def test_only_chats_are_noted(tmp_path: Path) -> None:
    handler = _handler(_link())
    ch.handed(handler, '<event uid="p" type="a-f-G"/>', tmp_path)
    ch.handed(handler, '<event type="b-t-f" uid="a&amp;b"/>', tmp_path)
    assert handler.ftx_handed == ["a&b"]


def _show(monkeypatch: pytest.MonkeyPatch, *, gateway: bool) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []
    fake = types.ModuleType("opentakserver")
    fake.ftx_chats = types.SimpleNamespace(
        missed=lambda _s, _me, _since, hears, given: (
            [("PHONE-2", "<x/>")] if hears(2) else []
        ),
    )
    monkeypatch.setitem(sys.modules, "opentakserver", fake)
    monkeypatch.setattr(pr, "_is_gateway", lambda *_: gateway)
    monkeypatch.setattr(pr, "_last_seen", lambda *_: 5)
    monkeypatch.setattr(pr, "_groups", lambda *_: set())
    handler = types.SimpleNamespace(
        uid=ME[0],
        callsign=ME[1],
        user=None,
        rabbit_channel=types.SimpleNamespace(
            basic_publish=lambda **kw: sent.append(kw)
        ),
    )
    assert pr.show_chats(handler, None) == len(sent)
    return sent


def test_a_phone_is_sent_them_and_the_lora_gateway_is_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (sent,) = _show(monkeypatch, gateway=False)
    assert sent["exchange"] == "" and sent["routing_key"] == ME[0]
    assert json.loads(sent["body"]) == {"uid": "PHONE-2", "cot": "<x/>"}
    assert _show(monkeypatch, gateway=True) == []


def test_the_server_calls_it_and_the_installer_brings_it() -> None:
    assert (patch.WRITTEN, patch.WRITTEN_NOTED) in patch.REPLACEMENTS
    install = (ROOT / "install.sh").read_text()
    assert install.index("ftx_chats.py") < install.index("\n  ots_patch\n")
    unit = (ROOT / "templates/units/eud_handler_ssl.service").read_text()
    assert f"RuntimeDirectory={ch.FOLDER.name}\n" in unit
    assert "RuntimeDirectoryPreserve=restart\n" in unit
    # The addresses go at a restart; the dot keeps the chats' files.
    assert f"rm -f {ch.FOLDER}/[0-9]*" in unit
    assert ch._file("PHONE-1", ch.FOLDER).name.startswith(".chats.")


def test_a_direct_chat_the_broker_already_gave_is_not_sent_twice(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The broker hands it over when the phone connects, before this looks."""
    mine = '<dest callsign="ALPHA"/>'
    _missed(monkeypatch, tmp_path, [], since=0)
    handler = _handler(_link(unacked=1))
    ch.handed(handler, _chat("dm", mine), tmp_path)
    rows = [_row("dm", mine), _row("all")]
    monkeypatch.setattr(ch, "_stored", lambda *_: rows)
    got = ch.missed(
        None, ME, 5, lambda _user: True, tmp_path, lambda: handler.ftx_handed
    )
    assert [ch.EVENT_UID.search(xml)[1] for _, xml in got] == ["all"]
