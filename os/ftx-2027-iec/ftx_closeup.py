"""Draw a map closer than it was stored, by enlarging its deepest picture (BB-87).

A map is stored to one deepest zoom, and TAK apps draw an empty grid beyond the
deepest zoom their map source names (iTAK 2.12.3 on the Program Owner's phone,
2026-12-22: 359 tiles asked for, none past the source's maxZoom). The source
therefore names a deeper zoom (ftx_render.map_source_xml), and nginx asks here for
every close tile. A stored one is passed on as it is. For any other, the answer is
the matching part of the nearest stored tile above it, enlarged: soft, not blank. It
adds no detail to the map.

That also fills the gaps in a map with more detail in some places than in others:
Martin answers those with an empty 204, which nginx cannot send on to another server.

A phone asks for a screen of tiles at once, most of them parts of the same stored
picture. So the last few stored pictures are kept, open, and Martin is asked how deep
a map goes instead of for one zoom after another. That is a few megabytes: a node may
have 4 GB of memory or less. The tiles already made are kept on the card by nginx
(templates/nginx-map-service.conf), up to a limit.

The setup page's satellite map can have add-ons with sharper pictures of chosen
squares (ftx_sharper.py). For a close tile of that map they are asked first, so a
phone keeps its one map and sees each square get sharper.

Only this node reaches it, through nginx. The stored tiles come from Martin, so
this opens no map file. Pillow comes with python3-qrcode (install.sh).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from collections.abc import Callable
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TypeVar

from PIL import Image

#: The same shape nginx lets through (templates/nginx-map-service.conf).
TILE = re.compile(
    r"/tiles/([a-z0-9][a-z0-9-]{0,40})/([0-9]{1,2})/([0-9]{1,10})/([0-9]{1,10})"
)
MARTIN = "http://127.0.0.1:3000"
MARTIN_TIMEOUT_S = 5.0
JPEG_QUALITY = 80
#: Stored tiles kept in memory, about 20 KB each, and how long: a map that is
#: replaced shows within this time.
KEEP_TILES, KEEP_S = 64, 60.0
#: Opened pictures kept in memory, 256 KB each at most.
KEEP_OPEN = 8
#: How long a phone keeps a tile before it asks again, in seconds. nginx asks every
#: KEEP_S; both are told "the same" without the tile being made again.
PHONE_KEEPS_S = 3600
#: The same for a tile enlarged from a picture further out: a sharper one can come at
#: any time, and a phone that kept the blurred one showed both side by side (BB-117).
ENLARGED_KEEPS_S = 60

#: The add-ons of a satellite map, by its id (ftx_sharper.py), and their first zoom.
SHARPENED = re.compile(r"(aor-\d{6}-\d{4})-imagery")
MOST_ADDONS = 9
ADDON_FIRST = 17
#: The same for the squares with a zoom closer still. One can be missing: where no
#: photo is that sharp, there is nothing to install.
MOST_FINE, FINE_FIRST = 3, 19
#: Which add-on has a square is kept for this many squares, a few bytes each.
KEEP_SQUARES = 4096

T = TypeVar("T")
#: A stored tile and its media type, or None where the map has none.
Stored = Callable[[str, int, int, int], tuple[bytes, str] | None]
#: The deepest zoom a map has anywhere, or None when that is not known.
Deepest = Callable[[str], int | None]


def from_martin(name: str, z: int, x: int, y: int) -> tuple[bytes, str] | None:
    """Ask Martin for one stored tile. It answers 204 inside a map with a hole."""
    try:
        with urllib.request.urlopen(  # noqa: S310 (a fixed local http address)
            f"{MARTIN}/{name}/{z}/{x}/{y}", timeout=MARTIN_TIMEOUT_S
        ) as r:
            body = r.read()
            return (body, r.headers.get_content_type()) if body else None
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def martin_deepest(name: str) -> int | None:
    """Ask Martin for a map's deepest zoom, from its TileJSON."""
    try:
        with urllib.request.urlopen(  # noqa: S310 (a fixed local http address)
            f"{MARTIN}/{name}", timeout=MARTIN_TIMEOUT_S
        ) as r:
            deepest = json.load(r).get("maxzoom")
    except (OSError, ValueError, AttributeError):  # the tile itself says more
        return None
    return deepest if type(deepest) is int else None


