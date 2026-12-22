"""Read the points one area has in a world-wide PMTiles file on the internet.

Two open lists of places (Overture Maps and All the Places) come as one file for
the whole world. PMTiles is laid out so that a reader can fetch only the pieces
it needs, so the node takes a few megabytes of several thousand.

Layout: https://github.com/protomaps/PMTiles/blob/main/spec/v3/spec.md
Tiles: https://github.com/mapbox/vector-tile-spec/tree/master/2.1
"""

from __future__ import annotations

import bisect
import math
import struct
import zlib
from collections.abc import Callable, Iterator
from typing import Any

#: Gives a file's bytes from a start, for a length.
Read = Callable[[int, int], bytes]
Box = tuple[float, float, float, float]

HEADER_BYTES = 127
#: Pieces nearer than this are fetched as one: a request costs more than the gap.
GAP_BYTES = 100_000
MOST_IN_ONE = 8_000_000
#: The square round New York came to 279 MB on 2026-12-22 and one in Kansas to
#: 12 MB. A file that asks for more than this is not what this was written for.
MOST_BYTES = 500_000_000
#: The most one directory or tile may unpack to, so a bad one cannot fill memory.
MOST_UNPACKED = 64_000_000
#: Beyond this the tiles of a 100 mile square are too many to list.
MOST_ZOOM = 16
#: The layout's own numbers for what this reads.
GZIP, VECTOR_TILE = 2, 1
#: The layout has a root folder and says leaves should not nest far.
MOST_LEVELS = 4
#: More than any tile's number.
LAST_TILE = 1 << 62


class TilesError(ValueError):
    """The file is not one this can read."""


def _unpack(packed: bytes) -> bytes:
    unpacker = zlib.decompressobj(wbits=31)  # 31: a gzip header and trailer
    data = unpacker.decompress(packed, MOST_UNPACKED)
    if not unpacker.eof:
        raise TilesError("a piece of the file is cut short or too large")
    return data


