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

Only this node reaches it, through nginx. The stored tiles come from Martin, so
this opens no map file. Pillow comes with python3-qrcode (install.sh).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image

#: The same shape nginx lets through (templates/nginx-map-service.conf).
TILE = re.compile(
    r"/tiles/([a-z0-9][a-z0-9-]{0,40})/([0-9]{1,2})/([0-9]{1,10})/([0-9]{1,10})"
)
MARTIN = "http://127.0.0.1:3000"
MARTIN_TIMEOUT_S = 5.0
JPEG_QUALITY = 80

#: A stored tile and its media type, or None where the map has none.
Stored = Callable[[str, int, int, int], tuple[bytes, str] | None]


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


def enlarge(tile: bytes, steps: int, x: int, y: int) -> bytes:
    """Return the part of a tile that covers x, y, steps zooms closer.

    Same size and format as the tile. Each step halves the part's side.
    """
    with Image.open(io.BytesIO(tile)) as whole:
        kind = whole.format or "PNG"
        # A palette picture enlarges without smoothing; a grey or RGB one is kept.
        picture = whole.convert("RGBA") if whole.mode in ("P", "1") else whole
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


def closer(
    path: str, most: int, deepest: int, stored: Stored = from_martin
) -> tuple[bytes, str] | None:
    """Return the stored tile at path, else one made from the nearest above it.

    None where the map has nothing.

    most limits how many zooms one stored tile is stretched over.
    """
    found = TILE.fullmatch(path)
    if not found:
        return None
    name, (z, x, y) = found[1], (int(n) for n in found.groups()[1:])
    if z > deepest or x >= 1 << z or y >= 1 << z:
        return None
    for steps in range(min(most, z) + 1):
        tile = stored(name, z - steps, x >> steps, y >> steps)
        if tile:
            return (enlarge(tile[0], steps, x, y) if steps else tile[0]), tile[1]
    return None


def handler(
    most: int, deepest: int, stored: Stored = from_martin
) -> type[BaseHTTPRequestHandler]:
    """Return a request handler for these limits."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            """Answer with a tile, 404 where there is no map, 502 without Martin."""
            try:
                tile = closer(self.path.split("?", 1)[0], most, deepest, stored)
            except OSError as e:  # Martin is away, or the stored tile is damaged
                print(f"no closer tile for {self.path!r}: {e}", flush=True)
                self.send_error(502)
                return
            if tile is None:
                self.send_error(404)
                return
            # A phone asks again for a tile it kept, and is told it is the same.
            tag = f'"{hashlib.sha256(tile[0]).hexdigest()[:22]}"'
            same = self.headers.get("If-None-Match") == tag
            self.send_response(304 if same else 200)
            self.send_header("ETag", tag)
            if same:
                self.end_headers()
                return
            self.send_header("Content-Type", tile[1])
            self.send_header("Content-Length", str(len(tile[0])))
            self.end_headers()
            self.wfile.write(tile[0])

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
