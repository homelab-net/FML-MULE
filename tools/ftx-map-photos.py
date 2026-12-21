#!/usr/bin/env python3
"""Cut NAIP aerial photos into the detailed satellite tiles ftx-map-plan.py chose.

FTX 2027, on the builder's computer, with internet. USGS's ready-made satellite
tiles stop at zoom 16; NAIP is the photo set behind them, a US Government work in
the public domain. The photos are read in pieces from Microsoft's Planetary
Computer, so nothing but the parts needed is downloaded.

    ftx-map-photos.py --plan plan.json --out imagery.mbtiles [--workers 12]

The tiles go into the same file as the zoom 10 to 16 tiles, which ftx-mbtiles.py
makes first. A stopped run continues where it ended. Needs rasterio and pillow.

Zooms 17 and 18 are made first, for every square the plan gives them. Their real
sizes then say how big each square's zoom 19 will be, and zoom 19 is added in order
of importance until --limit-gb is reached (the plan's own limit when it is not
given). The file is not let past the limit, and no square is left with a gap
under its deepest zoom.

Each worker holds one square's picture: about 1.4 GB at zoom 19, measured on one
square on 2026-12-20, so 8 workers want about 11 GB of memory. Use fewer on a
smaller computer.
"""

from __future__ import annotations

import argparse
import importlib.util
import io
import json
import math
import multiprocessing
import os
import sqlite3
import sys
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

_spec = importlib.util.spec_from_file_location(
    "ftx_mbtiles", Path(__file__).resolve().parent / "ftx-mbtiles.py"
)
if _spec is None or _spec.loader is None:
    raise ImportError("ftx-mbtiles.py is missing beside this file")
mb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mb)

SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
TOKEN = "https://planetarycomputer.microsoft.com/api/sas/v1/token/naip"  # noqa: S105
ATTRIBUTION = "USGS The National Map; USDA NAIP aerial photos (public domain)"
CELL_ZOOM = 14
TILE_PX = 256
#: The quality ftx-map-plan.py's tile sizes were measured at.
JPEG_QUALITY = 75
#: A download permission lasts about an hour; ask again well before.
TOKEN_S = 20 * 60
#: Half the side of the Web Mercator square, in metres (EPSG:3857).
HALF = 20037508.342789244
RETRIES = 4
#: The first detailed zoom, made everywhere; the one made everywhere it fits; and
#: the closest, made where it fits.
FIRST_DETAIL, BASE_DETAIL, CLOSEST = 17, 18, 19
#: Zoom 19 bytes for each zoom 18 byte, until this file has its own: measured on
#: 40 squares, 2026-12-20; it predicted the other half's total within 2%.
CLOSEST_RATIO = 3.33
#: The file's size over its tiles' bytes, measured on the same file.
FILE_OVERHEAD = 1.055
#: Room kept under the limit for the metadata, which is written last.
METADATA_BYTES = 65_536

Job = tuple[int, int, int]
Tile = tuple[int, int, int, bytes]
_token = ("", 0.0)


