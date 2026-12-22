#!/usr/bin/env python3
"""Build, check and size the raster MBTiles an FTX 2027 deployment serves.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/), on the builder's machine
before the exercise, with internet. It is not a mapping application: it copies
tiles from a source the deployment is allowed to copy into one MBTiles file,
and checks a file against what ATAK reads. ``FML-ADR-073`` makes the on-node
store a per-mission MBTiles; this produces one.

Sources. The two built-in sources are USGS The National Map cached services,
which are US Government works in the public domain:

- ``usgs-imagery``: USGSImageryOnly (imagery; NAIP-derived at high zoom)
- ``usgs-topo``: USGSTopo (topographic)

Any other XYZ template needs ``--license`` naming the permission you hold; the
text is stored in the file's attribution. OpenStreetMap's public tile servers
forbid bulk download, and Esri basemap terms forbid harvesting tiles: neither
is a source here, and docs/evidence/TBR-MAP-01/2026-09-04 records what
happened when the first was tried (a store full of "Access blocked" tiles).

Usage:
  ftx-mbtiles.py estimate --bbox W,S,E,N --zooms 10-16
  ftx-mbtiles.py build OUT.mbtiles --source usgs-imagery --bbox W,S,E,N
                 --zooms 10-16 --name "Exercise imagery" [--delay 0.25]
                 [--workers 1]
  ftx-mbtiles.py synthetic OUT.mbtiles --bbox W,S,E,N --zooms 10-12
  ftx-mbtiles.py validate FILE.mbtiles
"""

from __future__ import annotations

import argparse
import http.client
import io
import math
import sqlite3
import struct
import sys
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

#: XYZ templates; {z}/{y}/{x} order as the ArcGIS REST tile endpoint takes it.
SOURCES = {
    "usgs-imagery": (
        "https://basemap.nationalmap.gov/arcgis/rest/services/"
        "USGSImageryOnly/MapServer/tile/{z}/{y}/{x}",
        "USGS The National Map: Imagery Only (public domain)",
    ),
    "usgs-topo": (
        "https://basemap.nationalmap.gov/arcgis/rest/services/"
        "USGSTopo/MapServer/tile/{z}/{y}/{x}",
        "USGS The National Map: US Topo (public domain)",
    ),
}

#: Metadata set on a store holding tiles no map server here can make again,
#: such as ftx-map-photos.py's NAIP squares. A node copies such a store instead
#: of downloading it from its recipe (ftx_setup.py pull_recipe, COPY_ONLY_KEY).
COPY_ONLY_KEY = "ftx_copy_only"

#: Tiles fetched between commits and progress reports: small enough that an
#: interrupted build loses little, large enough to keep the workers busy.
BATCH_TILES = 200

#: Web Mercator latitude limit (EPSG:3857).
MAX_LAT = 85.05112878

#: The columns ATAK requires in the tiles table. ATAK-CIV's MBTiles reader
#: accepts exactly these four, or these plus tile_alpha
#: (ATAK-CIV source at commit 889eee2, the newest public; see the FTX
#: verification record in docs/experiments/ftx-2027-iec/).
TILE_COLUMNS = {"zoom_level", "tile_column", "tile_row", "tile_data"}
TILE_COLUMNS_ALPHA = TILE_COLUMNS | {"tile_alpha"}

#: Magic bytes, to check that tiles really are the declared format.
MAGIC = {"png": b"\x89PNG\r\n\x1a\n", "jpg": b"\xff\xd8\xff"}

#: Per-tile size range used only by `estimate`, in bytes. Not measured on the
#: USGS services (unreachable from where this was written): a planning range,
#: replaced by the real figure the first build prints.
EST_TILE_BYTES = (15_000, 40_000)

#: Identifies this tool to the tile server, with no personal detail.
USER_AGENT = "fml-ftx-mbtiles/1 (offline exercise map preparation)"


class MapError(ValueError):
    """The request or the file is not acceptable."""


def parse_bbox(text: str) -> tuple[float, float, float, float]:
    """W,S,E,N in degrees, checked."""
    try:
        w, s, e, n = (float(v) for v in text.split(","))
    except ValueError as exc:
        raise MapError("bbox is W,S,E,N in decimal degrees") from exc
    if not (-180 <= w < e <= 180 and -MAX_LAT <= s < n <= MAX_LAT):
        raise MapError(f"bbox {text} is out of range or inverted")
    return w, s, e, n


def parse_zooms(text: str) -> tuple[int, int]:
    """'10-16' or '12'."""
    lo, _, hi = text.partition("-")
    zmin, zmax = int(lo), int(hi or lo)
    if not 0 <= zmin <= zmax <= 20:
        raise MapError(f"zoom range {text} is invalid")
    return zmin, zmax


