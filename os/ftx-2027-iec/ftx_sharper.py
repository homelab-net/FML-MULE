#!/usr/bin/env python3
"""Fetch sharper satellite pictures for the squares that matter most (FTX, B-65).

The setup page's maps stop at zoom 16, where the public tiles stop (BB-89). This
goes on from there while the maps are already in use. The Program Owner,
2026-12-29: "Make sure the sharper pictures patch and download by priority squares
(cross mapped and referenced against the layers list and places people can put in
their package and more) makes it into the production unit".

A square is one zoom 14 tile, about 1.9 km a side at 40 degrees north. The order:

1. Places the administrator typed, then the starting points every phone gets.
2. Squares with the places ticked on the setup page, by WEIGHTS.
3. The rest of the area, from the middle out.
4. If the space allows, the squares of 1 and 2 again, one zoom closer.

The pictures come as finished squares from Microsoft's Planetary Computer, which
cuts them from NAIP, the US aerial photo set tools/ftx-map-photos.py uses on a
computer. So a node needs only Pillow, and holds one picture at a time.

They are kept in add-on maps beside the map they sharpen, <set>-close1 and up,
then <set>-fine1 and up for the closest zoom,
installed one by one as each is finished. The map in use is never rewritten, its
address on the phones never changes, and another node copies each add-on once.
ftx_closeup.py looks in them first.
"""

from __future__ import annotations

import contextlib
import io
import json
import math
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import ftx_points

Cell = tuple[int, int]
Box = tuple[float, float, float, float]
Spot = tuple[float, float]
Tile = tuple[int, int, int, bytes]

CELL_ZOOM = 14
#: The add-ons hold these zooms. Zoom 18 is about 0.46 m a pixel at 40 degrees north.
FIRST, DEEPEST = 17, 18
#: The closest zoom, 0.23 m, for the squares that matter only. It is four times the
#: download, and shows more only where the photo is finer than zoom 18. NAIP is 0.3 m
#: in some states (Colorado 2023, Kansas 2025) and 0.6 m in others (California, Texas
#: and Wyoming 2024): the service's own "gsd", asked 2026-12-29.
CLOSEST, CLOSEST_GSD_M = 19, 0.45
#: The setup page's map that add-ons sharpen, and their own names. ftx_render.py
#: leaves the add-ons out of every list a person sees.
BASE = re.compile(r"(aor-\d{6}-\d{4})-imagery")
ADDON = re.compile(r"(aor-\d{6}-\d{4})-(?:close[1-9]|fine[1-3])")
#: Squares in each add-on. Small first, so the most important places are sharp
#: within the hour; then larger, so a whole area makes no more than nine.
BATCHES = (30, 100, 300, 600, 1000, 1000, 1000, 1000, 1000)
#: The same for the closest zoom: about 2 minutes and 15 MB a square, so 300 is a
#: night and 4.5 GB.
FINE_BATCHES = (20, 80, 200)

#: Kind of place on the setup page (ftx_points.LAYERS): how much it counts, and how
#: far around it, in km. In line with tools/ftx-map-plan.py's; chosen, not measured.
WEIGHTS: dict[str, tuple[float, float]] = {
    "hospitals": (10, 0.6),
    "airfields": (8, 1.0),
    "shelters": (7, 0.5),
    "fire-ems": (6, 0.5),
    "police": (6, 0.5),
    "aid-hubs": (5, 0.4),
    "clinics": (5, 0.4),
    "trailheads": (5, 0.6),
    "campgrounds": (4, 0.6),
    "boat-launches": (4, 0.4),
    "bridges": (4, 0.4),
    "water-points": (4, 0.3),
    "towers": (4, 0.4),
    "fuel": (3, 0.3),
    "food": (3, 0.3),
    "pharmacies": (3, 0.3),
    "schools": (3, 0.4),
    "nursing-homes": (3, 0.3),
    "chemicals": (3, 0.5),
    "dams": (3, 0.5),
    "water-plants": (2, 0.4),
    "power-plants": (2, 0.5),
    "hardware": (2, 0.3),
    "prisons": (2, 0.4),
    "wastewater": (1, 0.4),
}
#: A typed place outranks a starting point, and both outrank every scored square.
TYPED, STARTING = 100_000.0, 10_000.0
TYPED_KM, STARTING_KM = 1.5, 1.0
#: Most typed places, and starting points used.
MOST_TYPED = 20
KM_PER_DEGREE = 111.195

SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
PICTURE = (
    "https://planetarycomputer.microsoft.com/api/data/v1/item/bbox/"
    "{w:.8f},{s:.8f},{e:.8f},{n:.8f}/{px}x{px}.png"
)
ATTRIBUTION = "USDA NAIP aerial photos (public domain)"
USER_AGENT = "FML-MULE-ftx/1.0"
TILE_PX = 256
#: One picture is this many zoom 18 tiles a side: 1,024 pixels, about 4 MB open.
PART_TILES = 4
JPEG_QUALITY = 75
#: At once, over the internet. The service is shared by everyone, so few.
WORKERS = 3
TIMEOUT_S = 40.0
TRIES = 3
#: A square is 64 tiles at zoom 17 and 256 at zoom 18. Measured: 10 KB each in
#: Kansas farmland, 16.5 KB in the Colorado Springs map; the larger, so that a plan
#: seldom ends early. What is stored is measured too, and never passes the limit.
SQUARE_BYTES = 5_300_000
#: The same at zoom 19 alone: 3.33 times the zoom 18 part, measured on 40 squares by
#: tools/ftx-map-photos.py.
FINE_BYTES = 15_000_000
#: The most for all maps together when nothing else is chosen, and what must stay free
#: on the card. The Program Owner, 2026-12-29: 20 GB of maps, on a 32 GB card that also
#: holds the software and "a little extra space for files and other things". Without
#: its maps a node used about 7 GB that day.
DEFAULT_LIMIT_GB = 20.0
KEEP_FREE_BYTES = 3 * 1024**3
#: Squares that fail in a row before it waits for the internet to come back.
FAILS_IN_A_ROW = 5
WAIT_S = 120.0
#: How long the root step may take: it reads each new add-on whole, about 30 s for
#: each GB on a Pi 4 (BB-90), and may have a map set to install first.
INSTALL_WAIT_S = 1800.0
#: In the setup staging folder: what is being made, so a restart goes on with it.
PLAN = "sharper.json"


class SharperError(ValueError):
    """A plan or a typed place that cannot be used."""


# --- which squares, and in what order ---------------------------------------------


def tile_xy(lon: float, lat: float, zoom: int) -> Cell:
    """Return the column and row of the tile that holds a point."""
    n = 2**zoom
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def corner(x: float, y: float, zoom: int) -> tuple[float, float]:
    """Longitude and latitude of a tile's north-west corner."""
    n = 2**zoom
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return x / n * 360 - 180, lat


def cells_in(box: Box) -> set[Cell]:
    """Every square that touches the box."""
    w, s, e, n = box
    (x0, y0), (x1, y1) = tile_xy(w, n, CELL_ZOOM), tile_xy(e, s, CELL_ZOOM)
    return {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}


def near(lat: float, lon: float, km: float, cells: set[Cell]) -> dict[Cell, float]:
    """Squares within km of a point: 1 at the point's own, falling to 0.5."""
    x, y = tile_xy(lon, lat, CELL_ZOOM)
    side = 360 / 2**CELL_ZOOM * KM_PER_DEGREE * math.cos(math.radians(lat))
    reach = math.ceil(km / side + 0.5)
    out = {}
    for i in range(x - reach, x + reach + 1):
        for j in range(y - reach, y + reach + 1):
            away = max(0.0, math.dist((i, j), (x, y)) * side - side / 2)
            if (i, j) in cells and ((i, j) == (x, y) or away <= km):
                out[(i, j)] = 1 - 0.5 * min(1.0, away / km)
    return out


def typed_places(text: str) -> list[Spot]:
    """Read places typed one a line, as LAT, LON; say which line is wrong."""
    out = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        found = re.fullmatch(
            r"\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*", line
        )
        lat, lon = (float(found[1]), float(found[2])) if found else (99.0, 0.0)
        if not (-85 < lat < 85 and -180 <= lon <= 180):
            raise SharperError(
                f"Line {number} of the places that matter most is not a position. "
                "Type it like 39.20000, -98.40000."
            )
        out.append((lat, lon))
    if len(out) > MOST_TYPED:
        raise SharperError(f"Type at most {MOST_TYPED} places that matter most.")
    return out


