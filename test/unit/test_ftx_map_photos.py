"""Tests for tools/ftx-map-photos.py: the detailed satellite tiles and their order.

The photo service and the worker processes are replaced: a square's tiles are
made here, and the jobs run in this process. What is checked is the order the
tool makes zooms in, where each tile lands, and that the file stays under its
limit with no zoom 19 over a missing zoom 18. Cutting real JPEG tiles needs numpy
and pillow, which the builder's computer has and the pinned CI toolchain does not,
so that one test is skipped without them. Reading a real NAIP photo needs rasterio
and the internet, and is not covered here.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import sqlite3
import sys
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, file: str) -> Any:  # noqa: ANN401
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ph = _load("ftx_map_photos", "ftx-map-photos.py")
mp = _load("ftx_map_plan", "ftx-map-plan.py")

#: A public example area, not an exercise area: the planner tests' box.
BOX = (-105.3, 39.9, -105.1, 40.1)


class InlinePool:
    """multiprocessing's Pool, run in this process, so the patches apply."""

    def __init__(self, _workers: int) -> None:  # noqa: D107
        self.terminated = False

    def __enter__(self) -> InlinePool:  # noqa: D105
        return self

    def __exit__(self, *_: object) -> None:  # noqa: D105
        return None

    def imap_unordered(  # noqa: D102
        self, fn: Callable[[Any], Any], jobs: Iterable[Any]
    ) -> Iterator[Any]:
        for job in jobs:
            if self.terminated:
                return
            yield fn(job)

    def terminate(self) -> None:  # noqa: D102
        self.terminated = True


def noise(
    x: int, y: int, deepest: int, hrefs: list[str]
) -> tuple[tuple[int, int, int], float]:
    """Stand in for a square's picture, which only fake_cut reads."""
    assert hrefs, "a square was made with no photo over it"
    return (x, y, deepest), 0.0


def fake_cut(
    x: int,
    y: int,
    deepest: int,
    pixels: tuple[int, int, int],
    first: int,
) -> Iterator[tuple[int, int, int, bytes]]:
    """Yield the tiles cut() would, each of a size that differs by tile."""
    assert pixels == (x, y, deepest)
    for zoom in range(deepest, first - 1, -1):
        across = 2 ** (zoom - ph.CELL_ZOOM)
        for i in range(across):
            for j in range(across):
                tile = (zoom, x * across + i, y * across + j)
                seed = hashlib.sha256(repr(tile).encode()).digest()
                yield (*tile, seed * (2 + seed[0] % 4))


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """No internet, no worker processes, no image packages."""
    monkeypatch.setattr(ph, "picture", noise)
    monkeypatch.setattr(ph, "cut", fake_cut)
    monkeypatch.setattr(
        ph, "photos", lambda bbox: [{"bbox": [-180, -85, 180, 85], "href": "p"}]
    )
    monkeypatch.setattr(
        ph,
        "multiprocessing",
        SimpleNamespace(get_context=lambda _how: SimpleNamespace(Pool=InlinePool)),
    )


def cells(n: int, first: tuple[int, int] = (3000, 6000)) -> list[list[int]]:
    """Make n squares in a row, the most important first."""
    return [[first[0] + i, first[1]] for i in range(n)]


def a_plan(detail: dict[str, list[list[int]]], limit_gb: float = 1.0) -> dict:
    return {
        "bbox": list(BOX),
        "limit_gb": limit_gb,
        "base_zooms": [10, 16],
        "detail": detail,
    }


def build(tmp: Path, plan: dict, *args: str) -> tuple[int, Path]:
    (tmp / "plan.json").write_text(json.dumps(plan))
    out = tmp / "imagery.mbtiles"
    code = ph.main(["--plan", str(tmp / "plan.json"), "--out", str(out), *args])
    return code, out