def with_addons(
    stored: Stored, map_deepest: Deepest, clock: Callable[[], float]
) -> tuple[Stored, Deepest]:
    """Return both, with a map's add-ons looked in as if they were part of it.

    An add-on has a square whole, or parts of it where no photo covers the rest, so
    one zoom 17 tile does not say which add-on has it: each part is asked for.
    """

    def addons(name: str) -> list[str]:
        found = SHARPENED.fullmatch(name)
        if not found:
            return []
        names = (f"{found[1]}-close{i}" for i in range(1, MOST_ADDONS + 1))
        out = []
        for addon in names:
            if map_deepest(addon) is None:
                break  # they are installed in order
            out.append(addon)
        return out

    def fine(name: str) -> list[str]:
        found = SHARPENED.fullmatch(name)
        names = (
            (f"{found[1]}-fine{i}" for i in range(1, MOST_FINE + 1)) if found else ()
        )
        return [addon for addon in names if map_deepest(addon) is not None]

    def fine_holder(name: str, x: int, y: int) -> str | None:
        """Return the add-on that has a zoom 19 tile."""
        return next((a for a in fine(name) if stored(a, FINE_FIRST, x, y)), None)

    def holder(name: str, x: int, y: int) -> str | None:
        """Return the add-on that has a zoom 17 tile."""
        for addon in addons(name):
            if stored(addon, ADDON_FIRST, x, y):
                return addon
        return None

    holder = keep(holder, KEEP_SQUARES, KEEP_S, clock)
    fine_holder = keep(fine_holder, KEEP_SQUARES, KEEP_S, clock)

    def tile(name: str, z: int, x: int, y: int) -> tuple[bytes, str] | None:
        up = z - ADDON_FIRST
        if up >= 0 and SHARPENED.fullmatch(name):
            closest = z - FINE_FIRST
            if closest >= 0:
                addon = fine_holder(name, x >> closest, y >> closest)
            else:
                addon = holder(name, x >> up, y >> up)
            found = stored(addon, z, x, y) if addon else None
            if found:
                return found
        return stored(name, z, x, y)

    def deepest(name: str) -> int | None:
        own = map_deepest(name)
        if own is None:
            return None
        return max([own, *(map_deepest(a) or 0 for a in addons(name) + fine(name))])

    return tile, deepest


def keep(
    ask: Callable[..., T], most: int, seconds: float, clock: Callable[[], float]
) -> Callable[..., T]:
    """Remember the last answers of ask, at most this many and this long."""
    kept: OrderedDict[object, tuple[float, T]] = OrderedDict()
    lock = threading.Lock()

    def answer(*args: object) -> T:
        now = clock()
        with lock:
            found = kept.get(args)
            if found and now - found[0] < seconds:
                kept.move_to_end(args)
                return found[1]
        new = ask(*args)  # an error is not kept
        with lock:
            kept[args] = (now, new)
            kept.move_to_end(args)
            while len(kept) > most:
                kept.popitem(last=False)
        return new

    return answer


@lru_cache(maxsize=KEEP_OPEN)
def opened(tile: bytes) -> tuple[Image.Image, str]:
    """Return a stored tile as a picture ready to enlarge, and its format."""
    with Image.open(io.BytesIO(tile)) as whole:
        # A palette picture enlarges without smoothing; a grey or RGB one is kept.
        mode = "RGBA" if whole.mode in ("P", "1") else whole.mode
        return whole.convert(mode), whole.format or "PNG"


