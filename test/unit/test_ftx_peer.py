"""Tests for two TAK hosts comparing takeover numbers (ftx_peer.py, BB-68)."""

from __future__ import annotations

import base64
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "ftx_peer", ROOT / "os" / "ftx-2027-iec" / "ftx_peer.py"
)
assert spec is not None and spec.loader is not None
peer = importlib.util.module_from_spec(spec)
sys.modules["ftx_peer"] = peer
spec.loader.exec_module(peer)

KEY = peer.peer_key(base64.b64encode(b"k" * 32).decode())
WRONG = peer.peer_key(base64.b64encode(b"w" * 32).decode())
MAC_A = bytes.fromhex("02aa00000101")
MAC_B = bytes.fromhex("02aa00000201")


def pair(key_b: bytes = KEY) -> tuple:
    return peer.Talk(KEY, MAC_A), peer.Talk(key_b, MAC_B)


def test_each_learns_the_others_number_within_two_frames() -> None:
    a, b = pair()
    assert b.hear(a.say(3)) is None  # not yet shown to be live
    assert a.hear(b.say(4)) == 4
    assert b.hear(a.say(3)) == 3


def test_a_lost_frame_only_delays_it() -> None:
    a, b = pair()
    b.hear(a.say(3))
    for _ in range(peer.VALUES - 1):
        a.say(3)  # lost on the air
    assert a.hear(b.say(4)) == 4


def test_a_frame_sent_again_later_counts_for_nothing() -> None:
    a, b = pair()
    b.hear(a.say(3))
    recorded = b.say(4)
    assert a.hear(recorded) == 4
    for _ in range(peer.VALUES):
        a.say(3)
    assert a.hear(recorded) is None
    again = peer.Talk(KEY, MAC_A)  # this node restarted
    again.say(3)
    assert again.hear(recorded) is None


def test_a_node_of_another_deployment_or_a_phone_counts_for_nothing() -> None:
    a, b = pair(WRONG)
    b.last = a.say(3)[14 + 14 : 14 + 14 + 16]
    assert a.hear(b.say(9)) is None
    assert a.hear(b"") is None and a.hear(bytes(200)) is None


def test_a_changed_number_counts_for_nothing() -> None:
    a, b = pair()
    b.hear(a.say(3))
    data = bytearray(b.say(4))
    at = peer._ETHERNET + peer._BODY.size - 1
    data[at] = 9
    assert a.hear(bytes(data)) is None


def test_a_node_does_not_answer_itself() -> None:
    a, _b = pair()
    a.last = a.say(3)[28:44]
    assert a.hear(a.say(3)) is None


def test_the_frame_is_for_everyone_and_fits_padding() -> None:
    a, b = pair()
    data = a.say(3)
    assert data[:6] == b"\xff" * 6 and data[6:12] == MAC_A
    assert data[12:14] == b"\x88\xb5" and len(data) >= 60
    b.hear(data + bytes(20))
    assert a.hear(b.say(4) + bytes(20)) == 4


def test_a_number_counts_only_while_it_is_fresh(tmp_path: Path) -> None:
    path = tmp_path / "peer.json"
    assert peer.heard_epoch(100.0, path) is None
    peer.note(4, 100.0, path)
    assert peer.heard_epoch(101.0, path) == 4
    assert peer.heard_epoch(100.0 + peer.FRESH_S, path) is None
    assert peer.heard_epoch(99.0, path) is None


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        "{}",
        '{"epoch": "4", "heard_monotonic": 100}',
        '{"epoch": true, "heard_monotonic": 100}',
    ],
)
def test_a_broken_record_is_no_number(tmp_path: Path, text: str) -> None:
    path = tmp_path / "peer.json"
    path.write_text(text)
    assert peer.heard_epoch(100.0, path) is None


@pytest.mark.parametrize("text", ["", "not base64!"])
def test_no_shared_secret_is_an_error(text: str) -> None:
    with pytest.raises(ValueError):
        peer.peer_key(text)


def test_a_host_stepping_down_never_says_the_winners_number(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It stores that number before it gives up the address (review of PR 374)."""
    import ftx_replica as rp

    said: list[int] = []

    def talk(_key: bytes, own: int) -> None:
        said.append(own)
        if len(said) == 2:
            raise KeyboardInterrupt
        rp.write_epoch(4, tmp_path)
        raise OSError("the bridge went away")

    rp.write_epoch(3, tmp_path)
    monkeypatch.setattr(peer, "STATE", tmp_path)
    monkeypatch.setattr(peer, "peer_key", lambda _s: b"k")
    monkeypatch.setattr(rp, "read_env", lambda _p: {})
    monkeypatch.setattr(peer, "talk", talk)
    monkeypatch.setattr(peer.time, "sleep", lambda _s: None)
    with pytest.raises(KeyboardInterrupt):
        peer.main()
    assert said == [3, 3]


@pytest.mark.parametrize(("boot", "said"), [("earlier", None), ("now", 7)])
def test_a_host_cut_off_while_stepping_down_says_no_number(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, boot: str, said: int | None
) -> None:
    """BB-70: its higher number made the host that beat it step down as well.

    In the start that began the step-down it still says it: the winner waits for
    this node only as long as it knows that the number is the lower one (BB-68).
    """
    import ftx_replica as rp

    rp.write_epoch(7, tmp_path)
    hold = {"stepping_down": {"boot": boot, "epoch": 6}}
    (tmp_path / rp.ROLE_PENDING).write_text(json.dumps(hold))
    monkeypatch.setattr(peer, "peer_key", lambda _s: b"k")
    monkeypatch.setattr(rp, "_boot_id", lambda: "now")
    monkeypatch.setattr(peer, "CONF", tmp_path)
    monkeypatch.setattr(peer, "STATE", tmp_path)

    def talk(_key: bytes, own: int | None) -> None:
        assert own == said
        raise KeyboardInterrupt

    monkeypatch.setattr(peer, "talk", talk)
    with pytest.raises(KeyboardInterrupt):
        peer.main()
