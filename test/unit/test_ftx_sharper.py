"""Tests for ftx_sharper.py and ftx_sharper_page.py: sharper pictures (B-65).

The photo service is replaced, so nothing is downloaded. What is checked: which
squares come first, where each tile lands, that finished work is kept, and that a
person sees one map whose close views come from the add-ons.
"""

from __future__ import annotations

import io
import json
import sqlite3
import sys
import time
import urllib.error
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os" / "ftx-2027-iec"))
import ftx_places  # noqa: E402
import ftx_points  # noqa: E402
import ftx_sharper as sh  # noqa: E402
import ftx_sharper_page as pg  # noqa: E402

#: A made-up area, about 20 km a side, and places in different squares of it.
BOX = (-98.5, 39.1, -98.3, 39.3)
HOSPITAL, FUEL, START, TYPED = (
    (39.12, -98.48),
    (39.28, -98.32),
    (39.28, -98.48),
    (39.12, -98.32),
)
SQUARE_GB = sh.SQUARE_BYTES / 1e9
MAP = "aor-270123-1200-imagery"
ONE = "aor-270123-1200-close1"


def at(spot: tuple[float, float]) -> tuple[int, int]:
    return sh.tile_xy(spot[1], spot[0], 14)


# --- the order --------------------------------------------------------------------


def test_typed_places_come_first_then_starting_points_then_the_ticked_kinds() -> None:
    # A square crowded with hospitals must still not pass a point somebody chose.
    places = {"hospitals": [HOSPITAL] * 5000, "fuel": [FUEL]}
    ranked, matter = sh.order(BOX, places, [START], [TYPED])
    where = [ranked.index(at(s)) for s in (TYPED, START, HOSPITAL, FUEL)]
    assert where == sorted(where) and where[0] == 0
    assert set(ranked) == sh.cells_in(BOX) and len(ranked) == len(set(ranked))
    assert where[-1] < matter < len(ranked)


def test_a_hospital_outranks_a_fuel_station_and_bare_ground_starts_in_the_middle() -> (
    None
):
    ranked, matter = sh.order(BOX, {"fuel": [FUEL], "hospitals": [HOSPITAL]})
    assert ranked[0] == at(HOSPITAL)
    assert ranked.index(at(FUEL)) < matter
    assert sh.order(BOX, {})[0][0] == at((39.2, -98.4))


def test_every_kind_on_the_setup_page_has_a_say() -> None:
    """A kind added to the page later must be given a weight here too."""
    assert set(sh.WEIGHTS) == {layer.ident for layer in ftx_points.LAYERS}


def test_the_ticked_places_are_read_from_the_installed_lists(tmp_path: Path) -> None:
    kind = ftx_points.BY_ID["hospitals"]
    place = ftx_points.Place("1", "Test", *HOSPITAL, "x")
    # The name ftx_places.py installs it by, "1-hospitals.kml". This test once made up
    # its own, and no ticked place counted (virtual node, 2026-12-29, BB-119).
    named = ftx_places._named(kind, b"")["file"]
    (tmp_path / named).write_text(
        ftx_points.kml(kind, [place], "2027-01-01", "here"), "utf-8"
    )
    (tmp_path / ftx_points.file_name(ftx_points.BY_ID["fuel"])).write_text("damaged")
    assert sh.chosen_places(tmp_path) == {"hospitals": [HOSPITAL]}


@pytest.mark.parametrize("bad", ["here", "39.2", "91, 0", "39.2, 181", "1,2,3"])
def test_a_place_typed_wrong_is_named_by_its_line(bad: str) -> None:
    with pytest.raises(sh.SharperError, match="Line 2"):
        sh.typed_places(f"39.2, -98.4\n{bad}")


def test_typed_places_are_read_with_or_without_a_comma() -> None:
    assert sh.typed_places("39.2, -98.4\n\n 39.3 -98.5 ") == [
        (39.2, -98.4),
        (39.3, -98.5),
    ]


