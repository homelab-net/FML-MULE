"""Reading one area out of a world-wide PMTiles file.

The files are made here from the PMTiles 3 and vector tile layouts. The tile
numbers checked are the ones the PMTiles specification gives.
"""

from __future__ import annotations

import gzip
import math
import struct
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"))
import ftx_tiles as ft

BOX = (-98.94, 37.31, -97.10, 38.75)
HERE, FAR = (38.0, -98.0), (51.5, 0.1)


def number(n: int) -> bytes:
    """Return a number as a protocol buffer writes it."""
    out = b""
    while n > 127:
        out += bytes([n & 127 | 128])
        n >>= 7
    return out + bytes([n])


def message(field: int, data: bytes) -> bytes:
    """Return one field that holds bytes."""
    return number(field << 3 | 2) + number(len(data)) + data


def folder(entries: list[tuple[int, int, int, int]]) -> bytes:
    """Return a packed directory of tile, run, length and offset."""
    last, steps = 0, []
    for tile, *_ in entries:
        steps.append(tile - last)
        last = tile
    columns = [steps, *([e[i] for e in entries] for i in (1, 2))]
    columns.append([e[3] + 1 for e in entries])
    return gzip.compress(
        number(len(entries)) + b"".join(number(v) for c in columns for v in c)
    )


def world(*spots: tuple[float, float, dict[str, Any]], leaves: bool = False) -> bytes:
    """Return a world-wide file of these places, one tile each, at zoom 14."""
    zoom, n = 14, 1 << 14
    tiles = {}
    for lat, lon, has in spots:
        across = (lon + 180) / 360 * n
        down = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
        x, y = int(across), int(down)
        keys = b"".join(message(3, k.encode()) for k in has)
        values = b""
        for v in has.values():
            raw = (
                message(1, v.encode())
                if isinstance(v, str)
                else number(3 << 3 | 1) + struct.pack("<d", v)
            )
            values += message(4, raw)
        tags = b"".join(number(i) * 2 for i in range(len(has)))
        at = [round((across - x) * 4096) * 2, round((down - y) * 4096) * 2]
        shape = number(9) + number(at[0]) + number(at[1])
        point = message(2, tags) + number(3 << 3) + number(1) + message(4, shape)
        layer = message(1, b"place") + message(2, point) + keys + values
        layer += number(5 << 3) + number(4096)
        tile = ft.tile_id(zoom, x, y)
        tiles[tile] = tiles.get(tile, b"") + message(3, layer)
    data, entries = b"", []
    for tile in sorted(tiles):
        packed = gzip.compress(tiles[tile])
        entries.append((tile, 1, len(packed), len(data)))
        data += packed
    root, below = folder(entries), b""
    if leaves:
        packed = [folder([e]) for e in entries]
        starts = [sum(map(len, packed[:i])) for i in range(len(packed))]
        root = folder(
            [
                (e[0], 0, len(p), at)
                for e, p, at in zip(entries, packed, starts, strict=True)
            ]
        )
        below = b"".join(packed)
    first = ft.HEADER_BYTES
    head = b"PMTiles\x03" + struct.pack(
        "<8Q",
        first, len(root), 0, 0, first + len(root), len(below),
        first + len(root) + len(below), len(data),
    )  # fmt: skip
    head += bytes(24) + bytes([1, 2, 2, 1, 0, zoom])
    return head.ljust(first, b"\0") + root + below + data


def reader(data: bytes, asked: list | None = None) -> ft.Read:
    """Return what reads a part of the file, noting each part asked for."""

    def read(at: int, many: int) -> bytes:
        if asked is not None:
            asked.append((at, many))
        return data[at : at + many]

    return read


def test_tiles_are_numbered_as_the_layout_says() -> None:
    known = {(0, 0, 0): 0, (1, 0, 0): 1, (1, 0, 1): 2, (1, 1, 1): 3, (1, 1, 0): 4}
    known |= {(2, 0, 0): 5, (12, 3423, 1763): 19078479}
    assert {k: ft.tile_id(*k) for k in known} == known