def tile_xy(lon: float, lat: float, z: int) -> tuple[int, int]:
    """XYZ (slippy map) tile containing lon,lat at zoom z."""
    n = 2**z
    x = int((lon + 180.0) / 360.0 * n)
    r = math.radians(lat)
    y = int((1.0 - math.asinh(math.tan(r)) / math.pi) / 2.0 * n)
    return min(max(x, 0), n - 1), min(max(y, 0), n - 1)


def tiles_in(
    bbox: tuple[float, float, float, float], zooms: tuple[int, int]
) -> Iterator[tuple[int, int, int]]:
    """Every (z, x, y) covering bbox across the zoom range."""
    w, s, e, n = bbox
    for z in range(zooms[0], zooms[1] + 1):
        x0, y0 = tile_xy(w, n, z)
        x1, y1 = tile_xy(e, s, z)
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                yield z, x, y


def count(bbox: tuple[float, float, float, float], zooms: tuple[int, int]) -> int:
    """How many tiles tiles_in yields, without iterating them."""
    w, s, e, n = bbox
    total = 0
    for z in range(zooms[0], zooms[1] + 1):
        x0, y0 = tile_xy(w, n, z)
        x1, y1 = tile_xy(e, s, z)
        total += (x1 - x0 + 1) * (y1 - y0 + 1)
    return total


def tms_row(z: int, y: int) -> int:
    """MBTiles stores rows in TMS order: y flipped (MBTiles 1.3 spec)."""
    return (2**z - 1) - y


def create(path: Path) -> sqlite3.Connection:
    """Open out, or create an MBTiles 1.3 file with the tiles table ATAK reads."""
    if path.exists():
        db = sqlite3.connect(path)
        return db
    db = sqlite3.connect(path)
    db.executescript(
        "CREATE TABLE metadata (name TEXT, value TEXT);"
        "CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, "
        "tile_row INTEGER, tile_data BLOB);"
        "CREATE UNIQUE INDEX tile_index ON tiles (zoom_level, tile_column, tile_row);"
    )
    return db


def set_metadata(db: sqlite3.Connection, meta: dict[str, str]) -> None:
    """Replace the metadata rows."""
    db.execute("DELETE FROM metadata")
    db.executemany("INSERT INTO metadata VALUES (?, ?)", sorted(meta.items()))
    db.commit()


def detect_format(data: bytes) -> str:
    """'png' or 'jpg' from magic bytes, or raise."""
    for fmt, magic in MAGIC.items():
        if data.startswith(magic):
            return fmt
    raise MapError("tile is neither PNG nor JPEG")


def in_format(data: bytes, fmt: str) -> bytes:
    """Return the tile's picture as ``fmt`` ('png' or 'jpg').

    A store has one format, but USGSImageryOnly answers a few tiles as PNG
    among its JPEGs, the same ones every time (2026-12-21), so refusing them
    ended a pull for good (BB-69). Clear parts turn white: a JPEG has none.
    Pillow comes with python3-qrcode, which install.sh puts on every node.
    """
    try:
        from PIL import Image
    except ImportError as e:
        raise MapError("converting a tile needs python3-pil") from e
    try:
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG"]) as tile:
            picture = tile.convert("RGBA")
        out = io.BytesIO()
        if fmt == "jpg":
            ground = Image.new("RGBA", picture.size, "white")
            ground.alpha_composite(picture)
            ground.convert("RGB").save(out, "JPEG", quality=90)
        else:
            picture.save(out, "PNG")
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise MapError(f"the tile cannot be converted: {e}") from e
    return out.getvalue()