def test_the_first_group_is_small_and_the_limit_holds() -> None:
    plan = sh.make_plan(MAP, BOX, {"hospitals": [HOSPITAL]}, limit_gb=100 * SQUARE_GB)
    assert plan["squares"] == 100 == sum(len(a["squares"]) for a in plan["addons"])
    assert [len(a["squares"]) for a in plan["addons"]] == [30, 70]
    assert plan["addons"][0]["id"] == ONE
    assert plan["addons"][0]["squares"][0] == list(at(HOSPITAL))


def test_a_later_choice_adds_to_what_is_there() -> None:
    first = sh.make_plan(MAP, BOX, {}, limit_gb=30 * SQUARE_GB)
    done = frozenset(tuple(c) for c in first["addons"][0]["squares"])
    more = sh.make_plan(MAP, BOX, {}, typed=[TYPED], done=done, addons=1)
    assert more["addons"][0]["id"].endswith("close2")
    assert more["addons"][0]["squares"][0] == list(at(TYPED))
    assert not done & {tuple(c) for a in more["addons"] for c in a["squares"]}


def test_the_squares_that_matter_get_closer_when_all_are_sharp_and_there_is_room() -> (
    None
):
    kinds = {"hospitals": [HOSPITAL]}
    whole = sh.make_plan(MAP, BOX, kinds, typed=[TYPED], limit_gb=100)
    assert whole["squares"] == whole["area_squares"]
    fine = [a for a in whole["addons"] if a.get("zoom") == sh.CLOSEST]
    assert whole["addons"][-len(fine) :] == fine  # after every zoom 18
    assert fine[0]["id"] == "aor-270123-1200-fine1"
    assert fine[0]["squares"][0] == list(at(TYPED))
    assert whole["closest"] == whole["matter"] == sum(len(a["squares"]) for a in fine)
    # Only what is left under the limit, and nothing twice.
    zoom18 = whole["area_squares"] * sh.SQUARE_BYTES
    tight = (zoom18 + 2.5 * sh.FINE_BYTES) / 1e9
    assert sh.make_plan(MAP, BOX, kinds, typed=[TYPED], limit_gb=tight)["closest"] == 2
    assert sh.make_plan(MAP, BOX, kinds, limit_gb=zoom18 / 1e9)["closest"] == 0
    done = frozenset(tuple(c) for a in whole["addons"][:-1] for c in a["squares"])
    had = frozenset({at(TYPED)})
    more = sh.make_plan(MAP, BOX, kinds, (), [TYPED], 100, done, 9, 0, (had, 1))
    assert {a["id"][-5:] for a in more["addons"]} == {"fine2"}
    assert list(at(TYPED)) not in more["addons"][0]["squares"]


# --- the pictures -----------------------------------------------------------------


def photo(colour: tuple[int, int, int], left: int = 1024) -> bytes:
    """Return a picture with colour in its left columns and nothing in the rest."""
    image = pytest.importorskip("PIL.Image")
    whole = image.new("RGBA", (1024, 1024))
    whole.paste((*colour, 255), (0, 0, left, 1024))
    out = io.BytesIO()
    whole.save(out, "PNG")
    return out.getvalue()


def service(
    pictures: dict[str, bytes], gsd: dict[str, float] | None = None
) -> Callable[..., bytes]:
    def get(url: str, body: bytes | None = None) -> bytes:
        if body is not None:
            years = {"old": 2019, "new": 2023}
            return json.dumps(
                {
                    "features": [
                        {
                            "id": name,
                            "bbox": list(BOX),
                            "properties": {
                                "naip:year": str(years[name]),
                                "gsd": (gsd or {}).get(name),
                            },
                        }
                        for name in pictures
                    ]
                }
            ).encode()
        return next(p for name, p in pictures.items() if f"item={name}&" in url)

    return get


def middle(tile: bytes, x: int = 128) -> tuple[int, int, int]:
    image = pytest.importorskip("PIL.Image")
    with image.open(io.BytesIO(tile)) as p:
        assert p.size == (256, 256) and p.format == "JPEG"
        return p.convert("RGB").getpixel((x, 128))


