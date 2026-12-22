"""Tests for tools/ftx-mbtiles.py: tile arithmetic, the store, the validator.

The row-order test is the one that matters most: a TMS/XYZ mix-up serves every
tile in the wrong place and still looks like a working map.
"""

from __future__ import annotations

import http.client
import importlib.util
import io
import sqlite3
import sys
import threading
import urllib.error
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ftx_mbtiles", ROOT / "tools" / "ftx-mbtiles.py"
)
assert _spec is not None and _spec.loader is not None
mb = importlib.util.module_from_spec(_spec)
sys.modules["ftx_mbtiles"] = mb
_spec.loader.exec_module(mb)

# Spans a zoom 11 tile edge (-98.086), as the mixed-format test needs.
BBOX = (-98.15, 38.0, -98.05, 38.1)


def test_tile_xy_against_known_values() -> None:
    assert mb.tile_xy(0.0, 0.0, 1) == (1, 1)
    assert mb.tile_xy(-180.0, 85.0, 3) == (0, 0)
    # z12 by the OSM wiki slippy-map formula worked by hand: x 932.75, y 1579.51.
    assert mb.tile_xy(-98.02, 38.03, 12) == (932, 1579)


def test_tms_row_flips_y() -> None:
    assert mb.tms_row(0, 0) == 0
    assert mb.tms_row(3, 0) == 7
    assert mb.tms_row(12, 1567) == 4095 - 1567


def test_count_matches_iteration() -> None:
    assert mb.count(BBOX, (10, 13)) == sum(1 for _ in mb.tiles_in(BBOX, (10, 13)))


def test_synthetic_store_is_valid_and_stored_in_tms_order(tmp_path: Path) -> None:
    out = tmp_path / "s.mbtiles"
    n = mb.synthetic(out, BBOX, (10, 12))
    assert n == mb.count(BBOX, (10, 12))
    assert mb.validate(out) == []
    z, x, y = next(iter(mb.tiles_in(BBOX, (12, 12))))
    db = sqlite3.connect(out)
    row = db.execute(
        "SELECT tile_data FROM tiles"
        " WHERE zoom_level=? AND tile_column=? AND tile_row=?",
        (z, x, mb.tms_row(z, y)),
    ).fetchone()
    db.close()
    expected = mb.png_solid(((x * 37) % 256, (y * 59) % 256, (z * 23) % 256))
    assert row is not None and bytes(row[0]) == expected


@pytest.mark.parametrize(
    ("sql", "match"),
    [
        ("UPDATE metadata SET value='pbf' WHERE name='format'", "jpg or png"),
        ("DELETE FROM metadata WHERE name='name'", "no name"),
        ("DELETE FROM metadata WHERE name='attribution'", "attribution"),
        ("UPDATE metadata SET value='jpg' WHERE name='format'", "not jpg"),
        ("DELETE FROM tiles", "no tiles"),
        ("ALTER TABLE tiles ADD COLUMN extra TEXT", "columns"),
    ],
)
def test_validator_refuses(tmp_path: Path, sql: str, match: str) -> None:
    out = tmp_path / "s.mbtiles"
    mb.synthetic(out, BBOX, (10, 10))
    db = sqlite3.connect(out)
    db.execute(sql)
    db.commit()
    db.close()
    assert any(match in p for p in mb.validate(out))


def test_build_is_polite_resumes_and_records_attribution(tmp_path: Path) -> None:
    tile = mb.png_solid((1, 2, 3))
    fetched, slept = [], []

    def fetch(url: str) -> bytes:
        fetched.append(url)
        return tile

    out = tmp_path / "b.mbtiles"
    stats = mb.build(
        out,
        "https://t/{z}/{y}/{x}",
        "Test source",
        "T",
        BBOX,
        (10, 11),
        delay=0.5,
        fetch=fetch,
        sleep=slept.append,
    )
    total = mb.count(BBOX, (10, 11))
    assert stats["fetched"] == total and len(fetched) == total
    assert slept.count(0.5) == total  # one pause per request
    assert mb.validate(out) == []
    again = mb.build(
        out,
        "https://t/{z}/{y}/{x}",
        "Test source",
        "T",
        BBOX,
        (10, 11),
        fetch=fetch,
        sleep=lambda _s: None,
    )
    assert again["fetched"] == 0 and again["skipped"] == total
    meta = dict(sqlite3.connect(out).execute("SELECT name, value FROM metadata"))
    assert meta["attribution"] == "Test source" and meta["format"] == "png"


def test_build_refuses_mixed_formats(tmp_path: Path) -> None:
    tiles = iter([mb.png_solid((0, 0, 0)), b"\xff\xd8\xff" + b"0" * 10] * 10)
    with pytest.raises(mb.MapError, match="mixed"):
        mb.build(
            tmp_path / "m.mbtiles",
            "https://t/{z}/{y}/{x}",
            "S",
            "M",
            BBOX,
            (11, 11),
            fetch=lambda _u: next(tiles),
            sleep=lambda _s: None,
        )