def fetch_http(url: str, timeout: float = 30) -> bytes:
    """GET one tile with this tool's user agent."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
        return r.read()


def build(
    out: Path,
    template: str,
    attribution: str,
    name: str,
    bbox: tuple[float, float, float, float],
    zooms: tuple[int, int],
    delay: float = 0.25,
    fetch: Callable[[str], bytes] = fetch_http,
    sleep: Callable[[float], None] = time.sleep,
    retries: int = 3,
    workers: int = 1,
    progress: Callable[[int, int], None] | None = None,
    stop: Callable[[], bool] | None = None,
) -> dict[str, int]:
    """Copy every tile in bbox/zooms into out, resuming a partial file.

    Each of ``workers`` makes one request at a time with ``delay`` between
    them, so a public server sees at most ``workers`` polite clients. A tile
    already in the file is not fetched again, so an interrupted build resumes.
    ``progress(done, total)`` is called after each batch; ``stop()`` returning
    true ends the build early with what it has committed.
    """
    db = create(out)
    have = {
        (z, c, r)
        for z, c, r in db.execute("SELECT zoom_level, tile_column, tile_row FROM tiles")
    }
    # A resumed file sets the format: tiles a source now answers in another one
    # are converted, since phones would read a mixed store only in part.
    row = db.execute("SELECT tile_data FROM tiles LIMIT 1").fetchone()
    fmt: str | None = detect_format(row[0]) if row else None
    stats = {"fetched": 0, "skipped": 0, "failed": 0, "bytes": 0}
    total = count(bbox, zooms)

    def one(t: tuple[int, int, int]) -> tuple[int, int, int, bytes | None]:
        z, x, y = t
        for attempt in range(retries):
            try:
                data = fetch(template.format(z=z, x=x, y=y))
            except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
                # HTTPException: a body cut short (IncompleteRead) is one failed
                # tile, not the end of the build. A refusal (404, 403) will not
                # change on asking again; too many requests (429) and a
                # timeout (408) may.
                code = getattr(e, "code", None)
                if (
                    isinstance(code, int)
                    and 400 <= code < 500
                    and code not in (408, 429)
                ):
                    break
                if attempt + 1 < retries:
                    sleep(delay * (2**attempt) + 1)
                continue
            sleep(delay)
            return z, x, y, data
        return z, x, y, None

    def batches() -> Iterator[list[tuple[int, int, int]]]:
        batch: list[tuple[int, int, int]] = []
        for z, x, y in tiles_in(bbox, zooms):
            if (z, x, tms_row(z, y)) in have:
                stats["skipped"] += 1
                continue
            batch.append((z, x, y))
            if len(batch) >= BATCH_TILES:
                yield batch
                batch = []
        if batch:
            yield batch

    pool = ThreadPoolExecutor(max_workers=workers) if workers > 1 else None
    try:
        for batch in batches():
            if stop is not None and stop():
                break
            results = pool.map(one, batch) if pool else map(one, batch)
            for z, x, y, data in results:
                if data is None:
                    stats["failed"] += 1
                    continue
                tile_fmt = detect_format(data)
                if fmt is None:
                    fmt = tile_fmt
                elif tile_fmt != fmt:
                    try:
                        data = in_format(data, fmt)
                    except MapError as e:
                        raise MapError(
                            f"mixed tile formats ({fmt} then {tile_fmt}) "
                            f"at {z}/{x}/{y}: {e}"
                        ) from e
                db.execute(
                    "INSERT INTO tiles VALUES (?, ?, ?, ?)", (z, x, tms_row(z, y), data)
                )
                stats["fetched"] += 1
                stats["bytes"] += len(data)
            db.commit()
            if progress is not None:
                progress(stats["fetched"] + stats["skipped"] + stats["failed"], total)
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
    db.commit()
    if fmt is None:
        row = db.execute("SELECT tile_data FROM tiles LIMIT 1").fetchone()
        fmt = detect_format(row[0]) if row else "jpg"
    w, s, e, n = bbox
    lo, hi = zooms
    # A file built before, for another box or zooms, keeps those tiles: the
    # metadata describes the whole file, not only this call's part.
    try:
        old = dict(db.execute("SELECT name, value FROM metadata"))
        ow, os_, oe, on = (float(v) for v in old["bounds"].split(","))
        w, s, e, n = min(w, ow), min(s, os_), max(e, oe), max(n, on)
        lo, hi = min(lo, int(old["minzoom"])), max(hi, int(old["maxzoom"]))
    except (KeyError, ValueError):
        pass  # a new file, or one without usable metadata
    set_metadata(
        db,
        {
            "name": name,
            "format": fmt,
            "type": "baselayer",
            "version": "1",
            "description": f"Copied from {template.split('/{z}')[0]}",
            "attribution": attribution,
            "bounds": f"{w},{s},{e},{n}",
            "center": f"{(w + e) / 2},{(s + n) / 2},{lo}",
            "minzoom": str(lo),
            "maxzoom": str(hi),
        },
    )
    db.close()
    return stats


def png_solid(rgb: tuple[int, int, int], size: int = 256) -> bytes:
    """Return a minimal solid-colour PNG, without any imaging library."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body))
            + kind
            + body
            + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
        )

    row = b"\x00" + bytes(rgb) * size
    raw = zlib.compress(row * size, 9)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (
        MAGIC["png"] + chunk(b"IHDR", ihdr) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")
    )