def test_a_square_is_every_tile_of_both_zooms_and_an_older_photo_fills_gaps() -> None:
    red, blue = (200, 0, 0), (0, 0, 200)
    cell = at(HOSPITAL)
    tiles = sh.square(
        cell, service({"old": photo(blue), "new": photo(red, 512)}), workers=1
    )
    where = {(z, x, y) for z, x, y, _ in tiles}
    assert len(tiles) == len(where) == 256 + 64
    assert where == {
        (z, cell[0] * 2 ** (z - 14) + i, cell[1] * 2 ** (z - 14) + j)
        for z in (17, 18)
        for i in range(2 ** (z - 14))
        for j in range(2 ** (z - 14))
    }
    by = {t[:3]: t[3] for t in tiles}
    x, y = cell[0] * 16, cell[1] * 16
    left, right = middle(by[(18, x, y)]), middle(by[(18, x + 3, y)])
    assert left[0] > 150 > left[2] and right[2] > 150 > right[0]


def test_the_closest_zoom_comes_only_from_photos_that_show_more() -> None:
    red, blue = (200, 0, 0), (0, 0, 200)
    both = {"old": photo(blue), "new": photo(red)}
    cell = at(HOSPITAL)
    fine = sh.square(cell, service(both, {"new": 0.6, "old": 0.3}), closest=True)
    where = {(z, x, y) for z, x, y, _ in fine}
    first = (cell[0] * 32, cell[1] * 32)
    assert len(fine) == len(where) == 32 * 32 and {z for z, _, _ in where} == {19}
    assert min(x for _, x, _ in where) == first[0]
    assert max(y for _, _, y in where) == first[1] + 31
    assert middle(fine[0][3])[2] > 150  # the older photo, the finer one
    # 0.6 m a pixel is what zoom 18 shows already; not saying it is no promise.
    assert sh.square(cell, service(both, {"new": 0.6}), closest=True) == []


def test_a_part_no_photo_covers_is_left_to_the_map_below() -> None:
    assert sh.square(at(HOSPITAL), service({"new": photo((9, 9, 9), 500)})) == []
    assert sh.square(at(HOSPITAL), service({})) == []


def test_a_picture_is_tried_again_and_then_given_up() -> None:
    slept: list[float] = []

    def never(_url: str, _body: bytes | None = None) -> bytes:
        raise urllib.error.URLError("away")

    with pytest.raises(OSError, match="away"):
        sh.square(at(HOSPITAL), never, slept.append)
    assert len(slept) == sh.TRIES - 1


# --- making and installing --------------------------------------------------------


class Root:
    """The root step: installs what is asked for, as ftx_setup.py apply does."""

    def __init__(self, tmp: Path) -> None:
        """Make a node that has the basic map."""
        self.staging, self.maps = tmp / "st", tmp / "maps"
        self.maps.mkdir()
        self.asked: list[str] = []
        with sqlite3.connect(self.maps / f"{MAP}.mbtiles") as db:
            db.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
            box = ",".join(str(v) for v in BOX)
            db.execute("INSERT INTO metadata VALUES ('bounds', ?)", (box,))

    def __call__(self, request: dict[str, Any]) -> None:
        """Move each asked-for map from staging into use."""
        for m in request["add"]:
            self.asked.append(m["id"])
            name = f"{m['id']}.mbtiles"
            (self.staging / name).replace(self.maps / name)


def tiles_of(cell: tuple[int, int]) -> list[sh.Tile]:
    return [(17, cell[0] * 8, cell[1] * 8, b"\xff\xd8\xff" + str(cell).encode())]


def test_a_square_is_counted_as_what_it_takes() -> None:
    """A square was taken for a quarter of its tiles, so 8 GB would have been 30."""
    tiles = sum(4 ** (zoom - sh.CELL_ZOOM) for zoom in range(sh.FIRST, sh.DEEPEST + 1))
    assert tiles == 320
    assert 10_000 * tiles < sh.SQUARE_BYTES < 20_000 * tiles


