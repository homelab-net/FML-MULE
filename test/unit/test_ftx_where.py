"""Tests for which phone is nearest each node (os/ftx-2027-iec/ftx_where.py)."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
_spec = importlib.util.spec_from_file_location("ftx_where", ROOT / "ftx_where.py")
assert _spec is not None and _spec.loader is not None
w = importlib.util.module_from_spec(_spec)
sys.modules["ftx_where"] = w
_spec.loader.exec_module(w)

NEAR, FAR = "02:00:00:00:41:fe", "02:00:00:00:00:02"
#: What a Pi 4 answered on the bench, 2026-12-21, with the address replaced.
REPLY = bytes.fromhex("10000200e9ffffff0200000041fe0000060001000c000000")


def test_the_signal_is_read_where_the_driver_gives_it() -> None:
    dump = (
        f"Station {NEAR} (on wlan0)\n\tinactive time:\t0 ms\n"
        "\tsignal:  \t-48 [-50, -52] dBm\n\tsignal avg:\t-60 dBm\n"
        f"Station {FAR} (on wlan0)\n\tinactive time:\t0 ms\n"
    )
    assert w.stations(dump) == {NEAR: (-48, 0.0), FAR: (None, 0.0)}


def test_a_phone_that_left_without_a_word_is_not_counted() -> None:
    dump = (
        f"Station {NEAR} (on wlan0)\n\tinactive time:\t180000 ms\n\tsignal:\t-30 dBm\n"
        f"Station {FAR} (on wlan0)\n\tinactive time:\t4000 ms\n\tsignal:\t-60 dBm\n"
    )
    assert w.heard("wlan0", lambda *_a: dump.encode()) == [(FAR, -60, 4.0)]


def test_a_phone_that_moved_is_not_counted_where_it_is_still_listed() -> None:
    """BB-74: the old node says that it was active a moment ago."""

    def run(cmd: list[str], _data: bytes = b"") -> bytes:
        if cmd[0] == "bridge":
            return f"{NEAR} dev bat0 master br0\n{FAR} dev wlan0 master br0\n".encode()
        head = "Station {} (on wlan0)\n\tinactive time:\t0 ms\n\tsignal:\t-50 dBm\n"
        return (head.format(NEAR) + head.format(FAR)).encode()

    assert [p[0] for p in w.heard("wlan0", run)] == [FAR]


def test_a_phone_that_moved_counts_only_at_its_new_node() -> None:
    nodes = [
        {"node": "mule-1", "id": "a", "phones": [(NEAR, -30, 50.0)]},
        {"node": "mule-2", "id": "b", "phones": [(NEAR, -60, 1.0)]},
    ]
    got = w.by_user(nodes, {NEAR: ["i"]}, {"i": "U"})
    assert [n["phones"] for n in got] == [[], [("U", -60)]]


def test_the_pis_own_radio_is_asked_for_each_phone() -> None:
    asked: list[bytes] = []

    def run(cmd: list[str], data: bytes = b"") -> bytes:
        if "vendor" not in cmd:
            return f"Station {FAR} (on wlan0)\nStation {NEAR} (on wlan0)\n".encode()
        assert cmd[1:3] == ["dev", "wlan0"] and "recvbin" in cmd
        asked.append(data)
        weaker = REPLY.replace(b"\xe9\xff", b"\xb0\xff")
        return weaker if bytes.fromhex(FAR.replace(":", "")) in data else REPLY

    assert w.heard("wlan0", run) == [(NEAR, -23, 0.0), (FAR, -80, 0.0)]
    # A read ("set" is 0) of WLC_GET_RSSI, its argument after the 20-byte head.
    head = w.DCMD_HEAD.unpack_from(asked[0])
    assert head[:4] == (127, 12, 20, 0) and len(asked[0]) == 32


@pytest.mark.parametrize(
    "reply",
    [b"", REPLY[:6], b"\x00" * 24, REPLY.replace(b"\xe9\xff\xff\xff", b"\x00" * 4)],
)
def test_no_signal_is_not_taken_for_a_strong_one(reply: bytes) -> None:
    assert w.broadcom_answer(reply) is None


def test_phones_are_named_by_their_tak_connection(tmp_path: Path) -> None:
    (tmp_path / "10.77.1.20").write_text("ANDROID-a")
    (tmp_path / ".10.77.1.21.7").write_text("half written")
    nodes = [
        {"node": "mule-2", "id": "b", "phones": [(FAR, -40, 0.0), (NEAR, -60, 0.0)]}
    ]
    macs = w.neighbours(
        lambda *_a: json.dumps(
            [{"dst": "10.77.1.20", "lladdr": NEAR.upper()}, {"dst": "10.77.1.9"}]
        ).encode()
    )
    got = w.by_user(nodes, macs, w.tak_users(tmp_path))
    # The nearer one has no TAK connection, so it has no position to use.
    assert got == [{"node": "mule-2", "id": "b", "phones": [("ANDROID-a", -60)]}]


@pytest.mark.parametrize(
    "bad", [None, [], {"node": "mule-2"}, {"node": "<b>", "id": "b", "phones": []}]
)
def test_another_nodes_file_is_checked(bad: Any) -> None:  # noqa: ANN401
    assert w.read_node(bad) is None


def test_the_host_puts_every_node_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    node = tmp_path / "node.json"
    node.write_text(
        json.dumps({"node": "mule-1", "role": "authority", "ap_interface": "wlan0"})
    )
    for name in ("NEAREST", "PHONES", "LINKS"):
        monkeypatch.setattr(w, name, tmp_path / name)
    monkeypatch.setattr(w, "identity", lambda: "aaaaaa")
    monkeypatch.setattr(w, "heard", lambda _i: [(NEAR, -50, 0.0)])
    monkeypatch.setattr(w.ftx_status, "peers", lambda _n: [("a", "1"), ("b", "2")])
    other = {"node": "mule-2", "id": "bbbbbb", "phones": [(FAR, -44, 0.0)]}
    monkeypatch.setattr(w, "fetch", lambda a: other if a == "2" else None)
    monkeypatch.setattr(w, "neighbours", lambda: {NEAR: ["i1"], FAR: ["i2"]})
    monkeypatch.setattr(w, "tak_users", lambda: {"i1": "U1", "i2": "U2"})
    assert w.main(["--node", str(node)]) == 0
    got = json.loads((tmp_path / "PHONES").read_text())["nodes"]
    assert [(n["id"], n["phones"]) for n in got] == [
        ("aaaaaa", [["U1", -50]]),
        ("bbbbbb", [["U2", -44]]),
    ]
    # mule-2 did not say how it is linked, so video does not go there (B-51).
    links = json.loads((tmp_path / "LINKS").read_text())
    assert (links["fast"], links["slow"]) == (["i1"], ["i2"])
    assert links["all_fast"] is False


def test_a_box_keeps_its_identity(tmp_path: Path) -> None:
    conf = tmp_path / "node.yml"
    conf.write_text("name: mule-1\nidentity: '0a1b2c'\n")
    assert w.identity(conf) == "0a1b2c"
    assert w.identity(tmp_path / "none") == ""