def kml_spots(text: str) -> list[Spot]:
    """Return the position of every place in one of ftx_points.py's lists."""
    out = []
    root = ET.fromstring(text)  # noqa: S314 (this node's own file)
    for found in root.iter("{http://www.opengis.net/kml/2.2}coordinates"):
        lon, lat = (float(v) for v in (found.text or "").strip().split(",")[:2])
        out.append((lat, lon))
    return out


def chosen_places(folder: Path) -> dict[str, list[Spot]]:
    """Return the positions of each kind the administrator ticked, by kind.

    folder is the installed set, one KML file a kind. A file that cannot be read
    loses its kind's say in the order, not the download.
    """
    out = {}
    for kind in WEIGHTS:
        try:
            name = ftx_points.file_name(ftx_points.BY_ID[kind])
            out[kind] = kml_spots((folder / name).read_text("utf-8"))
        except (OSError, ValueError, ET.ParseError):
            continue
    return out


def order(
    box: Box,
    places: dict[str, list[Spot]],
    starting: Iterable[Spot] = (),
    typed: Iterable[Spot] = (),
) -> tuple[list[Cell], int]:
    """Return every square of the area, most important first, and how many matter."""
    cells = cells_in(box)
    score: dict[Cell, float] = {}

    def add(spot: Spot, weight: float, km: float) -> None:
        for cell, part in near(*spot, km, cells).items():
            score[cell] = score.get(cell, 0.0) + weight * part

    for kind, spots in places.items():
        for spot in spots:
            add(spot, *WEIGHTS[kind])
    # Never enough ordinary places in one square to pass a point somebody chose.
    score = {cell: min(value, STARTING / 4) for cell, value in score.items()}
    for spot in starting:
        add(spot, STARTING, STARTING_KM)
    score = {cell: min(value, TYPED / 4) for cell, value in score.items()}
    for spot in typed:
        add(spot, TYPED, TYPED_KM)
    middle = tile_xy((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, CELL_ZOOM)
    ranked = sorted(cells, key=lambda c: (-score.get(c, 0.0), math.dist(c, middle), c))
    return ranked, len(score)


def batches(
    squares: list[Cell], used: int = 0, sizes: tuple[int, ...] = BATCHES
) -> list[list[Cell]]:
    """Split the squares into the add-ons they are installed in, after used ones."""
    out: list[list[Cell]] = []
    at = 0
    for size in sizes[used:]:
        if at >= len(squares):
            break
        out.append(squares[at : at + size])
        at += size
    return out


def make_plan(
    map_id: str,
    box: Box,
    places: dict[str, list[Spot]],
    starting: Iterable[Spot] = (),
    typed: Iterable[Spot] = (),
    limit_gb: float = DEFAULT_LIMIT_GB,
    done: frozenset[Cell] = frozenset(),
    addons: int = 0,
    used: int = 0,
    fine: tuple[frozenset[Cell], int] = (frozenset(), 0),
) -> dict[str, Any]:
    """Return what to make for one map: its add-ons and each one's squares.

    done are the squares the map's add-ons already hold, addons how many of those
    there are and used their bytes, so a later choice adds to them. fine is the same
    for the closest zoom, whose bytes are in used too.
    """
    found = BASE.fullmatch(map_id)
    if not found:
        raise SharperError(f"{map_id} is not a satellite map this page made")
    ranked, matter = order(box, places, starting, typed)
    important = set(ranked[:matter]) - done
    limit = int(limit_gb * 1e9)
    most = max(0, (limit - used) // SQUARE_BYTES)
    taken = [cell for cell in ranked if cell not in done][:most]
    parts = batches(taken, addons)
    taken = [cell for part in parts for cell in part]
    room = max(0, limit - used - len(taken) * SQUARE_BYTES) // FINE_BYTES
    # Only what has its zoom 18: without it there would be a gap in between.
    sharp = done.union(taken)
    again = [c for c in ranked[:matter] if c in sharp and c not in fine[0]][:room]
    closest = batches(again, fine[1], FINE_BATCHES)
    return {
        "map": map_id,
        "bbox": list(box),
        "matter": len(important.intersection(taken)),
        "squares": len(taken),
        "closest": sum(len(part) for part in closest),
        "area_squares": len(ranked),
        "limit": limit,
        "addons": [
            {"id": f"{found[1]}-close{i}", "squares": [list(c) for c in part]}
            for i, part in enumerate(parts, addons + 1)
        ]
        + [
            {
                "id": f"{found[1]}-fine{i}",
                "squares": [list(c) for c in part],
                "zoom": CLOSEST,
            }
            for i, part in enumerate(closest, fine[1] + 1)
        ],
    }


def _done(path: Path) -> set[Cell]:
    """Return the squares an installed add-on has finished."""
    with contextlib.closing(
        sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    ) as db:
        return {(x, y) for x, y in db.execute("SELECT x, y FROM ftx_done")}


def already_fine(maps_dir: Path, map_id: str) -> tuple[frozenset[Cell], int]:
    """Return the squares that have the closest zoom, and the last add-on's number."""
    found = BASE.fullmatch(map_id)
    done: set[Cell] = set()
    last = 0
    for i in range(1, len(FINE_BATCHES) + 1 if found else 1):
        path = maps_dir / f"{found[1]}-fine{i}.mbtiles"  # type: ignore[index]
        # One can be missing: no photo in it was that sharp.
        if path.exists():
            done |= _done(path)
            last = i
    return frozenset(done), last


def already(maps_dir: Path, map_id: str) -> tuple[frozenset[Cell], int, int]:
    """Return the squares a map's add-ons hold, how many add-ons, and all their bytes.

    The closest zoom's files count in the bytes only.
    """
    found = BASE.fullmatch(map_id)
    done: set[Cell] = set()
    count = used = 0
    while found and count < len(BATCHES):
        path = maps_dir / f"{found[1]}-close{count + 1}.mbtiles"
        if not path.exists():
            break
        done |= _done(path)
        count += 1
        used += path.stat().st_size
    if found:
        used += sum(
            p.stat().st_size for p in maps_dir.glob(f"{found[1]}-fine?.mbtiles")
        )
    return frozenset(done), count, used


def room_for(maps_dir: Path, map_id: str, limit_gb: float, free: int) -> float:
    """Return the GB a map's add-ons may take, under a limit for all maps together.

    Never more than leaves KEEP_FREE_BYTES, so a small card ends early, not in an error.
    """
    used = already(maps_dir, map_id)[2]
    everything = sum(p.stat().st_size for p in maps_dir.glob("*.mbtiles"))
    others = everything - used
    return min(limit_gb * 1e9 - others, used + free - KEEP_FREE_BYTES) / 1e9


def box_of(path: Path) -> Box:
    """Return the area a map says it covers."""
    with contextlib.closing(
        sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    ) as db:
        row = db.execute("SELECT value FROM metadata WHERE name = 'bounds'").fetchone()
    if row is None:
        raise SharperError("The map does not say which area it covers.")
    w, s, e, n = (float(v) for v in row[0].split(","))
    return w, s, e, n


# --- the pictures -----------------------------------------------------------------


def _get(url: str, body: bytes | None = None) -> bytes:
    headers = {"User-Agent": USER_AGENT}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, body, headers)  # noqa: S310 (https, above)
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as answer:  # noqa: S310
        return answer.read()


def photos(
    cell: Cell, get: Callable[..., bytes] = _get, finest: bool = False
) -> list[str]:
    """Return the names of the photos over a square, the newest year first.

    Every year is kept: a state is flown at a time, so the newest can miss a part.
    With finest, only those that show more than zoom 18 does.
    """
    (w, n), (e, s) = (
        corner(*cell, CELL_ZOOM),
        corner(cell[0] + 1, cell[1] + 1, CELL_ZOOM),
    )
    asked = {"collections": ["naip"], "bbox": [w, s, e, n], "limit": 100}
    listed = json.loads(get(SEARCH, json.dumps(asked).encode()))["features"]

    def place(item: dict[str, Any]) -> tuple[int, float, str]:
        a, b, c, d = item["bbox"][:4]
        away = math.dist(((a + c) / 2, (b + d) / 2), ((w + e) / 2, (s + n) / 2))
        return -int(item["properties"]["naip:year"]), away, str(item["id"])

    if finest:
        # One that does not say how fine it is counts as too coarse.
        listed = [
            i for i in listed if 0 < (i["properties"].get("gsd") or 0) <= CLOSEST_GSD_M
        ]
    return [name for _year, _away, name in sorted(place(i) for i in listed)]


def picture(
    x: int,
    y: int,
    names: list[str],
    get: Callable[..., bytes] = _get,
    deepest: int = DEEPEST,
) -> Any:  # noqa: ANN401
    """Return one part of a square, PART_TILES of its deepest tiles a side, or None.

    Each photo fills only what the newer ones left empty. A part no photo covers
    fully is left out, so the basic map shows there and not a black edge.
    """
    from PIL import Image

    zoom = deepest - int(math.log2(PART_TILES))
    (w, n), (e, s) = corner(x, y, zoom), corner(x + 1, y + 1, zoom)
    px = PART_TILES * TILE_PX
    whole = Image.new("RGBA", (px, px))
    for name in names:
        query = urllib.parse.urlencode(
            {
                "collection": "naip",
                "item": name,
                "assets": "image",
                "asset_bidx": "image|1,2,3",
                # The box is in degrees and the tile is square in this one.
                "dst_crs": "epsg:3857",
            }
        )
        url = PICTURE.format(w=w, s=s, e=e, n=n, px=px) + "?" + query
        with Image.open(io.BytesIO(get(url))) as read:
            under = read.convert("RGBA")
        if under.size != (px, px):
            raise ValueError(f"a picture of {under.size}")
        under.alpha_composite(whole)
        whole = under
        if whole.getchannel("A").getextrema()[0] == 255:
            return whole.convert("RGB")
    return None


def cut(
    x: int,
    y: int,
    whole: Any,  # noqa: ANN401
    first: int = FIRST,
    deepest: int = DEEPEST,
) -> list[Tile]:
    """Return a part's JPEG tiles, from its deepest zoom out to the first."""
    out = []
    zoom, across, image = deepest, PART_TILES, whole
    while zoom >= first:
        for i in range(across):
            for j in range(across):
                left, top = i * TILE_PX, j * TILE_PX
                data = io.BytesIO()
                image.crop((left, top, left + TILE_PX, top + TILE_PX)).save(
                    data, "JPEG", quality=JPEG_QUALITY
                )
                out.append((zoom, x * across + i, y * across + j, data.getvalue()))
        zoom, across, image = zoom - 1, across // 2, image.reduce(2)
    return out


def square(
    cell: Cell,
    get: Callable[..., bytes] = _get,
    sleep: Callable[[float], None] = time.sleep,
    workers: int = WORKERS,
    stopped: Callable[[], bool] = lambda: False,
    closest: bool = False,
) -> list[Tile]:
    """Return every tile of one square; empty where there is no photo.

    With closest, zoom 19 alone, and nothing where no photo is that sharp.

    Raises OSError or ValueError once TRIES are used up, or when stopped, which is
    asked before each request: a slow service can take minutes for one square.
    """

    def tried(ask: Callable[[], Any]) -> Any:  # noqa: ANN401
        for left in range(TRIES - 1, -1, -1):
            if stopped():
                raise InterruptedError("stopped")  # an OSError
            try:
                return ask()
            except (OSError, ValueError, KeyError):
                if not left:
                    raise
                sleep(2.0 ** (TRIES - left))
        return None

    first, deepest = (CLOSEST, CLOSEST) if closest else (FIRST, DEEPEST)
    names = tried(lambda: photos(cell, get, closest))
    if not names:
        return []
    across = 2 ** (deepest - CELL_ZOOM) // PART_TILES
    parts = [
        (cell[0] * across + i, cell[1] * across + j)
        for i in range(across)
        for j in range(across)
    ]

    def one(part: Cell) -> list[Tile]:
        whole = tried(lambda: picture(*part, names, get, deepest))
        return cut(*part, whole, first, deepest) if whole is not None else []

    with ThreadPoolExecutor(workers) as pool:
        return [tile for tiles in pool.map(one, parts) for tile in tiles]


# --- the add-ons ------------------------------------------------------------------


def opened(path: Path) -> sqlite3.Connection:
    """Open an add-on being made, with the table of the squares it has finished."""
    new = not path.exists()
    db = sqlite3.connect(path)
    if new:
        db.executescript(
            "CREATE TABLE metadata (name TEXT, value TEXT);"
            "CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, "
            "tile_row INTEGER, tile_data BLOB);"
            "CREATE UNIQUE INDEX tile_index ON tiles "
            "(zoom_level, tile_column, tile_row);"
        )
    db.execute("CREATE TABLE IF NOT EXISTS ftx_done (x INTEGER, y INTEGER)")
    return db


def keep_square(db: sqlite3.Connection, cell: Cell, tiles: list[Tile]) -> None:
    """Store one square and note it as finished, together or not at all."""
    with db:
        db.executemany(
            "INSERT OR REPLACE INTO tiles VALUES (?, ?, ?, ?)",
            # MBTiles counts rows from the south (MBTiles 1.3, "TMS").
            [(z, x, 2**z - 1 - y, data) for z, x, y, data in tiles],
        )
        db.execute("INSERT INTO ftx_done VALUES (?, ?)", cell)


def describe(db: sqlite3.Connection, addon: dict[str, Any], box: Box) -> int:
    """Write what the map server and the installer read; return the tile count."""
    count = db.execute("SELECT count(*) FROM tiles").fetchone()[0]
    closest = addon.get("zoom")
    w, s, e, n = box
    rows = {
        "name": f"{'Closest' if closest else 'Sharper'} pictures {addon['id'][-1]}",
        "format": "jpg",
        "type": "overlay",
        "bounds": f"{w},{s},{e},{n}",
        "center": f"{(w + e) / 2},{(s + n) / 2},{closest or FIRST}",
        "minzoom": str(closest or FIRST),
        "maxzoom": str(closest or DEEPEST),
        "attribution": ATTRIBUTION,
        # Another node copies it: there is no recipe to download it from.
        "ftx_copy_only": "sharper pictures for chosen squares",
    }
    with db:
        db.execute("DELETE FROM metadata")
        db.executemany("INSERT INTO metadata VALUES (?, ?)", sorted(rows.items()))
    return int(count)


class Sharpen:
    """One background download of a plan's add-ons, with progress for the page."""

    def __init__(
        self,
        plan: dict[str, Any],
        staging: Path,
        maps_dir: Path,
        request: Callable[[dict[str, Any]], None],
        waiting: Callable[[], bool],
        free_bytes: Callable[[], int],
        make: Callable[[Cell], list[Tile]] | None = None,
        sleep: Callable[[float], None] | None = None,
        make_closest: Callable[[Cell], list[Tile]] | None = None,
    ) -> None:
        """Set up; start() runs it. waiting() is whether a root step is queued."""
        self.plan, self.staging, self.maps_dir = plan, staging, maps_dir
        self.request, self.waiting, self.free_bytes = request, waiting, free_bytes
        self._stop = threading.Event()
        self.make = make or (lambda c: square(c, stopped=self._stop.is_set))
        self.make_closest = make_closest or (
            lambda c: square(c, stopped=self._stop.is_set, closest=True)
        )
        self.full = False  # the pictures have reached the plan's limit
        self.sleep = sleep or (lambda s: self._stop.wait(s) and None)
        self.pause = sleep or time.sleep  # one that Stop does not cut short
        self.state: dict[str, Any] = {
            "running": False,
            "done": 0,
            "total": plan["squares"],
            "matter": plan["matter"],
            "closest": plan.get("closest", 0),
            "skipped": 0,
            "note": "",
            "error": "",
            "finished": False,
        }

    def start(self) -> None:
        """Note the plan, so a restart goes on with it, and run in the background."""
        self.staging.mkdir(parents=True, exist_ok=True)
        tmp = self.staging / f"{PLAN}.new"
        tmp.write_text(json.dumps(self.plan))
        os.replace(tmp, self.staging / PLAN)
        self.state["running"] = True
        threading.Thread(target=self.run, daemon=True).start()

    def stopping(self) -> bool:
        """Whether Stop was pressed and the last request is still being answered."""
        return bool(self.state["running"]) and self._stop.is_set()

    def stop(self) -> None:
        """Stop with this request, for good: a restart does not go on."""
        self._stop.set()
        (self.staging / PLAN).unlink(missing_ok=True)

    def run(self) -> None:
        """Make and install each add-on in turn."""
        try:
            for addon in self.plan["addons"]:
                if not (self.maps_dir / f"{self.plan['map']}.mbtiles").exists():
                    raise SharperError("the map it sharpens is no longer on this node")
                if (self.maps_dir / f"{addon['id']}.mbtiles").exists():
                    self.state["done"] += len(addon["squares"])
                    continue
                if not self._addon(addon):
                    return
                if self.full:
                    break
            self.state["finished"] = True
            (self.staging / PLAN).unlink(missing_ok=True)
        except Exception as e:
            self.state["error"] = f"Sharper pictures stopped: {e}"
        finally:
            self.state["running"] = False

    def _addon(self, addon: dict[str, Any]) -> bool:
        path = self.staging / f"{addon['id']}.mbtiles"
        make, size = self.make, SQUARE_BYTES
        if addon.get("zoom"):
            make, size = self.make_closest, FINE_BYTES
        room = self.plan["limit"] - already(self.maps_dir, self.plan["map"])[2]
        db = opened(path)
        try:
            have = {(x, y) for x, y in db.execute("SELECT x, y FROM ftx_done")}
            self.state["done"] += len(have)
            for x, y in addon["squares"]:
                if (x, y) in have:
                    continue
                if path.stat().st_size + size > room:
                    self.full = True
                    break
                if self.free_bytes() < KEEP_FREE_BYTES:
                    raise SharperError("the card is nearly full")
                tiles = self._patiently((x, y), make)
                if tiles is None:
                    break  # stopped: what is finished is installed all the same
                keep_square(db, (x, y), tiles)
                self.state["done"] += 1
                self.state["skipped"] += not tiles
            count = describe(db, addon, tuple(self.plan["bbox"]))
        finally:
            db.close()
        if not count:
            path.unlink()  # no photo anywhere in it: nothing to install
        else:
            self._install(addon, path)
        return not self._stop.is_set()

    def _patiently(
        self, cell: Cell, make: Callable[[Cell], list[Tile]]
    ) -> list[Tile] | None:
        """One square, waiting as long as the internet is away; None when stopped."""
        fails = 0
        while not self._stop.is_set():
            try:
                tiles = make(cell)
            except (OSError, ValueError, KeyError) as e:
                if self._stop.is_set():
                    break
                fails += 1
                # HTTPError is an OSError too, but the service did answer.
                away = isinstance(e, OSError) and not isinstance(
                    e, urllib.error.HTTPError
                )
                if fails >= FAILS_IN_A_ROW and not away:
                    return []  # it answers, but not for this square
                self.state["note"] = "Waiting for the internet. It goes on by itself."
                self.sleep(WAIT_S)
                continue
            self.state["note"] = ""
            return tiles
        return None

    def _install(self, addon: dict[str, Any], path: Path) -> None:
        self._quiet(INSTALL_WAIT_S)
        self.request(
            {"add": [{"id": addon["id"], "title": "Sharper pictures"}], "remove": []}
        )
        # The next add-on may take hours: say so only once this one is in use.
        self._quiet(INSTALL_WAIT_S)
        if path.exists():
            raise SharperError("the pictures could not be installed")

    def _quiet(self, most_s: float) -> None:
        """Wait until no root step is queued or running, for most_s at most."""
        waited = 0.0
        while self.waiting():
            if waited >= most_s:
                raise SharperError("another setup action never finished")
            self.pause(1.0)
            waited += 1.0


def unfinished(staging: Path) -> dict[str, Any] | None:
    """Return the plan a restart interrupted, or None."""
    try:
        plan = json.loads((staging / PLAN).read_text("utf-8"))
        good = BASE.fullmatch(plan["map"]) and all(
            ADDON.fullmatch(a["id"]) for a in plan["addons"]
        )
        return plan if good and plan["squares"] >= 0 and "matter" in plan else None
    except (OSError, ValueError, KeyError, TypeError):
        return None