def test_large_pictures_stop_at_the_limit_and_what_is_there_is_used(
    tmp_path: Path,
) -> None:
    root = Root(tmp_path)

    def large(cell: tuple[int, int]) -> list[sh.Tile]:
        return [(17, cell[0] * 8, cell[1] * 8, bytes(2 * sh.SQUARE_BYTES))]

    plan = sh.make_plan(MAP, BOX, {}, limit_gb=5 * SQUARE_GB)
    s = job(root, plan, make=large)
    s.run()
    assert s.state["finished"] and s.state["done"] == 2 and root.asked == [ONE]
    held = sh.already(root.maps, MAP)
    assert held[2] <= 5 * sh.SQUARE_BYTES
    # The same limit again leaves nothing to do; a larger one goes on.
    assert not sh.make_plan(MAP, BOX, {}, (), (), 5 * SQUARE_GB, *held)["addons"]
    assert sh.make_plan(MAP, BOX, {}, (), (), 9 * SQUARE_GB, *held)["squares"] == 4


def job(root: Root, plan: dict[str, Any], **changes: Any) -> sh.Sharpen:  # noqa: ANN401
    kept = {"make": tiles_of, "free_bytes": lambda: 10**12, "sleep": lambda _s: None}
    root.staging.mkdir(exist_ok=True)
    return sh.Sharpen(
        plan, root.staging, root.maps, root, lambda: False, **(kept | changes)
    )


def test_each_group_is_installed_when_it_is_finished(tmp_path: Path) -> None:
    root = Root(tmp_path)
    plan = sh.make_plan(MAP, BOX, {"hospitals": [HOSPITAL]}, limit_gb=100 * SQUARE_GB)
    s = job(root, plan)
    s.run()
    assert s.state["finished"] and not s.state["error"] and s.state["done"] == 100
    assert root.asked == [ONE, ONE[:-1] + "2"]
    with sqlite3.connect(root.maps / f"{ONE}.mbtiles") as db:
        meta = dict(db.execute("SELECT name, value FROM metadata"))
        x, y = at(HOSPITAL)
        # MBTiles counts rows from the south.
        row = (17, x * 8, 2**17 - 1 - y * 8)
        found = db.execute(
            "SELECT count(*) FROM tiles WHERE zoom_level=? AND tile_column=? "
            "AND tile_row=?",
            row,
        ).fetchone()
    assert found == (1,)
    assert (meta["minzoom"], meta["maxzoom"], meta["format"]) == ("17", "18", "jpg")
    assert "ftx_copy_only" in meta
    assert sh.already(root.maps, MAP)[1] == 2
    assert len(sh.already(root.maps, MAP)[0]) == 100


def test_the_closest_pictures_are_installed_and_a_batch_without_any_is_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Root(tmp_path)
    monkeypatch.setattr(sh, "FINE_BATCHES", (1, 80))
    plan = sh.make_plan(MAP, BOX, {"hospitals": [HOSPITAL]}, typed=[TYPED])
    plan["addons"] = [a for a in plan["addons"] if "zoom" in a]

    def closest(cell: tuple[int, int]) -> list[sh.Tile]:
        # Where the first place is, no photo is that sharp.
        here = (19, cell[0] * 32, cell[1] * 32, b"\xff\xd8\xff")
        return [] if cell == at(TYPED) else [here]

    s = job(root, plan, make_closest=closest)
    s.run()
    assert s.state["finished"] and root.asked == ["aor-270123-1200-fine2"]
    with sqlite3.connect(root.maps / "aor-270123-1200-fine2.mbtiles") as db:
        meta = dict(db.execute("SELECT name, value FROM metadata"))
    assert (meta["minzoom"], meta["maxzoom"]) == ("19", "19")
    done, last = sh.already_fine(root.maps, MAP)
    assert last == 2 and at(HOSPITAL) in done and at(TYPED) not in done
    # They count against the limit, and not as squares with a zoom 18.
    squares, addons, used = sh.already(root.maps, MAP)
    assert not squares and not addons and used > 0