def _picture(fmt: str, mode: str = "RGB", colour: tuple[int, ...] = (90, 120, 60)):  # noqa: ANN202
    """Return a real 256 by 256 tile, as a server would send it."""
    image = pytest.importorskip("PIL.Image")
    out = io.BytesIO()
    image.new(mode, (256, 256), colour).save(out, fmt)
    return out.getvalue()


def _stored(path: Path) -> list[bytes]:
    return [r[0] for r in sqlite3.connect(path).execute("SELECT tile_data FROM tiles")]


def test_an_odd_tile_is_stored_in_the_maps_own_format(tmp_path: Path) -> None:
    """BB-69: USGS serves a few imagery tiles as PNG; one ended the whole pull."""
    jpeg, png = _picture("JPEG"), _picture("PNG", "RGBA", (90, 120, 60, 255))
    n = mb.count(BBOX, (10, 12))
    tiles = iter([jpeg, png, *[jpeg] * n])
    out = tmp_path / "o.mbtiles"
    stats = mb.build(
        out, "https://t/{z}/{y}/{x}", "S", "O", BBOX, (10, 12),
        fetch=lambda _u: next(tiles), sleep=lambda _s: None,
    )  # fmt: skip
    assert stats["fetched"] == n and stats["failed"] == 0
    assert mb.validate(out) == []  # every tile is a JPEG
    odd = next(t for t in _stored(out) if t != jpeg)
    image = pytest.importorskip("PIL.Image").open(io.BytesIO(odd))
    assert image.size == (256, 256)
    assert all(
        abs(c - want) < 6
        for c, want in zip(image.getpixel((9, 9)), (90, 120, 60), strict=True)
    )


def test_clear_parts_of_an_odd_tile_turn_white_not_black(tmp_path: Path) -> None:
    clear = mb.in_format(_picture("PNG", "RGBA", (0, 0, 0, 0)), "jpg")
    image = pytest.importorskip("PIL.Image").open(io.BytesIO(clear))
    assert min(image.getpixel((9, 9))) > 250


def test_an_odd_tile_without_an_image_library_is_still_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "PIL", None)
    tiles = iter([b"\xff\xd8\xff0", mb.png_solid((0, 0, 0))] * 10)
    with pytest.raises(mb.MapError, match=r"mixed tile formats.*python3-pil"):
        mb.build(
            tmp_path / "n.mbtiles", "https://t/{z}/{y}/{x}", "S", "N", BBOX, (11, 11),
            fetch=lambda _u: next(tiles), sleep=lambda _s: None,
        )  # fmt: skip


