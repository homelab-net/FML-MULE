#!/usr/bin/env python3
"""Choose which areas get the most detailed satellite photos, within a size limit.

The Program Owner, 2026-12-19: a 50 by 50 mile area, 15 to 20 GB of maps, a limit
that can be set, and the detailed areas picked from where people are and what
matters there. The order, until the limit is reached:

1. Topographic and satellite to zoom 16, everywhere. Refused if it does not fit.
2. Satellite zoom 17, then 18: the highest-scoring squares first, then the rest.
3. Satellite zoom 19, in the same order.

A square is one zoom 14 tile, about 1.9 km a side at 40 degrees north. Places come
from a file made on this computer (OpenStreetMap data, "(c) OpenStreetMap
contributors", ODbL), so the area is not sent to a public search service.

    ftx-map-plan.py --bbox W,S,E,N --places places.json --limit-gb 20 --out plan.json

places.json is a list of {"kind": "hospital", "lat": 40.0, "lon": -105.2}.
--add LAT,LON[,KM] puts an area first; --skip LAT,LON[,KM] leaves one out of 17-19.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
from pathlib import Path
from typing import Any

_spec = importlib.util.spec_from_file_location(
    "ftx_mbtiles", Path(__file__).resolve().parent / "ftx-mbtiles.py"
)
if _spec is None or _spec.loader is None:
    raise ImportError("ftx-mbtiles.py is missing beside this file")
mb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mb)

Cell = tuple[int, int]
Box = tuple[float, float, float, float]

CELL_ZOOM = 14
BASE_ZOOMS = (10, 16)
DETAIL_ZOOMS = (17, 18, 19)
DEFAULT_LIMIT_GB = 20.0
#: Kind of place: how much it counts, and how far around it, in km. Chosen here
#: for the exercise (2026-12-19), not measured; change them to change the order.
PLACES: dict[str, tuple[float, float]] = {
    "hospital": (10, 0.6),
    "landing_site": (8, 0.6),
    "helipad": (8, 0.6),
    "city": (8, 4.0),
    "town": (7, 2.5),
    "aerodrome": (6, 1.0),
    "fire_station": (6, 0.5),
    "police": (6, 0.5),
    "trailhead": (5, 0.6),
    "village": (5, 1.2),
    "suburb": (5, 1.5),
    "communications_tower": (4, 0.4),
    "hamlet": (3, 0.8),
    "dam": (3, 0.5),
    "substation": (2, 0.4),
}
#: Bytes a tile, for planning. Zooms 17 to 19: 352 tiles cut from one 2023 NAIP
#: photo, JPEG quality 75, 2026-12-19. Zoom 16 and below: assumed. The build
#: counts the real bytes and stops at the limit.
TILE_BYTES = {"topo": 15_000, "base": 20_000, 17: 9_700, 18: 11_100, 19: 9_200}
#: An added area outranks every scored one.
ADDED = 1000.0
KM_PER_DEGREE = 111.195


class PlanError(ValueError):
    """The plan cannot be made as asked."""


def cells_in(bbox: Box) -> list[Cell]:
    """List every square touching the area."""
    return [(x, y) for _z, x, y in mb.tiles_in(bbox, (CELL_ZOOM, CELL_ZOOM))]


def centre(cell: Cell) -> tuple[float, float]:
    """Latitude and longitude of a square's middle."""
    n = 2**CELL_ZOOM
    lon = (cell[0] + 0.5) / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (cell[1] + 0.5) / n))))
    return lat, lon


def near(lat: float, lon: float, km: float, cells: set[Cell]) -> dict[Cell, float]:
    """Squares within km of a point: 1 at the point's own, falling to 0.5."""
    x, y = mb.tile_xy(lon, lat, CELL_ZOOM)
    side = 360 / 2**CELL_ZOOM * KM_PER_DEGREE * math.cos(math.radians(lat))
    reach = math.ceil(km / side + 0.5)
    out = {}
    for i in range(x - reach, x + reach + 1):
        for j in range(y - reach, y + reach + 1):
            if (i, j) not in cells:
                continue
            away = max(0.0, math.dist((i, j), (x, y)) * side - side / 2)
            if (i, j) == (x, y) or away <= km:
                out[(i, j)] = 1 - 0.5 * min(1.0, away / km)
    return out


