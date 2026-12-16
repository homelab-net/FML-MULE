"""Tests for test/bench/atak_forwarder.py: CoT on Meshtastic port 257 (B-20).

The vectors were made by compiling the Meshtastic ATAK plugin's own
FountainCodec.java and FountainPacket.java (1.1.42-1-g784530f) with a small
harness on 2026-12-14: java.util.Random outputs, the SHA-256 (first 8 bytes)
of each data block packet the plugin's encode() builds, and one COMPLETE ack.
So a match here is byte-for-byte agreement with the plugin's code, not with
this module's own reading of it. SIMULATED: no phone or radio took part.
"""

from __future__ import annotations

import hashlib
import importlib.util
import sys
import zlib
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "test" / "bench" / "atak_forwarder.py"
_SPEC = importlib.util.spec_from_file_location("atak_forwarder", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
af = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = af
_SPEC.loader.exec_module(af)


def data(n: int) -> bytes:
    """Return the harness payload: a CoT type byte and n - 1 pattern bytes."""
    return bytes([0]) + bytes((i * 37 + 11) % 256 for i in range(n - 1))


def short_hashes(packets: list[bytes]) -> list[str]:
    return [hashlib.sha256(p).hexdigest()[:16] for p in packets]


def test_the_generator_is_java_util_random() -> None:
    r = af.JavaRandom(42)
    assert [r.next_int(10) for _ in range(5)] == [0, 3, 8, 4, 0]
    assert r.next_double() == 0.9420735430282128
    r = af.JavaRandom(12345)
    assert [r.next_int(7) for _ in range(5)] == [5, 2, 4, 6, 2]
    assert r.next_double() == 0.03767297158354166


@pytest.mark.parametrize(
    ("n", "block", "tid", "want"),
    [
        (600, 214, 0x123456, ["94de8cb5112a061a", "fa6376fa90dd2eed",
                              "23b768c62e47509b", "0eb4ce59769548f2",
                              "961e2eaed0e11732"]),
        (600, 220, 0xABCDEF, ["2e47ed4a2b1ba1b8", "7958c6fb7502cd85",
                              "70c82949a0833bd5", "dcb0c8ca3d6ae0a8",
                              "9b671fdaa61772bf"]),
        (3000, 214, 0x0F0F0F, ["4e87dbe0c0b717f7", "ec2532f580af3a28",
                               "d5a77b6e5fb6bfa7", "b7797ba923b136a9",
                               "3898b8f5353d7f2c"]),
        (3000, 220, 0x00BEEF, ["2c3ace3bd2222bfd", "c76294de3bbcebbc",
                               "5bf0cfa684380f8a", "45f0a9e22b33dc85",
                               "01786c08625245dc"]),
    ],
)  # fmt: skip
def test_blocks_match_the_plugins_own_encoder(
    n: int, block: int, tid: int, want: list[str]
) -> None:
    packets = af.encode(data(n), tid, block)
    assert short_hashes(packets)[: len(want)] == want
    assert all(len(p) == af.DATA_HEADER + block for p in packets)


def test_the_ack_matches_the_plugins() -> None:
    got = af.ack(0x123456, 5, data(600)).hex()
    assert got == "46544e12345602000500003ddcca5f296ac0ed"


@pytest.mark.parametrize("block", [af.PLUGIN_BLOCK, af.IOS_BLOCK])
def test_a_transfer_from_either_app_reassembles_and_is_acknowledged(
    block: int,
) -> None:
    xml = b"<event uid='p1' type='b-m-p-s-m'><point lat='1' lon='2'/></event>" * 12
    payload = bytes([af.TYPE_COT]) + zlib.compress(xml, 0)
    packets = af.fountain(payload, block, iter(range(1, 99)).__next__)
    r = af.Receiver()
    results = [r.add(p, "!0000beef", 0.0) for p in packets[::-1]]
    done = [x for x in results if x.xml]
    assert len(done) == 1 and done[0].xml == xml
    assert done[0].reply is not None and done[0].reply[:3] == af.MAGIC
    assert done[0].reply[6] == af.ACK_COMPLETE
    assert r.add(packets[0], "!0000beef", 1.0).reason == "transfer already complete"


def test_single_packets_in_both_apps_forms_are_read() -> None:
    xml = b"<event uid='p1' type='b-m-p-s-m'/>"
    z = zlib.compress(xml)
    r = af.Receiver()
    assert r.add(z, "!a", 0).xml == xml  # the ATAK plugin: bare zlib
    assert r.add(b"\x00" + z, "!a", 0).xml == xml  # iOS: type byte and zlib
    assert r.add(b"0" + z, "!a", 0).xml == xml  # older iOS: ASCII type
    assert r.add(b"\x01" + z, "!a", 0).xml is None  # a file: not relayed
    assert r.add(b"MFT", "!a", 0).xml is None


def test_a_compression_bomb_is_refused() -> None:
    bomb = zlib.compress(b"<" + b"a" * (af.MAX_EVENT_BYTES + 10))
    assert af.Receiver().add(bomb, "!a", 0).xml is None


def test_outbound_sends_each_app_its_own_form() -> None:
    small = b"<event uid='p1' type='b-m-p-s-m'><point lat='1' lon='2'/></event>"
    ids = iter(range(1, 999)).__next__
    p = af.outbound(small, ids)
    assert len(p) == 2 and p[0][0] == af.TYPE_COT and p[1][:1] == b"\x78"
    big = bytes(range(256)) * 2  # does not compress: needs fountain blocks
    p = af.outbound(b"<event>" + big.hex().encode() + b"</event>", ids)
    sizes = {len(x) for x in p}
    assert sizes == {af.DATA_HEADER + af.IOS_BLOCK, af.DATA_HEADER + af.PLUGIN_BLOCK}
    for size in sizes:
        own = [x for x in p if len(x) == size]
        assert own[0][8] >= 2  # K: never one block (iOS fails on K = 1)
        r = af.Receiver()
        assert any(r.add(x, "gw", 0).xml for x in own)


def test_transfer_ids_whose_blocks_do_not_decode_are_skipped() -> None:
    # 0x0F0F0F gives blocks that do not decode, in the plugin's own codec too.
    assert not af._decodes(af.encode(data(3000), 0x0F0F0F, 214))
    ids = iter([0x0F0F0F, *range(1, 99)]).__next__
    packets = af.fountain(data(3000), 214, ids)
    assert af._decodes(packets)
    assert packets[0][3:6] != bytes.fromhex("0f0f0f")
    with pytest.raises(ValueError):
        af.fountain(data(3000), 214, lambda: 0x0F0F0F)