def zooms_of(out: Path) -> dict[tuple[int, int], set[int]]:
    """For each zoom 14 square, the zooms it has tiles at."""
    db = sqlite3.connect(out)
    found: dict[tuple[int, int], set[int]] = {}
    for z, col, row in db.execute(
        "SELECT zoom_level, tile_column, tile_row FROM tiles"
    ):
        y = ph.mb.tms_row(z, row)
        shift = 2 ** (z - ph.CELL_ZOOM)
        found.setdefault((col // shift, y // shift), set()).add(z)
    db.close()
    return found


def square_bytes(out: Path) -> dict[int, int]:
    db = sqlite3.connect(out)
    sizes = dict(
        db.execute(
            "SELECT zoom_level, sum(length(tile_data)) FROM tiles GROUP BY zoom_level"
        )
    )
    db.close()
    return sizes


# The arithmetic.


@pytest.mark.parametrize("lon, lat", [(-105.27, 40.01), (0.1, 0.1), (151.2, -33.9)])
def test_a_square_s_bounds_hold_its_own_middle(lon: float, lat: float) -> None:
    x, y = ph.mb.tile_xy(lon, lat, ph.CELL_ZOOM)
    west, south, east, north = ph.cell_bounds(x, y)
    assert west < east and south < north
    middle = ph.to_degrees((west + east) / 2, (south + north) / 2)
    assert ph.mb.tile_xy(*middle, ph.CELL_ZOOM) == (x, y)


def test_photos_over_a_square_nearest_middle_first() -> None:
    x, y = ph.mb.tile_xy(-105.2, 40.0, ph.CELL_ZOOM)
    (w, s), (e, n) = (
        ph.to_degrees(*ph.cell_bounds(x, y)[:2]),
        ph.to_degrees(*ph.cell_bounds(x, y)[2:]),
    )
    listed = [
        {"bbox": [w - 0.05, s - 0.05, w + 0.001, n + 0.05], "href": "edge"},
        {"bbox": [w - 0.01, s - 0.01, e + 0.01, n + 0.01], "href": "centred"},
        {"bbox": [e + 0.01, s, e + 0.05, n], "href": "beside"},
    ]
    assert ph.over(x, y, listed) == ["centred", "edge"]


def test_each_square_takes_its_newest_photos_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bug hunt: the newest year over the whole box left older-flown squares bare."""

    def feature(year: int, href: str, box: list[float]) -> dict[str, Any]:
        return {
            "bbox": box,
            "properties": {"naip:year": str(year)},
            "assets": {"image": {"href": href}},
        }

    whole, west = [0.0, 0.0, 1.0, 1.0], [-1.0, 0.0, 0.0, 1.0]
    pages = {
        ph.SEARCH: {
            "features": [feature(2021, "old", whole), feature(2023, "new-1", whole)],
            "links": [{"rel": "next", "href": "page-2", "body": {"token": "t"}}],
        },
        "page-2": {"features": [feature(2019, "west-only", west)], "links": []},
    }
    asked: list[tuple[str, Any]] = []

    def ask(url: str, body: Any = None) -> dict[str, Any]:  # noqa: ANN401
        asked.append((url, body))
        return pages[url]

    monkeypatch.setattr(ph, "ask", ask)
    listed = ph.photos([-1, 0, 1, 1])
    assert [p["href"] for p in listed] == ["old", "new-1", "west-only"]
    assert asked[1] == ("page-2", {"token": "t"})
    # Inside the newer flights: the newest first, an older one only fills gaps.
    assert ph.over(*ph.mb.tile_xy(0.5, 0.5, ph.CELL_ZOOM), listed) == ["new-1", "old"]
    # Flown only in 2019: that photo, not nothing.
    assert ph.over(*ph.mb.tile_xy(-0.5, 0.5, ph.CELL_ZOOM), listed) == ["west-only"]


# One square.


def test_tiles_land_where_their_part_of_the_picture_is() -> None:
    np = pytest.importorskip("numpy")
    pytest.importorskip("PIL")
    x, y = 3000, 6000
    across = 2 ** (ph.BASE_DETAIL - ph.CELL_ZOOM)
    pixels = np.zeros((across * ph.TILE_PX,) * 2 + (3,), np.uint8)
    pixels[: ph.TILE_PX, : ph.TILE_PX] = (255, 0, 0)  # the top-left tile is red
    tiles = list(ph.cut(x, y, ph.BASE_DETAIL, pixels, ph.FIRST_DETAIL))
    by_zoom: dict[int, int] = {}
    for z, *_ in tiles:
        by_zoom[z] = by_zoom.get(z, 0) + 1
    assert by_zoom == {18: 16 * 16, 17: 8 * 8}
    assert [t[0] for t in tiles] == sorted((t[0] for t in tiles), reverse=True)
    red = {(z, tx, ty) for z, tx, ty, data in tiles if _mean(data)[0] > 200}
    assert red == {(18, x * 16, y * 16)}
    seventeen = next(d for z, tx, ty, d in tiles if (z, tx, ty) == (17, x * 8, y * 8))
    r, g, _b = _mean(seventeen)
    assert 40 < r < 90 and g < 10  # a quarter of it is red at half the size


def _mean(jpeg: bytes) -> tuple[float, ...]:
    import numpy as np
    from PIL import Image

    image = Image.open(io.BytesIO(jpeg))
    assert image.format == "JPEG" and image.size == (ph.TILE_PX, ph.TILE_PX)
    return tuple(np.asarray(image).reshape(-1, 3).mean(axis=0))


def test_a_failed_square_gives_only_the_kind_of_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fails(*_: object) -> None:
        raise OSError("https://example.test/photo.tif?sig=SECRET failed")

    slept: list[float] = []
    monkeypatch.setattr(ph, "picture", fails)
    monkeypatch.setattr(ph.time, "sleep", slept.append)
    job, tiles, empty, why = ph.work(((1, 2, 18), ["href"], 17))
    assert (job, tiles, empty, why) == ((1, 2, 18), [], 1.0, "OSError")
    assert len(slept) == ph.RETRIES


def test_a_square_with_no_photo_is_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ph.time, "sleep", pytest.fail)
    assert ph.work(((1, 2, 18), [], 17))[3] == "no photo"


# Reading the plan and the file.


def test_squares_take_their_deepest_zoom_from_the_plan() -> None:
    full = a_plan({"17": cells(3), "18": cells(3), "19": cells(1)})
    assert ph.squares(full) == [(*c, 18) for c in cells(3)]
    part = a_plan({"17": cells(3), "18": cells(2)})
    assert ph.squares(part) == [*((*c, 18) for c in cells(2)), (*cells(3)[2], 17)]
    assert ph.squares(a_plan({"17": cells(2)})) == [(*c, 17) for c in cells(2)]
    assert ph.squares(a_plan({})) == []


def test_a_square_s_size_counts_only_when_every_tile_is_there(tmp_path: Path) -> None:
    db = ph.mb.create(tmp_path / "t.mbtiles")
    x, y, z = 3000, 6000, 17
    tiles = [
        (z, x * 8 + i, ph.mb.tms_row(z, y * 8 + j)) for i in range(8) for j in range(8)
    ]
    db.executemany(
        "INSERT INTO tiles VALUES (?, ?, ?, ?)", [(*t, b"ab") for t in tiles[:-1]]
    )
    assert ph.tile_size(db, x, y, z) is None
    db.execute("INSERT INTO tiles VALUES (?, ?, ?, ?)", (*tiles[-1], b"abc"))
    assert ph.tile_size(db, x, y, z) == 63 * 2 + 3
    # The square beside it shares no tile with it.
    assert ph.tile_size(db, x + 1, y, z) is None
    assert ph.tile_size(db, x, y + 1, z) is None


def test_zoom_19_goes_in_order_until_it_does_not_fit(tmp_path: Path) -> None:
    db = ph.mb.create(tmp_path / "t.mbtiles")
    order = [(3000 + i, 6000) for i in range(4)]
    for x, y in order:
        _fill(db, x, y, 18, 100)  # 256 tiles of 100 bytes
    each = int(256 * 100 * ph.CLOSEST_RATIO * ph.FILE_OVERHEAD)
    assert ph.closest(db, order, 2 * each + 1) == [(*c, 19) for c in order[:2]]
    # A square already made is not made again, and its real size is used.
    _fill(db, *order[0], 19, 100)  # 1024 tiles: 4 bytes of zoom 19 a byte of 18
    each = int(256 * 100 * 4 * ph.FILE_OVERHEAD)
    assert ph.closest(db, order, 2 * each + 1) == [(*c, 19) for c in order[1:3]]
    assert ph.closest(db, [], 10**9) == []


def test_zoom_19_skips_a_square_whose_zoom_18_was_never_made(tmp_path: Path) -> None:
    """Bug hunt: such a square cost nothing, so it came first, with a gap under it."""
    db = ph.mb.create(tmp_path / "t.mbtiles")
    order = [(3000 + i, 6000) for i in range(3)]
    _fill(db, *order[2], 18, 100)  # the first two were cut off by the limit
    each = int(256 * 100 * ph.CLOSEST_RATIO * ph.FILE_OVERHEAD)
    assert ph.closest(db, order, each + 1) == [(*order[2], 19)]


def _fill(db: sqlite3.Connection, x: int, y: int, z: int, size: int) -> None:
    across = 2 ** (z - ph.CELL_ZOOM)
    db.executemany(
        "INSERT INTO tiles VALUES (?, ?, ?, ?)",
        [
            (z, x * across + i, ph.mb.tms_row(z, y * across + j), b"x" * size)
            for i in range(across)
            for j in range(across)
        ],
    )


# The whole build, with the photos made here.


def test_zoom_17_and_18_everywhere_then_19_in_order(
    offline: None, tmp_path: Path
) -> None:
    squares = cells(6)
    plan = a_plan({"17": squares, "18": squares, "19": squares})
    # Learn what the squares come to, then allow zoom 19 on about half of them.
    (tmp_path / "all").mkdir()
    code, out = build(tmp_path / "all", plan, "--limit-gb", "1")
    assert code == 0
    assert zooms_of(out) == {tuple(c): {17, 18, 19} for c in squares}
    limit = out.stat().st_size - square_bytes(out)[19] // 2
    code, out = build(tmp_path, plan, "--limit-gb", str(limit / 1e9))
    assert code == 0
    assert out.stat().st_size <= limit
    found = zooms_of(out)
    assert all(found[tuple(c)] >= {17, 18} for c in squares)
    with_19 = [c for c in squares if 19 in found[tuple(c)]]
    assert 0 < len(with_19) < len(squares)
    assert with_19 == squares[: len(with_19)], "zoom 19 skipped a more important square"


def test_a_stopped_build_continues_without_making_anything_twice(
    offline: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    squares = cells(4)
    plan = a_plan({"17": squares, "18": squares})
    code, out = build(tmp_path, plan, "--squares", "2")
    assert code == 0
    assert {k for k, v in zooms_of(out).items() if 18 in v} == {
        tuple(c) for c in squares[:2]
    }
    made: list[tuple[int, int, int]] = []

    def counted(x: int, y: int, deepest: int, hrefs: list[str]) -> tuple[Any, float]:
        made.append((x, y, deepest))
        return noise(x, y, deepest, hrefs)

    monkeypatch.setattr(ph, "picture", counted)
    code, out = build(tmp_path, plan)
    assert code == 0
    assert [m for m in made if m[2] == 18] == [(*c, 18) for c in squares[2:]]
    made.clear()
    assert build(tmp_path, plan)[0] == 0
    assert made == []


def test_a_plan_that_stopped_at_zoom_17_makes_zoom_17_only(
    offline: None, tmp_path: Path
) -> None:
    plan = a_plan({"17": cells(3)})
    code, out = build(tmp_path, plan)
    assert code == 0
    assert zooms_of(out) == {tuple(c): {17} for c in cells(3)}


def test_squares_without_zoom_18_get_their_zoom_17(
    offline: None, tmp_path: Path
) -> None:
    plan = a_plan({"17": cells(3), "18": cells(1)})
    code, out = build(tmp_path, plan)
    assert code == 0
    found = zooms_of(out)
    assert found[tuple(cells(3)[0])] == {17, 18, 19}
    assert found[tuple(cells(3)[1])] == found[tuple(cells(3)[2])] == {17}


def test_the_plan_s_limit_is_used_when_none_is_given(
    offline: None, tmp_path: Path
) -> None:
    squares = cells(4)
    plan = a_plan({"17": squares, "18": squares}, limit_gb=1e-9)
    code, out = build(tmp_path, plan)
    assert code == 0
    assert zooms_of(out) == {}
    code, out = build(tmp_path, plan, "--limit-gb", "1")
    assert code == 0
    assert zooms_of(out) == {tuple(c): {17, 18, 19} for c in squares}


def test_a_failed_square_leaves_zoom_19_for_the_next_run(
    offline: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    squares = cells(3)

    def second_fails(x: int, y: int, deepest: int, hrefs: list[str]) -> Any:  # noqa: ANN401
        if x == squares[1][0]:
            raise OSError("no answer")
        return noise(x, y, deepest, hrefs)

    monkeypatch.setattr(ph, "picture", second_fails)
    monkeypatch.setattr(ph.time, "sleep", lambda _s: None)
    code, out = build(tmp_path, a_plan({"17": squares, "18": squares}))
    assert code == 1
    assert 19 not in set().union(*zooms_of(out).values())
    meta = dict(sqlite3.connect(out).execute("SELECT name, value FROM metadata"))
    assert meta["maxzoom"] == "18" and meta["format"] == "jpg"
    # The photos cannot be fetched again from the map server: nodes copy it.
    assert ph.mb.COPY_ONLY_KEY in meta


def test_a_real_plan_s_squares_are_what_the_tool_reads() -> None:
    plan = mp.plan(BOX, [], 2.0)
    order = ph.squares(json.loads(json.dumps(plan)))
    assert len(order) == len(plan["detail"]["17"])
    assert {(x, y) for x, y, z in order if z == 18} == {
        tuple(c) for c in plan["detail"].get("18", [])
    }


def test_the_command_line_defaults() -> None:
    seen: list[argparse.Namespace] = []
    original = ph.run
    try:
        ph.run = lambda a: seen.append(a) or 0
        assert ph.main(["--plan", "p", "--out", "o"]) == 0
    finally:
        ph.run = original
    assert seen[0].limit_gb is None and seen[0].squares == 0