def score(places: list[dict[str, Any]], cells: set[Cell]) -> dict[Cell, float]:
    """Add up what each square has. Unknown kinds are refused, not dropped."""
    out: dict[Cell, float] = {}
    for p in places:
        if p["kind"] not in PLACES:
            raise PlanError(f"unknown kind of place: {p['kind']}")
        weight, km = PLACES[p["kind"]]
        for cell, part in near(p["lat"], p["lon"], km, cells).items():
            out[cell] = out.get(cell, 0.0) + weight * part
    return out


def plan(
    bbox: Box,
    places: list[dict[str, Any]],
    limit_gb: float = DEFAULT_LIMIT_GB,
    add: list[tuple[float, float, float]] | None = None,
    skip: list[tuple[float, float, float]] | None = None,
) -> dict[str, Any]:
    """Return the squares for each detailed zoom, and the sizes."""
    cells = set(cells_in(bbox))
    scores = score(places, cells)
    for lat, lon, km in add or []:
        for cell in near(lat, lon, km, cells):
            scores[cell] = scores.get(cell, 0.0) + ADDED
    left_out = {c for lat, lon, km in skip or [] for c in near(lat, lon, km, cells)}
    middle = mb.tile_xy((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2, CELL_ZOOM)
    order = sorted(
        cells - left_out, key=lambda c: (-scores.get(c, 0.0), math.dist(c, middle), c)
    )
    base = mb.count(bbox, BASE_ZOOMS)
    used = base * (TILE_BYTES["topo"] + TILE_BYTES["base"])
    limit = int(limit_gb * 1e9)
    if used > limit:
        raise PlanError(
            f"zoom {BASE_ZOOMS[1]} for the whole area needs about {used / 1e9:.1f} GB, "
            f"more than the limit of {limit_gb:g} GB"
        )
    detail = {}
    for zoom in DETAIL_ZOOMS:
        each = 4 ** (zoom - CELL_ZOOM) * TILE_BYTES[zoom]
        taken = order[: (limit - used) // each]
        used += len(taken) * each
        detail[str(zoom)] = taken
        if len(taken) < len(order):
            break  # a deeper zoom under a missing one would leave a hole
    return {
        "bbox": list(bbox),
        "limit_gb": limit_gb,
        "planned_gb": round(used / 1e9, 2),
        "base_zooms": list(BASE_ZOOMS),
        "squares": len(cells),
        "scored_squares": len([c for c in scores if c not in left_out]),
        "detail": {z: [list(c) for c in v] for z, v in detail.items()},
    }


def parse_spot(text: str) -> tuple[float, float, float]:
    """LAT,LON or LAT,LON,KM (2 km without it)."""
    try:
        values = [float(v) for v in text.split(",")]
    except ValueError as e:
        raise PlanError(f"not LAT,LON[,KM]: {text}") from e
    lat, lon, km = [*values, 2.0][:3] if len(values) in (2, 3) else (99.0, 0.0, 0.0)
    if not (-90 < lat < 90 and -180 <= lon <= 180 and 0 < km <= 50):
        raise PlanError(f"not LAT,LON[,KM]: {text}")
    return lat, lon, km


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--bbox", required=True, help="W,S,E,N")
    p.add_argument("--places", type=Path, required=True)
    p.add_argument("--limit-gb", type=float, default=DEFAULT_LIMIT_GB)
    p.add_argument("--add", action="append", default=[], metavar="LAT,LON[,KM]")
    p.add_argument("--skip", action="append", default=[], metavar="LAT,LON[,KM]")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        result = plan(
            mb.parse_bbox(a.bbox),
            json.loads(a.places.read_text("utf-8")),
            a.limit_gb,
            [parse_spot(s) for s in a.add],
            [parse_spot(s) for s in a.skip],
        )
    except (PlanError, mb.MapError, KeyError, OSError, ValueError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    a.out.write_text(json.dumps(result) + "\n")
    print(f"about {result['planned_gb']} GB of {a.limit_gb:g} GB")
    for zoom, taken in result["detail"].items():
        print(f"zoom {zoom}: {len(taken) / result['squares']:.0%} of the area")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