def enlarge(tile: bytes, steps: int, x: int, y: int) -> bytes:
    """Return the part of a tile that covers x, y, steps zooms closer.

    Same size and format as the tile. Each step halves the part's side.
    """
    picture, kind = opened(tile)
    width, height = picture.size
    parts = 1 << steps
    left, top = (x % parts) * width / parts, (y % parts) * height / parts
    part = picture.resize(
        (width, height),
        Image.Resampling.BILINEAR,
        box=(left, top, left + width / parts, top + height / parts),
    )
    out = io.BytesIO()
    part.save(out, kind, **({"quality": JPEG_QUALITY} if kind == "JPEG" else {}))
    return out.getvalue()


def nearest(
    path: str,
    most: int,
    deepest: int,
    stored: Stored,
    map_deepest: Deepest = lambda _name: None,
) -> tuple[bytes, str, int, int, int] | None:
    """Return the stored tile at path, else the nearest one above it.

    With it, how many zooms above, and the column and row asked for. None where the
    map has nothing. most limits how many zooms one stored tile is stretched over.
    """
    found = TILE.fullmatch(path)
    if not found:
        return None
    name, (z, x, y) = found[1], (int(n) for n in found.groups()[1:])
    if z > deepest or x >= 1 << z or y >= 1 << z:
        return None
    ends = map_deepest(name)
    first = max(0, z - ends) if ends is not None else 0
    for steps in range(first, min(most, z) + 1):
        tile = stored(name, z - steps, x >> steps, y >> steps)
        if tile:
            return *tile, steps, x, y
    return None


def closer(
    path: str, most: int, deepest: int, stored: Stored = from_martin
) -> tuple[bytes, str] | None:
    """Return the stored tile at path, else one made from the nearest above it."""
    found = nearest(path, most, deepest, stored)
    if not found:
        return None
    tile, media, steps, x, y = found
    return (enlarge(tile, steps, x, y) if steps else tile), media


def handler(
    most: int,
    deepest: int,
    stored: Stored = from_martin,
    map_deepest: Deepest = martin_deepest,
    clock: Callable[[], float] = time.monotonic,
) -> type[BaseHTTPRequestHandler]:
    """Return a request handler for these limits."""
    stored, map_deepest = with_addons(
        keep(stored, KEEP_TILES, KEEP_S, clock),
        keep(map_deepest, KEEP_TILES, KEEP_S, clock),
        clock,
    )

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            """Answer with a tile, 404 where there is no map, 502 without Martin."""
            try:
                path = self.path.split("?", 1)[0]
                found = nearest(path, most, deepest, stored, map_deepest)
                if found is None:
                    self.send_error(404)
                    return
                tile, media, steps, x, y = found
                # A phone or nginx asks again for a tile it kept, and is told it is
                # the same: the same stored picture and part, so nothing is made.
                part = f"{steps}/{x}/{y}/{JPEG_QUALITY}" if steps else ""
                tag = f'"{hashlib.sha256(tile + part.encode()).hexdigest()[:22]}"'
                same = self.headers.get("If-None-Match") == tag
                if steps and not same:
                    tile = enlarge(tile, steps, x, y)
            except OSError as e:  # Martin is away, or the stored tile is damaged
                print(f"no closer tile for {self.path!r}: {e}", flush=True)
                self.send_error(502)
                return
            self.send_response(304 if same else 200)
            self.send_header("ETag", tag)
            keeps = ENLARGED_KEEPS_S if steps else PHONE_KEEPS_S
            self.send_header("Cache-Control", f"public, max-age={keeps}")
            self.send_header("X-Accel-Expires", str(int(KEEP_S)))
            if same:
                self.end_headers()
                return
            self.send_header("Content-Type", media)
            self.send_header("Content-Length", str(len(tile)))
            self.end_headers()
            self.wfile.write(tile)

        def log_message(self, format: str, *args: object) -> None:
            """Say nothing: nginx has the request in its own log."""

    return Handler


def main() -> None:
    """Serve on this node's loopback address."""
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=8093)
    p.add_argument("--most", type=int, required=True)
    p.add_argument("--deepest", type=int, required=True)
    a = p.parse_args()
    ThreadingHTTPServer(
        ("127.0.0.1", a.port), handler(a.most, a.deepest)
    ).serve_forever()


if __name__ == "__main__":
    main()