@pytest.mark.parametrize("leaves", [False, True])
def test_only_the_areas_places_are_read_with_their_facts(leaves: bool) -> None:
    data = world(
        (*HERE, {"@name": "Exampl\u00e9", "confidence": 0.9}),
        (38.5, -97.5, {"@name": "Second"}),
        (*FAR, {"@name": "Far"}),
        leaves=leaves,
    )
    asked: list = []
    got = {has["@name"]: (lat, lon, has) for lat, lon, has in
           ft.points(reader(data, asked), BOX)}  # fmt: skip
    assert set(got) == {"Exampl\u00e9", "Second"}
    lat, lon, has = got["Exampl\u00e9"]
    # Within a metre: a tile's grid is about half a metre here.
    assert abs(lat - HERE[0]) < 1e-5 and abs(lon - HERE[1]) < 1e-5
    assert has["confidence"] == 0.9
    # The far tile, the last in the file, is never fetched.
    assert max(at + many for at, many in asked) < len(data)


def test_far_apart_pieces_are_separate_requests() -> None:
    spans = [(0, 10), (20, 10), (20 + ft.GAP_BYTES * 2, 10)]
    data, asked = bytes(ft.GAP_BYTES * 3), []
    assert len(list(ft._pieces(reader(data, asked), spans))) == len(spans)
    assert asked == [(0, 30), (spans[2][0], 10)]


def test_a_short_answer_is_an_error() -> None:
    with pytest.raises(ft.TilesError, match="short"):
        list(ft._pieces(reader(bytes(5)), [(0, 10)]))


def test_a_number_without_an_end_is_an_error() -> None:
    with pytest.raises(ft.TilesError, match="no end"):
        ft._varint(b"\xff" * 50 + b"\0", 0)


def test_a_tile_that_stands_for_its_neighbours_is_read_for_each() -> None:
    data = world((*HERE, {"@name": "Example"}))
    root = struct.unpack("<8Q", data[8:72])
    ((tile, _, at, size),) = ft._directory(data[root[0] : root[0] + root[1]])
    run = folder([(tile, 3, size, at)])
    head = struct.pack("<8Q", root[0], len(run), 0, 0, 0, 0, root[0] + len(run), size)
    again = data[:8] + head + data[72 : root[0]] + run + data[-size:]
    assert len({(lat, lon) for lat, lon, _ in ft.points(reader(again), BOX)}) == 3


def test_an_area_that_holds_too_much_is_refused() -> None:
    with pytest.raises(ft.TilesError, match="too much"):
        list(ft._pieces(reader(b""), [(0, ft.MOST_BYTES + 1)]))


def test_a_damaged_file_is_an_error_and_never_an_empty_area() -> None:
    good = world((*HERE, {"@name": "Example"}))
    assert len(list(ft.points(reader(good), BOX))) == 1
    other_packing = bytearray(good)
    other_packing[98] = 4
    too_deep = bytearray(good)
    too_deep[101] = ft.MOST_ZOOM + 1
    with pytest.raises(ft.TilesError, match="packed"):
        list(ft.points(reader(bytes(too_deep)), BOX))
    for bad in (b"", b"<html>no such file</html>", good[:-5], bytes(other_packing)):
        with pytest.raises(ft.TilesError):
            list(ft.points(reader(bad), BOX))
    root = good[: ft.HEADER_BYTES] + bytes(len(good) - ft.HEADER_BYTES)
    with pytest.raises(ft.TilesError):
        list(ft.points(reader(root), BOX))


def test_a_piece_that_unpacks_too_large_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ft, "MOST_UNPACKED", 1000)
    assert ft._unpack(gzip.compress(bytes(1000)))
    with pytest.raises(ft.TilesError, match="too large"):
        ft._unpack(gzip.compress(bytes(1001)))