def test_all_maps_share_one_limit_and_the_card_keeps_some_space(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert sh.DEFAULT_LIMIT_GB == 20
    root = Root(tmp_path)
    (root.maps / "other.mbtiles").write_bytes(bytes(3_000_000))
    (root.maps / f"{ONE}.mbtiles").write_bytes(b"")
    monkeypatch.setattr(sh, "already", lambda *_: (frozenset(), 1, 0))
    others = sum(p.stat().st_size for p in root.maps.glob("*.mbtiles"))
    much = sh.room_for(root.maps, MAP, 20, 10**12)
    assert much == pytest.approx(20 - others / 1e9)
    # A small card: what is free, less what must stay so.
    small = sh.room_for(root.maps, MAP, 20, sh.KEEP_FREE_BYTES + 10**9)
    assert small == pytest.approx(1)


def test_no_room_is_said_with_what_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = desk(Root(tmp_path), monkeypatch)
    monkeypatch.setattr(pg.SharperPage, "free", lambda _s: 0)
    said = page.from_form({})
    assert "All maps may take 20 GB" in said and "larger card" in said
    assert page.job is None


def test_the_page_says_when_places_get_closer_still(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Root(tmp_path)
    page = desk(root, monkeypatch)
    page.job = job(root, sh.make_plan(MAP, BOX, {"hospitals": [HOSPITAL]}))
    state = page.job.state
    state["running"], state["done"] = True, state["total"] + 1
    assert f"closer still: 1 of {state['closest']}" in page.status("c")
    state["done"] = 1
    assert "squares in all" in page.status("c")


def test_a_restart_goes_on_and_downloads_no_square_twice(tmp_path: Path) -> None:
    root = Root(tmp_path)
    plan = sh.make_plan(MAP, BOX, {}, limit_gb=30 * SQUARE_GB)
    made: list[Any] = []

    def cut_off(cell: tuple[int, int]) -> list[sh.Tile]:
        if len(made) == 7:
            raise MemoryError("the power went")
        made.append(cell)
        return tiles_of(cell)

    first = job(root, plan, make=cut_off)
    (root.staging / sh.PLAN).write_text(json.dumps(plan))
    first.run()
    left = sh.unfinished(root.staging)
    assert left == plan and not root.asked

    def after(cell: tuple[int, int]) -> list[sh.Tile]:
        made.append(cell)
        return tiles_of(cell)

    second = job(root, left, make=after)
    second.run()
    assert second.state["done"] == 30 == len(made) == len(set(made))
    assert root.asked == [ONE] and sh.unfinished(root.staging) is None


def test_stop_installs_what_is_finished(tmp_path: Path) -> None:
    root = Root(tmp_path)
    s = job(root, sh.make_plan(MAP, BOX, {}))

    def make(cell: tuple[int, int]) -> list[sh.Tile]:
        if s.state["done"] == 4:
            s.stop()
        return tiles_of(cell)

    s.make = make
    s.run()
    assert root.asked == [ONE] and not s.state["finished"] and not s.state["error"]
    assert len(sh.already(root.maps, MAP)[0]) == 5


def test_stop_does_not_wait_for_a_slow_service_to_finish_the_square() -> None:
    asked: list[str] = []

    def slow(url: str, _body: bytes | None = None) -> bytes:
        asked.append(url)
        raise TimeoutError

    with pytest.raises(OSError):
        sh.square((3712, 6250), slow, lambda _s: None, stopped=lambda: len(asked) > 0)
    assert len(asked) == 1


def test_no_internet_waits_and_one_bad_square_does_not(tmp_path: Path) -> None:
    root = Root(tmp_path)
    plan = sh.make_plan(MAP, BOX, {}, limit_gb=5 * SQUARE_GB)
    slept: list[float] = []
    away = iter([urllib.error.URLError("away")] * 20)
    bad = tuple(plan["addons"][0]["squares"][1])

    def make(cell: tuple[int, int]) -> list[sh.Tile]:
        if (gone := next(away, None)) is not None:
            raise gone
        if cell == bad:
            raise urllib.error.HTTPError("x", 500, "broken", None, None)  # type: ignore[arg-type]
        return tiles_of(cell)

    s = job(root, plan, make=make, sleep=slept.append)
    s.run()
    assert s.state["finished"] and s.state["skipped"] == 1
    assert slept.count(sh.WAIT_S) == 20 + sh.FAILS_IN_A_ROW - 1


def test_a_full_card_stops_it_and_says_so(tmp_path: Path) -> None:
    root = Root(tmp_path)
    s = job(root, sh.make_plan(MAP, BOX, {}), free_bytes=lambda: 1)
    s.run()
    assert "nearly full" in s.state["error"] and not root.asked


# --- the setup page ---------------------------------------------------------------


def soon(ready: Callable[[], object]) -> None:
    until = time.monotonic() + 60  # a busy computer is slow, not wrong
    while not ready():
        assert time.monotonic() < until, "it never happened"
        time.sleep(0.01)


def desk(root: Root, monkeypatch: pytest.MonkeyPatch) -> pg.SharperPage:
    monkeypatch.setattr(sh.Sharpen.__init__, "__defaults__", (tiles_of, None, tiles_of))
    monkeypatch.setattr(sh, "KEEP_FREE_BYTES", 0)
    monkeypatch.setattr(sh, "BATCHES", (5, 5))
    return pg.SharperPage(
        root.staging,
        root.maps,
        root.maps / "points",
        root,
        lambda: False,
        lambda: True,
        starting=root.maps / "start.json",
        sleep=lambda _s: time.sleep(0.01),
    )


def test_it_starts_by_itself_once_the_maps_and_places_are_here(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Root(tmp_path)
    page = desk(root, monkeypatch)
    busy = [True]
    page.after(MAP, BOX, "39.12, -98.32", "1", lambda: busy[0])
    time.sleep(0.05)
    assert page.job is None and "by themselves" in page.status("c")
    busy[0] = False
    soon(lambda: page.job and page.job.state["finished"])
    assert page.job is not None
    assert page.job.plan["addons"][0]["squares"][0] == list(at(TYPED))
    assert "as sharp as the limit allows" in page.status("c")


def test_a_map_that_did_not_finish_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = desk(Root(tmp_path), monkeypatch)
    page.after("aor-270124-1200-imagery", BOX, "", "", lambda: False)
    soon(lambda: "did not finish" in page.later)
    assert page.job is None


def test_bad_typing_is_refused_before_anything_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = desk(Root(tmp_path), monkeypatch)
    for typed, limit in (("nowhere", "8"), ("", "nan"), ("", "0"), ("", "x")):
        with pytest.raises(sh.SharperError):
            page.after(MAP, BOX, typed, limit, lambda: False)
    assert page.job is None and not page.later


def test_the_page_says_to_finish_before_people_join(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = desk(Root(tmp_path), monkeypatch)
    assert "before people join" in page.choice()


def test_the_page_says_that_it_is_stopping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Root(tmp_path)
    page = desk(root, monkeypatch)
    page.job = job(root, sh.make_plan(MAP, BOX, {}))
    page.job.state["running"] = True
    assert "Stop (finished" in page.status("c")
    page.halt()
    assert "Stopping" in page.status("c") and "<button" not in page.status("c")


def test_the_map_already_here_can_be_made_sharper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Root(tmp_path)
    page = desk(root, monkeypatch)
    assert "Make the map here sharper" in page.status("c")
    assert "downloading" in page.from_form({"sharper_gb": "1"})
    soon(lambda: page.job and page.job.state["finished"])
    assert "sharp already" in page.from_form({"sharper_gb": "1"})
    page.online = lambda: False
    assert "no internet" in page.from_form({})