def _varint(data: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = data[at]
        at += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, at
        shift += 7
        if shift > 63:
            raise TilesError("a number in the file has no end")


def tile_id(zoom: int, x: int, y: int) -> int:
    """Return a tile's number: its place along the file's Hilbert curve."""
    number = ((1 << 2 * zoom) - 1) // 3
    side = 1 << zoom
    half = side >> 1
    while half:
        right, down = int(x & half > 0), int(y & half > 0)
        number += half * half * ((3 * right) ^ down)
        if not down:
            if right:
                x, y = side - 1 - x, side - 1 - y
            x, y = y, x
        half >>= 1
    return number


def _directory(packed: bytes) -> list[tuple[int, int, int, int]]:
    """Return one directory's entries: tile, run, offset and length."""
    data = _unpack(packed)
    many, at = _varint(data, 0)
    columns = []
    for _ in range(4):
        column = []
        for _ in range(many):
            value, at = _varint(data, at)
            column.append(value)
        columns.append(column)
    out: list[tuple[int, int, int, int]] = []
    tile = 0
    for step, run, length, offset in zip(*columns, strict=True):
        tile += step
        # Zero means straight after the one before it.
        start = offset - 1 if offset else out[-1][2] + out[-1][3]
        out.append((tile, run, start, length))
    return out


def _tiles_in(box: Box, zoom: int) -> dict[int, tuple[int, int]]:
    """Return every tile the box touches, by number."""
    n = 1 << zoom

    def row(lat: float) -> int:
        r = math.asinh(math.tan(math.radians(lat)))
        return min(n - 1, max(0, int((1 - r / math.pi) / 2 * n)))

    west, south, east, north = box
    columns = range(int((west + 180) / 360 * n), int((east + 180) / 360 * n) + 1)
    return {
        tile_id(zoom, x, y): (x, y)
        for x in columns
        for y in range(row(north), row(south) + 1)
    }


def _pieces(read: Read, spans: list[tuple[int, int]]) -> Iterator[tuple[int, bytes]]:
    """Read spans of the file, near ones together, giving each one's bytes."""
    spans = sorted(set(spans))
    if sum(length for _, length in spans) > MOST_BYTES:
        raise TilesError("the area holds too much")
    while spans:
        start = end = spans[0][0]
        batch = []
        for offset, length in spans:
            far = offset > end + GAP_BYTES or offset + length > start + MOST_IN_ONE
            if batch and far:
                break
            batch.append((offset, length))
            end = max(end, offset + length)
        spans = spans[len(batch) :]
        data = read(start, end - start)
        if len(data) != end - start:
            raise TilesError("a piece of the file came short")
        for offset, length in batch:
            yield offset, data[offset - start : offset - start + length]


def points(read: Read, box: Box) -> Iterator[tuple[float, float, dict[str, Any]]]:
    """Give the position and facts of every point in the tiles the box touches."""
    try:
        yield from _points(read, box)
    except (IndexError, KeyError, struct.error, zlib.error) as e:
        raise TilesError(f"the file is damaged: {type(e).__name__}") from e


def _points(read: Read, box: Box) -> Iterator[tuple[float, float, dict[str, Any]]]:
    head = read(0, HEADER_BYTES)
    if len(head) != HEADER_BYTES or head[:8] != b"PMTiles\x03":
        raise TilesError("not a PMTiles 3 file")
    root, root_size, _, _, leaves, _, tiles, _ = struct.unpack("<8Q", head[8:72])
    zoom = head[101]
    if (*head[97:100],) != (GZIP, GZIP, VECTOR_TILE) or zoom > MOST_ZOOM:
        raise TilesError("the file is packed in a way this cannot read")
    wanted = _tiles_in(box, zoom)
    numbers = sorted(wanted)

    def between(first: int, end: int) -> list[int]:
        return numbers[
            bisect.bisect_left(numbers, first) : bisect.bisect_left(numbers, end)
        ]

    places: dict[int, list[int]] = {}  # a tile's bytes can serve several tiles
    spans: list[tuple[int, int]] = []
    folders = [read(root, root_size)]
    for _ in range(MOST_LEVELS):
        deeper = []
        for folder in folders:
            entries = _directory(folder)
            ends = [*(tile for tile, *_ in entries[1:]), LAST_TILE]
            for (tile, run, offset, length), end in zip(entries, ends, strict=False):
                # No run means a folder of the tiles up to the next entry.
                here = between(tile, tile + run if run else end)
                if here and run:
                    places.setdefault(tiles + offset, []).extend(here)
                    spans.append((tiles + offset, length))
                elif here:
                    deeper.append((leaves + offset, length))
        folders = [data for _, data in _pieces(read, deeper)]
        if not folders:
            break
    for offset, data in _pieces(read, spans):
        for tile in places[offset]:
            yield from _tile_points(_unpack(data), zoom, *wanted[tile])


def _fields(data: bytes) -> Iterator[tuple[int, Any]]:
    """Give each field of one protocol buffer message."""
    at = 0
    while at < len(data):
        key, at = _varint(data, at)
        kind = key & 7
        if kind == 0:
            value, at = _varint(data, at)
            yield key >> 3, value
            continue
        if kind == 2:
            size, at = _varint(data, at)
        else:
            size = {1: 8, 5: 4}[kind]
        yield key >> 3, data[at : at + size]
        at += size


def _packed(data: bytes) -> list[int]:
    out, at = [], 0
    while at < len(data):
        value, at = _varint(data, at)
        out.append(value)
    return out


def _signed(value: int) -> int:
    return (value >> 1) ^ -(value & 1)


def _value(data: bytes) -> str | int | float | bool | None:
    for field, raw in _fields(data):
        if field == 1:
            return raw.decode("utf-8", "replace")
        if field in (2, 3):
            return struct.unpack("<f" if field == 2 else "<d", raw)[0]
        if field == 6:
            return _signed(raw)
        return bool(raw) if field == 7 else raw
    return None


def _tile_points(
    data: bytes, zoom: int, x: int, y: int
) -> Iterator[tuple[float, float, dict[str, Any]]]:
    side = 1 << zoom
    for number, layer in _fields(data):
        if number != 3:
            continue
        keys, values, features, extent = [], [], [], 4096
        for field, raw in _fields(layer):
            if field == 2:
                features.append(raw)
            elif field == 3:
                keys.append(raw.decode())
            elif field == 4:
                values.append(_value(raw))
            elif field == 5:
                extent = raw
        for feature in features:
            has = dict(_fields(feature))
            shape = _packed(has.get(4, b""))
            if has.get(3) != 1 or len(shape) < 3:
                continue  # not a point
            across = (x + _signed(shape[1]) / extent) / side
            down = (y + _signed(shape[2]) / extent) / side
            tags = _packed(has.get(2, b""))
            yield (
                math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * down)))),
                across * 360 - 180,
                {
                    keys[k]: values[v]
                    for k, v in zip(tags[::2], tags[1::2], strict=True)
                },
            )