def ask(url: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return the JSON answer to a GET, or to a POST of body."""
    data = json.dumps(body).encode() if body else None
    headers = {"Content-Type": "application/json", "User-Agent": mb.USER_AGENT}
    req = urllib.request.Request(url, data, headers)  # noqa: S310
    with urllib.request.urlopen(req, timeout=40) as r:  # noqa: S310
        answer: dict[str, Any] = json.load(r)
    return answer


def photos(bbox: list[float]) -> list[dict[str, Any]]:
    """List every photo of the area, with where it is and the year it was flown.

    Every year is kept: NAIP flies a state at a time, so the newest year over
    the whole box can miss part of it. over() puts each square's newest first.
    """
    found: list[dict[str, Any]] = []
    url, body = SEARCH, {"collections": ["naip"], "bbox": bbox, "limit": 250}
    while True:
        page = ask(url, body)
        found += page["features"]
        link = next((x for x in page["links"] if x["rel"] == "next"), None)
        if link is None or not page["features"]:
            break
        url, body = link["href"], link.get("body") or body
    return [
        {
            "bbox": p["bbox"],
            "href": p["assets"]["image"]["href"],
            "year": int(p["properties"]["naip:year"]),
        }
        for p in found
    ]


def cell_bounds(x: int, y: int, zoom: int = CELL_ZOOM) -> tuple[float, ...]:
    """West, south, east, north of a tile, in Web Mercator metres."""
    side = 2 * HALF / 2**zoom
    return (
        -HALF + x * side,
        HALF - (y + 1) * side,
        -HALF + (x + 1) * side,
        HALF - y * side,
    )


def to_degrees(mx: float, my: float) -> tuple[float, float]:
    """Longitude and latitude of a Web Mercator point."""
    lat = math.degrees(math.atan(math.sinh(my / HALF * math.pi)))
    return mx / HALF * 180, lat


def over(x: int, y: int, listed: list[dict[str, Any]]) -> list[str]:
    """Addresses of the photos touching a square: newest year first, then nearest.

    picture() fills the square from each in turn, so an older photo only fills
    what the newer ones leave empty.
    """
    west, south, east, north = cell_bounds(x, y)
    (w, s), (e, n) = to_degrees(west, south), to_degrees(east, north)
    hits = [
        (
            -p.get("year", 0),
            math.dist(((a + c) / 2, (b + d) / 2), ((w + e) / 2, (s + n) / 2)),
            p["href"],
        )
        for p in listed
        for a, b, c, d in [p["bbox"]]
        if a < e and c > w and b < n and d > s
    ]
    return [href for _, _, href in sorted(hits)]


def signed(href: str) -> str:
    """Add the download permission, asking for a new one when it is old."""
    global _token
    if time.monotonic() - _token[1] > TOKEN_S or not _token[0]:
        _token = (ask(TOKEN)["token"], time.monotonic())
    return f"{href}?{_token[0]}"


def picture(x: int, y: int, deepest: int, hrefs: list[str]) -> Any:  # noqa: ANN401
    """Read one square at the deepest zoom's size, filled from each photo in turn."""
    import numpy as np
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds
    from rasterio.vrt import WarpedVRT

    size = TILE_PX * 2 ** (deepest - CELL_ZOOM)
    out = np.zeros((size, size, 3), np.uint8)
    empty = np.ones((size, size), bool)
    place = from_bounds(*cell_bounds(x, y), size, size)
    for href in hrefs:
        with (
            rasterio.open(signed(href)) as photo,
            WarpedVRT(
                photo,
                crs="EPSG:3857",
                transform=place,
                width=size,
                height=size,
                resampling=Resampling.bilinear,
                add_alpha=True,
            ) as flat,
        ):
            read = flat.read((1, 2, 3, flat.count))
        take = empty & (read[3] == 255)
        for band in range(3):
            out[..., band][take] = read[band][take]
        empty &= ~take
        if not empty.any():
            break
    return out, float(empty.mean())


def cut(x: int, y: int, deepest: int, pixels: Any, first: int) -> Iterator[Tile]:  # noqa: ANN401
    """Yield the square's JPEG tiles, from the deepest zoom up to first."""
    from PIL import Image

    image = Image.fromarray(pixels)
    for zoom in range(deepest, first - 1, -1):
        across = 2 ** (zoom - CELL_ZOOM)
        if image.width != across * TILE_PX:
            image = image.reduce(2)
        for i in range(across):
            for j in range(across):
                left, top = i * TILE_PX, j * TILE_PX
                data = io.BytesIO()
                image.crop((left, top, left + TILE_PX, top + TILE_PX)).save(
                    data, "JPEG", quality=JPEG_QUALITY
                )
                yield zoom, x * across + i, y * across + j, data.getvalue()


def work(job: tuple[Job, list[str], int]) -> tuple[Job, list[Tile], float, str]:
    """Make one square's tiles; say why when it cannot."""
    (x, y, deepest), hrefs, first = job
    why = "no photo"
    for attempt in range(RETRIES if hrefs else 0):
        try:
            pixels, empty = picture(x, y, deepest, hrefs)
            return job[0], list(cut(x, y, deepest, pixels, first)), empty, ""
        except Exception as e:  # rasterio raises many kinds; each is retried
            # The message can hold the signed address, so only its kind is kept.
            why = type(e).__name__
            time.sleep(2**attempt)
    return job[0], [], 1.0, why


def squares(plan: dict[str, Any]) -> list[Job]:
    """Every square of the plan with its deepest zoom below 19, most important first.

    The plan stops listing zooms at the first that does not fit everywhere, so a
    square in the zoom 17 list may have no zoom 18, and a plan may list neither.
    """
    detail = plan["detail"]
    deep = {(x, y) for x, y in detail.get(str(BASE_DETAIL), [])}
    return [
        (x, y, BASE_DETAIL if (x, y) in deep else FIRST_DETAIL)
        for x, y in detail.get(str(FIRST_DETAIL), [])
    ]


def tile_size(db: sqlite3.Connection, x: int, y: int, zoom: int) -> int | None:
    """Bytes of the tiles of one square at one zoom; None when not made."""
    across = 2 ** (zoom - CELL_ZOOM)
    total = 0
    for i in range(across):
        row = db.execute(
            "SELECT count(*), sum(length(tile_data)) FROM tiles WHERE zoom_level=? "
            "AND tile_column=? AND tile_row BETWEEN ? AND ?",
            (
                zoom,
                x * across + i,
                mb.tms_row(zoom, y * across + across - 1),
                mb.tms_row(zoom, y * across),
            ),
        ).fetchone()
        if row[0] != across:
            return None
        total += row[1]
    return total


def file_bytes(db: sqlite3.Connection) -> int:
    """Return the database's size, with this connection's unsaved changes."""
    pages = db.execute("PRAGMA page_count").fetchone()[0]
    return int(pages * db.execute("PRAGMA page_size").fetchone()[0])


def closest(
    db: sqlite3.Connection, order: list[tuple[int, int]], room: int
) -> list[Job]:
    """Choose the squares whose zoom 19 fits in room, from their zoom 18 sizes."""
    if not order:
        return []
    base = {c: tile_size(db, *c, BASE_DETAIL) for c in order}
    made = {c: n for c in order if (n := tile_size(db, *c, CLOSEST)) is not None}
    under = sum(base[c] or 0 for c in made)
    ratio = sum(made.values()) / under if under else CLOSEST_RATIO
    chosen: list[Job] = []
    for c in order:
        if c in made:
            continue
        size = base[c]
        if size is None:
            continue  # no zoom 18 yet: zoom 19 alone would leave a gap under it
        room -= int(size * ratio * FILE_OVERHEAD)
        if room < 0:
            break
        chosen.append((*c, CLOSEST))
    share = (len(chosen) + len(made)) / len(order)
    print(
        f"zoom 19 is {ratio:.2f} x zoom 18: fits on {share:.0%} of the area", flush=True
    )
    return chosen


def make(
    a: argparse.Namespace,
    db: sqlite3.Connection,
    todo: list[Job],
    listed: list[dict[str, Any]],
    first: int,
    limit: int,
) -> tuple[int, int]:
    """Make these squares from zoom first down; return how many, and failures."""
    started, made, failed = time.monotonic(), 0, 0
    work_list = [(j, over(j[0], j[1], listed), first) for j in todo]
    with multiprocessing.get_context("spawn").Pool(a.workers) as pool:
        for job, tiles, empty, why in pool.imap_unordered(work, work_list):
            if why:
                failed += 1
                print(f"failed {job}: {why}", flush=True)
                continue
            db.executemany(
                "INSERT OR REPLACE INTO tiles VALUES (?, ?, ?, ?)",
                [(z, x, mb.tms_row(z, y), d) for z, x, y, d in tiles],
            )
            # The size the file will have, read before it is written, so a square
            # that would pass the limit is undone rather than kept.
            size = file_bytes(db)
            if size > limit:
                db.rollback()
                print(f"stopped at the limit of {a.limit_gb:g} GB", flush=True)
                pool.terminate()
                break
            db.commit()
            made += 1
            if empty > 0:
                print(f"{job}: {empty:.1%} has no photo", flush=True)
            if made % 25 == 0 or made == len(todo):
                rate = made / (time.monotonic() - started)
                left = (len(todo) - made - failed) / rate / 60
                print(
                    f"zoom {job[2]}: {made}/{len(todo)} {size / 1e9:.2f} GB, "
                    f"{left:.0f} min left",
                    flush=True,
                )
    return made, failed


def run(a: argparse.Namespace) -> int:
    """Build every planned square and return the exit code."""
    plan = json.loads(a.plan.read_text("utf-8"))
    first = int(plan["base_zooms"][1]) + 1
    if a.limit_gb is None:
        a.limit_gb = float(plan["limit_gb"])
    listed = photos(plan["bbox"])
    db = mb.create(a.out)
    order = squares(plan)
    print(f"{len(listed)} photos, {len(order)} squares", flush=True)
    limit = int(a.limit_gb * 1e9) - METADATA_BYTES
    todo = [j for j in order if tile_size(db, *j) is None]
    made, failed = make(a, db, todo[: a.squares or None], listed, first, limit)
    if not failed and not a.squares:
        deep = [(x, y) for x, y, z in order if z == BASE_DETAIL]
        todo = closest(db, deep, limit - file_bytes(db))
        more, failed = make(a, db, todo, listed, CLOSEST, limit)
        made += more
    meta = dict(db.execute("SELECT name, value FROM metadata"))
    w, s, e, n = plan["bbox"]
    deepest = db.execute("SELECT max(zoom_level) FROM tiles").fetchone()[0]
    least = db.execute("SELECT min(zoom_level) FROM tiles").fetchone()[0]
    mb.set_metadata(
        db,
        {
            "name": "Satellite",
            "type": "baselayer",
            "version": "1",
            "format": "jpg",
            "center": f"{(w + e) / 2},{(s + n) / 2},{least}",
            **meta,
            "description": "USGS Imagery Only and USDA NAIP",
            "attribution": ATTRIBUTION,
            "bounds": f"{w},{s},{e},{n}",
            "minzoom": str(least),
            "maxzoom": str(deepest),
            # The photos' squares come from NAIP, not the map server a node
            # with internet would download from, so nodes copy this store.
            mb.COPY_ONLY_KEY: "NAIP photo tiles at zoom 17 and deeper",
        },
    )
    db.close()
    print(f"made {made}, failed {failed}", flush=True)
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--limit-gb", type=float, default=None, help="size of the file (the plan's)"
    )
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--squares", type=int, default=0, help="stop after this many")
    a = p.parse_args(argv)
    # Without this, opening a photo lists its whole folder on the server.
    os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
    return run(a)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