def synthetic(
    out: Path, bbox: tuple[float, float, float, float], zooms: tuple[int, int]
) -> int:
    """Write a deterministic placeholder store for tests and laboratory runs.

    Each tile is one colour derived from its z/x/y, so a wrong row order shows
    up as the wrong colour. It is not map data.
    """
    if out.exists():
        out.unlink()
    db = create(out)
    n = 0
    for z, x, y in tiles_in(bbox, zooms):
        rgb = ((x * 37) % 256, (y * 59) % 256, (z * 23) % 256)
        db.execute(
            "INSERT INTO tiles VALUES (?, ?, ?, ?)",
            (z, x, tms_row(z, y), png_solid(rgb)),
        )
        n += 1
    w, s, e, n_ = bbox
    set_metadata(
        db,
        {
            "name": "Synthetic test tiles",
            "format": "png",
            "type": "baselayer",
            "version": "1",
            "attribution": "Synthetic placeholder, not map data",
            "bounds": f"{w},{s},{e},{n_}",
            "minzoom": str(zooms[0]),
            "maxzoom": str(zooms[1]),
        },
    )
    db.close()
    return n


def validate(path: Path) -> list[str]:
    """Problems that would stop ATAK (or Martin) using the file; [] when fine."""
    if not path.is_file():
        return [f"{path} does not exist"]
    problems: list[str] = []
    try:
        # as_uri escapes "#" and "?", which a bare file: URI reads as its end.
        db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        cols = {r[1] for r in db.execute("PRAGMA table_info(tiles)")}
        if cols not in (TILE_COLUMNS, TILE_COLUMNS_ALPHA):
            problems.append(
                f"tiles columns are {sorted(cols)}, ATAK needs {sorted(TILE_COLUMNS)}"
            )
        meta = dict(db.execute("SELECT name, value FROM metadata"))
    except sqlite3.DatabaseError as e:
        return [f"not a readable MBTiles file: {e}"]
    if not meta.get("name"):
        problems.append("metadata has no name (ATAK reads it)")
    fmt = meta.get("format")
    if fmt not in MAGIC:
        problems.append(
            f"metadata format is {fmt!r}; a raster basemap needs jpg or png"
        )
    if not meta.get("attribution"):
        problems.append("metadata has no attribution (licensing)")
    if not problems:
        rows = db.execute("SELECT zoom_level, tile_data FROM tiles LIMIT 50").fetchall()
        if not rows:
            problems.append("the file holds no tiles")
        for z, data in rows:
            if not bytes(data).startswith(MAGIC[fmt]):
                problems.append(f"a zoom {z} tile is not {fmt}")
                break
    db.close()
    return problems


def summary(path: Path) -> str:
    """One line: tiles, zooms, size."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    n, zmin, zmax = db.execute(
        "SELECT count(*), min(zoom_level), max(zoom_level) FROM tiles"
    ).fetchone()
    db.close()
    return f"{n} tiles, zoom {zmin}-{zmax}, {path.stat().st_size / 1e6:.1f} MB"


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("estimate")
    b = sub.add_parser("build")
    s = sub.add_parser("synthetic")
    v = sub.add_parser("validate")
    for q in (e, b, s):
        q.add_argument("--bbox", required=True)
        q.add_argument("--zooms", required=True)
    for q in (b, s, v):
        q.add_argument("file", type=Path)
    b.add_argument("--source", required=True)
    b.add_argument("--license", help="permission held, for a non-built-in source")
    b.add_argument("--name", required=True)
    b.add_argument("--delay", type=float, default=0.25)
    b.add_argument(
        "--workers", type=int, default=1, help="parallel requests (default 1)"
    )
    a = p.parse_args(argv)
    try:
        if a.cmd == "validate":
            problems = validate(a.file)
            for problem in problems:
                print(f"invalid: {problem}", file=sys.stderr)
            if not problems:
                print(f"ok: {summary(a.file)}")
            return 1 if problems else 0
        bbox, zooms = parse_bbox(a.bbox), parse_zooms(a.zooms)
        if a.cmd == "estimate":
            n = count(bbox, zooms)
            lo, hi = (n * t / 1e6 for t in EST_TILE_BYTES)
            print(f"{n} tiles; roughly {lo:.0f}-{hi:.0f} MB at 15-40 KB a tile")
            return 0
        if a.cmd == "synthetic":
            print(f"wrote {synthetic(a.file, bbox, zooms)} tiles")
            return 0
        if a.source in SOURCES:
            template, attribution = SOURCES[a.source]
        elif "{z}" in a.source and a.license:
            template, attribution = a.source, a.license
        else:
            raise MapError("use a built-in source, or an XYZ template with --license")
        stats = build(
            a.file,
            template,
            attribution,
            a.name,
            bbox,
            zooms,
            a.delay,
            workers=a.workers,
        )
        print(stats)
        print(summary(a.file))
        return 1 if stats["failed"] else 0
    except MapError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