def test_a_resumed_build_keeps_one_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bug hunt: a resume in a new format made a store phones read only in part."""
    monkeypatch.setattr(mb, "BATCH_TILES", 2)
    out, url, jpeg = tmp_path / "r.mbtiles", "https://t/{z}/{y}/{x}", _picture("JPEG")
    stops = iter([False, True])

    def build(tile: bytes, stop: Callable[[], bool] | None = None) -> dict[str, int]:
        return mb.build(
            out, url, "S", "R", BBOX, (10, 12),
            fetch=lambda _u: tile, sleep=lambda _s: None, stop=stop,
        )  # fmt: skip

    first = build(jpeg, lambda: next(stops))
    assert 0 < first["fetched"] < mb.count(BBOX, (10, 12))  # stopped part way
    assert build(_picture("PNG"))["skipped"] == first["fetched"]
    assert mb.validate(out) == []


def test_failed_tiles_are_counted_not_hidden(tmp_path: Path) -> None:
    def fetch(_url: str) -> bytes:
        raise OSError("unreachable")

    stats = mb.build(
        tmp_path / "f.mbtiles",
        "https://t/{z}/{y}/{x}",
        "S",
        "F",
        BBOX,
        (10, 10),
        fetch=fetch,
        sleep=lambda _s: None,
    )
    assert stats["failed"] == mb.count(BBOX, (10, 10)) and stats["fetched"] == 0


def test_a_body_cut_short_is_one_failed_tile_and_the_rest_are_kept(
    tmp_path: Path,
) -> None:
    """Bug hunt: one IncompleteRead ended the whole build and lost its batch."""
    tile, seen = mb.png_solid((1, 2, 3)), []

    def fetch(url: str) -> bytes:
        seen.append(url)
        if len(seen) == 1:
            raise http.client.IncompleteRead(b"\x89PNG", 1000)
        return tile

    slept: list[float] = []
    out = tmp_path / "cut.mbtiles"
    stats = mb.build(out, "https://t/{z}/{y}/{x}", "S", "C", BBOX, (10, 11),
                     fetch=fetch, sleep=slept.append, retries=1)  # fmt: skip
    total = mb.count(BBOX, (10, 11))
    assert (stats["failed"], stats["fetched"]) == (1, total - 1)
    assert mb.validate(out) == []
    # With one attempt there is nothing to wait for after the failure.
    assert len(slept) == total - 1


@pytest.mark.parametrize(("code", "asks"), [(404, 1), (403, 1), (429, 3), (503, 3)])
def test_a_refused_tile_is_asked_for_once_and_a_busy_one_again(
    tmp_path: Path, code: int, asks: int
) -> None:
    """Bug hunt: every 404 was asked for three times, with pauses between."""
    seen: list[str] = []

    def fetch(url: str) -> bytes:
        seen.append(url)
        raise urllib.error.HTTPError(url, code, "no", None, None)  # type: ignore[arg-type]

    box = (BBOX[0], BBOX[1], BBOX[0] + 0.001, BBOX[1] + 0.001)  # one tile
    stats = mb.build(tmp_path / "x.mbtiles", "https://t/{z}/{y}/{x}", "S", "X",
                     box, (10, 10), fetch=fetch, sleep=lambda _s: None)  # fmt: skip
    assert stats["failed"] == mb.count(box, (10, 10)) == 1
    assert len(seen) == asks


def test_a_second_build_into_a_file_keeps_its_metadata_whole(tmp_path: Path) -> None:
    """Bug hunt: a narrower second build rewrote bounds and zooms for the file."""
    tile = mb.png_solid((1, 2, 3))
    out, (w, s, e, n) = tmp_path / "two.mbtiles", BBOX
    corner = (w, s, (w + e) / 2, (s + n) / 2)
    for box, zooms in ((BBOX, (10, 11)), (corner, (12, 12))):
        mb.build(out, "https://t/{z}/{y}/{x}", "S", "T", box, zooms,
                 fetch=lambda _u: tile, sleep=lambda _s: None)  # fmt: skip
    meta = dict(sqlite3.connect(out).execute("SELECT name, value FROM metadata"))
    assert [float(v) for v in meta["bounds"].split(",")] == pytest.approx(BBOX)
    assert (meta["minzoom"], meta["maxzoom"]) == ("10", "12")


@pytest.mark.parametrize("name", ["we#ird.mbtiles", "what?.mbtiles"])
def test_a_store_whose_name_has_uri_characters_is_still_checked(
    tmp_path: Path, name: str
) -> None:
    out = tmp_path / name
    mb.synthetic(out, BBOX, (10, 10))
    assert mb.validate(out) == []


def test_only_built_in_sources_or_a_named_licence() -> None:
    assert (
        mb.main(
            [
                "build",
                "x.mbtiles",
                "--source",
                "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                "--bbox=-98.15,38.0,-98.05,38.1",
                "--zooms",
                "10",
                "--name",
                "x",
            ]
        )
        == 2
    )


def test_parallel_build_fetches_each_tile_once_and_reports_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mb, "BATCH_TILES", 5)
    tile = mb.png_solid((4, 5, 6))
    fetched: list[str] = []
    lock = threading.Lock()

    def fetch(url: str) -> bytes:
        with lock:
            fetched.append(url)
        return tile

    seen: list[tuple[int, int]] = []
    out = tmp_path / "p.mbtiles"
    stats = mb.build(
        out,
        "https://t/{z}/{y}/{x}",
        "S",
        "P",
        BBOX,
        (10, 13),
        fetch=fetch,
        sleep=lambda _s: None,
        workers=4,
        progress=lambda done, total: seen.append((done, total)),
    )
    total = mb.count(BBOX, (10, 13))
    assert stats["fetched"] == total and len(set(fetched)) == len(fetched) == total
    assert mb.validate(out) == []
    assert seen[-1] == (total, total)
    assert len(seen) == -(-total // mb.BATCH_TILES)


def test_a_stopped_build_keeps_what_it_committed_and_resumes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mb, "BATCH_TILES", 5)
    tile = mb.png_solid((7, 8, 9))
    calls = {"n": 0}

    def stop() -> bool:
        calls["n"] += 1
        return calls["n"] > 1  # after the first batch

    out = tmp_path / "s.mbtiles"
    first = mb.build(
        out,
        "https://t/{z}/{y}/{x}",
        "S",
        "S",
        BBOX,
        (10, 14),
        fetch=lambda _u: tile,
        sleep=lambda _s: None,
        stop=stop,
    )
    total = mb.count(BBOX, (10, 14))
    assert first["fetched"] == mb.BATCH_TILES < total
    rest = mb.build(
        out,
        "https://t/{z}/{y}/{x}",
        "S",
        "S",
        BBOX,
        (10, 14),
        fetch=lambda _u: tile,
        sleep=lambda _s: None,
    )
    assert rest["skipped"] == mb.BATCH_TILES
    assert rest["fetched"] == total - mb.BATCH_TILES
