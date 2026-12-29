"""One page about the exercise for people without TAK (FTX experimental, B-58).

ftx_record.py writes it as ``report.html`` beside the full record: who was where and
when, the pins, the chat, and a picture of the area from this node's own maps. It is
one file with nothing to fetch, so it opens on a phone with no signal and prints.

It holds names, places and words, as the rest of the record does.
"""

from __future__ import annotations

import base64
import html
import math
import statistics
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

Row = dict[str, str]
Tile = Callable[[int, int, int], bytes | None]

TILE = 256
#: The picture is at most this many tiles each way: about 1 MB of pictures.
TILES_ACROSS = 4
MAX_ZOOM = 16
#: Space around the people, as a part of the area, and at least this many degrees.
MARGIN, MIN_SPAN = 0.12, 0.002
#: Each person's list shows at most this many times, evenly spread.
TIMES_EACH = 12
#: Someone who moved less than this since the line above gets no new line.
STILL_M = 30.0
#: A place this far from the middle of them all is left off the map, and the page
#: says so: one phone with a wrong fix made everyone else a single dot.
FAR_M = 100_000.0
#: A line on the map breaks where someone was silent this long.
GAP_S = 600.0
CHAT_ROWS, PIN_ROWS = 200, 100
#: Dark enough on a map and on paper; after these they repeat with a dashed line.
COLOURS = (
    *("#b3001b", "#0b4f9e", "#1b6e2c", "#7a1fa2", "#a34700", "#00646e"),
    *("#5a4a00", "#c2185b", "#37474f", "#3f3fbf"),
)


@dataclass(frozen=True)
class Fix:
    """Where someone was at one time."""

    at: float
    lat: float
    lon: float


def seconds(text: str) -> float | None:
    """Return a record's UTC time in seconds, or None."""
    try:
        at = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None
    return at.replace(tzinfo=UTC).timestamp()


def fix(row: Row) -> Fix | None:
    """Return a row's time and place, or None if either is unusable."""
    at = seconds(row.get("time_utc", ""))
    try:
        lat, lon = float(row["latitude"]), float(row["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    # A phone without a fix reports exactly 0, 0; the map stops at 85 degrees.
    if at is None or not (abs(lat) <= 85 and abs(lon) <= 180) or (lat, lon) == (0, 0):
        return None
    return Fix(at, lat, lon)


def tracks(positions: Iterable[Row]) -> dict[str, list[Fix]]:
    """Return each callsign's fixes in time order."""
    found: dict[str, list[Fix]] = {}
    for row in positions:
        here = fix(row)
        if here is not None:
            name = row.get("callsign") or row.get("device_uid") or "unknown"
            found.setdefault(name, []).append(here)
    return {
        name: sorted(found[name], key=lambda f: f.at)
        for name in sorted(found, key=str.casefold)
    }


def spread(fixes: Sequence[Fix], most: int = TIMES_EACH) -> list[Fix]:
    """Return at most ``most`` fixes, first and last included, evenly over time."""
    if len(fixes) <= most:
        return list(fixes)
    first, last = fixes[0].at, fixes[-1].at
    chosen: list[Fix] = []
    for i in range(most):
        want = first + (last - first) * i / (most - 1)
        nearest = min(fixes, key=lambda f: abs(f.at - want))
        if nearest not in chosen:
            chosen.append(nearest)
    return chosen


def metres(a: Fix, b: Fix) -> float:
    """Return about how far apart two places are."""
    north = (a.lat - b.lat) * 111_320
    east = (a.lon - b.lon) * 111_320 * math.cos(math.radians(a.lat))
    return math.hypot(north, east)


def nearby(places: Sequence[Fix]) -> set[Fix]:
    """Return the places that belong on one map: those near the middle of them."""
    if not places:
        return set()
    middle = Fix(
        0.0,
        statistics.median(p.lat for p in places),
        statistics.median(p.lon for p in places),
    )
    return {p for p in places if metres(p, middle) <= FAR_M} or set(places)


def moved(fixes: Sequence[Fix]) -> list[Fix]:
    """Return the fixes at which someone was in a new place, and the first."""
    out = list(fixes[:1])
    for f in fixes[1:]:
        if metres(f, out[-1]) >= STILL_M:
            out.append(f)
    return out


def world(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    """Return a place in Web Mercator pixels, as map tiles use them."""
    size = TILE * 2**zoom
    y = math.asinh(math.tan(math.radians(lat))) / math.pi
    return (lon + 180) / 360 * size, (1 - y) / 2 * size


@dataclass(frozen=True)
class View:
    """The part of the map the picture shows, in pixels at one zoom."""

    zoom: int
    left: float
    top: float
    width: float
    height: float

    def at(self, place: Fix) -> tuple[float, float]:
        """Return where a place falls in the picture."""
        x, y = world(place.lat, place.lon, self.zoom)
        return round(x - self.left, 1), round(y - self.top, 1)


def view(places: Sequence[Fix]) -> View:
    """Return the closest view that holds every place."""
    lats, lons = [p.lat for p in places], [p.lon for p in places]
    tall = max((max(lats) - min(lats)) * MARGIN, MIN_SPAN)
    wide = max((max(lons) - min(lons)) * MARGIN, MIN_SPAN)
    north, south = max(lats) + tall, min(lats) - tall
    west, east = min(lons) - wide, max(lons) + wide
    most = TILE * (TILES_ACROSS - 1)  # one more may show at the edges
    for zoom in range(MAX_ZOOM, -1, -1):
        left, top = world(min(north, 85.0), max(west, -180.0), zoom)
        right, bottom = world(max(south, -85.0), min(east, 180.0), zoom)
        if (right - left <= most and bottom - top <= most) or zoom == 0:
            break
    return View(zoom, left, top, right - left, bottom - top)


def tiles(v: View, tile: Tile) -> str:
    """Return the map pictures under the tracks; none is fine."""
    out = []
    for x in range(int(v.left // TILE), int((v.left + v.width) // TILE) + 1):
        for y in range(int(v.top // TILE), int((v.top + v.height) // TILE) + 1):
            data = tile(v.zoom, x, y)
            if not data:
                continue
            kind = "png" if data[:4] == b"\x89PNG" else "jpeg"
            out.append(
                f'<image x="{x * TILE - v.left:.1f}" y="{y * TILE - v.top:.1f}" '
                f'width="{TILE}" height="{TILE}" href="data:image/{kind};base64,'
                f'{base64.b64encode(data).decode()}"/>'
            )
    return "".join(out)


def scale_bar(v: View, lat: float) -> str:
    """Return a bar of a round length in metres, about a quarter of the width."""
    metre = TILE * 2**v.zoom / (40_075_017 * math.cos(math.radians(lat)))
    want = v.width / 4 / metre
    ten = 10 ** math.floor(math.log10(want))
    length = max(n * ten for n in (1, 2, 5) if n * ten <= want)
    words = f"{length / 1000:g} km" if length >= 1000 else f"{length:g} m"
    x, y = 10, v.height - 10
    return (
        f'<path class="bar" d="M{x} {y:.1f}h{length * metre:.1f}"/>'
        f'<text x="{x}" y="{y - 6:.1f}">{words}</text>'
    )


def line(v: View, fixes: Sequence[Fix]) -> str:
    """Return one person's path, broken where nothing was heard."""
    path, last = "", None
    for f in fixes:
        x, y = v.at(f)
        path += ("L" if last is not None and f.at - last <= GAP_S else "M") + f"{x} {y}"
        last = f.at
    return path


def picture(
    people: dict[str, list[Fix]], pins: Sequence[tuple[str, Fix]], tile: Tile
) -> str:
    """Return the map with everyone's tracks and the numbered pins."""
    places = [f for fixes in people.values() for f in fixes] + [f for _n, f in pins]
    if not places:
        return "<p>No positions were recorded.</p>"
    near = nearby(places)
    shown = [p for p in places if p in near]
    v = view(shown)
    parts = [tiles(v, tile)]
    for i, everywhere in enumerate(people.values()):
        fixes = [f for f in everywhere if f in near]
        if not fixes:
            continue
        style = f'stroke="{colour(i)}"' + (' stroke-dasharray="6 4"' if dash(i) else "")
        d = line(v, fixes)
        x, y = v.at(fixes[-1])
        parts.append(
            f'<path class="halo" d="{d}"/><path class="way" {style} d="{d}"/>'
            f'<circle cx="{x}" cy="{y}" r="8" fill="{colour(i)}"/>'
            f'<text class="n" x="{x}" y="{y + 4}">{i + 1}</text>'
        )
    for i, (_name, place) in enumerate(pins):
        if place not in near:
            continue
        x, y = v.at(place)
        parts.append(
            f'<path class="pin" d="M{x} {y}l-7 -14h14z"/>'
            f'<text class="p" x="{x}" y="{y - 17:.1f}">{letter(i)}</text>'
        )
    parts.append(scale_bar(v, shown[0].lat))
    left = len(places) - len(shown)
    note = (
        f"<p>{count(left, 'place')} over {FAR_M / 1000:.0f} km from the rest not on "
        "the map. A phone may have had a wrong position.</p>"
        if left
        else ""
    )
    return (
        f'<svg viewBox="0 0 {v.width:.1f} {v.height:.1f}" role="img" '
        f'aria-label="Map of where everyone went">{"".join(parts)}</svg>{note}'
    )


def count(n: int, one: str, many: str = "") -> str:
    """Return a number and its word: 1 pin, 2 pins."""
    return f"{n} {one if n == 1 else many or one + 's'}"


def colour(i: int) -> str:
    """Return the colour of the i-th person."""
    return COLOURS[i % len(COLOURS)]


def dash(i: int) -> bool:
    """Whether the i-th person's colour is used a second time."""
    return i >= len(COLOURS)


def letter(i: int) -> str:
    """Return A to Z, then AA, for the i-th pin."""
    return (letter(i // 26 - 1) if i >= 26 else "") + chr(65 + i % 26)


STYLE = """
:root{color-scheme:light}
body{font:16px/1.45 system-ui,sans-serif;color:#161a14;background:#fff;margin:0 auto;
 max-width:60rem;padding:0 1rem 2rem;overflow-wrap:anywhere}
.label{background:#161a14;color:#fff;text-align:center;font-weight:700;margin:0 -1rem;
 padding:.4rem}
h1{font-size:1.6rem;line-height:1.2;margin:1rem 0 .25rem}
h2{font-size:1.15rem;margin:1.5rem 0 .5rem;break-after:avoid}
svg{display:block;width:100%;height:auto;max-height:80vh;border:1px solid #9aa093;
 background:#eef0ea}
svg text{font:600 12px system-ui,sans-serif;paint-order:stroke;stroke:#fff;
 stroke-width:3px}
svg .n{fill:#fff;stroke:none;text-anchor:middle;font-size:11px}
svg .p{text-anchor:middle}
.halo{fill:none;stroke:#fff;stroke-width:5;stroke-linejoin:round;opacity:.8}
.way{fill:none;stroke-width:2.5;stroke-linejoin:round}
.pin{fill:#161a14;stroke:#fff}
.bar{stroke:#161a14;stroke-width:4}
.people{columns:17rem;column-gap:1.5rem}
.person{break-inside:avoid;margin:0 0 1rem}
.person h3{font-size:1rem;margin:0}
.key span{display:inline-block;margin:0 1rem .35rem 0}
.key b,.person h3 b{display:inline-block;min-width:1.5rem;border-radius:1rem;color:#fff;
 text-align:center;margin-right:.4rem}
table{border-collapse:collapse;width:100%}
td,th{text-align:left;vertical-align:top;padding:.15rem .6rem .15rem 0;
 border-bottom:1px solid #d8dcd2}
td:first-child{white-space:nowrap;font-variant-numeric:tabular-nums}
p{margin:.25rem 0}
@media print{body{font-size:9pt;max-width:none}svg{max-height:14cm}
 .people{columns:3}.person td{padding-top:0;padding-bottom:0}
 .label{print-color-adjust:exact;-webkit-print-color-adjust:exact}
 svg,.key b,.person h3 b{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
"""


def place_text(f: Fix) -> str:
    """Return a place as people read it out, to about a metre."""
    return f"{f.lat:.5f}, {f.lon:.5f}"


def page(
    name: str,
    positions: Iterable[Row],
    chat: Sequence[Row],
    pins: Sequence[Row],
    tile: Tile = lambda _z, _x, _y: None,
    label: str = "",
    local: Callable[[float], time.struct_time] = time.localtime,
) -> bytes:
    """Return the report. Everything in it came from people, so all is escaped."""
    esc = html.escape
    people = tracks(positions)
    marked = [(r, f) for r in pins if (f := fix(r)) is not None]
    shown = marked[-PIN_ROWS:]
    times = [f.at for fixes in people.values() for f in fixes]
    times += [t for r in [*chat, *pins] if (t := seconds(r.get("time_utc", "")))]
    days = {time.strftime("%Y-%m-%d", local(t)) for t in times}
    form = "%H:%M" if len(days) < 2 else "%d %b %H:%M"

    def clock(at: float | None) -> str:
        return time.strftime(form, local(at)) if at is not None else ""

    head = "No messages or positions were recorded."
    if times:
        begin, end = local(min(times)), local(max(times))
        head = (
            f"{time.strftime('%A %d %B %Y, %H:%M', begin)} to "
            f"{time.strftime('%H:%M' if len(days) < 2 else '%d %B, %H:%M', end)} "
            f"({esc(time.strftime('%Z', begin))}). "
            f"{count(len(people), 'person', 'people')} "
            f"with a position, {count(len(marked), 'pin')}, "
            f"{count(len(chat), 'chat message')}."
        )
    blocks = []
    for i, (who, fixes) in enumerate(people.items()):
        rows = "".join(
            f"<tr><td>{clock(f.at)}</td><td>{place_text(f)}</td></tr>"
            for f in moved(spread(fixes))
        )
        blocks.append(
            f'<div class="person"><h3><b style="background:{colour(i)}">{i + 1}</b>'
            f"{esc(who)}</h3><p>{clock(fixes[0].at)} to {clock(fixes[-1].at)}</p>"
            f"<table>{rows}</table></div>"
        )
    key = "".join(
        f'<span><b style="background:{colour(i)}">{i + 1}</b>{esc(who)}</span>'
        for i, who in enumerate(people)
    )
    pin_rows = "".join(
        f"<tr><td>{letter(i)}</td><td>{clock(f.at)}</td>"
        f"<td>{esc(r.get('callsign') or 'Unnamed')}</td>"
        f"<td>{esc(r.get('sender') or '')}</td><td>{place_text(f)}</td>"
        f"<td>{esc(r.get('remarks') or '')}</td></tr>"
        for i, (r, f) in enumerate(shown)
    )
    chat_rows = "".join(
        f"<tr><td>{clock(seconds(r.get('time_utc', '')))}</td>"
        f"<td><b>{esc(r.get('sender') or 'Unknown')}</b> to "
        f"{esc(r.get('room') or 'unknown')}</td><td>{esc(r.get('message') or '')}</td>"
        "</tr>"
        for r in chat[-CHAT_ROWS:]
    )

    def left_out(kind: str, total: int, most: int) -> str:
        if total <= most:
            return ""
        return f"<p>The newest {most} of {total} {kind}. The record has all.</p>"

    band = f'<p class="label">{esc(label)}</p>' if label else ""
    pictured = [(r.get("callsign", ""), f) for r, f in shown]
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{esc(name)}: exercise report</title><style>{STYLE}</style></head>"
        f"<body>{band}<h1>{esc(name)}</h1><p>{head}</p>"
        "<p>It holds names, places and messages. Keep it as the recording notice "
        "says.</p>"
        f"<h2>Where everyone went</h2>{picture(people, pictured, tile)}"
        f'<p class="key">{key}</p>'
        "<p>A number is where that person was last. A letter is a pin.</p>"
        "<h2>Who was where, and when</h2>"
        "<p>A new line only where someone had moved. Latitude and longitude.</p>"
        f'<div class="people">{"".join(blocks)}</div>'
        + (
            f"<h2>Pins</h2>{left_out('pins', len(marked), PIN_ROWS)}<table><tr>"
            "<th></th><th>Last changed</th><th>Name</th><th>From</th><th>Place</th>"
            f"<th>Notes</th></tr>{pin_rows}</table>"
            if marked
            else ""
        )
        + (
            f"<h2>Chat</h2>{left_out('messages', len(chat), CHAT_ROWS)}"
            f"<table>{chat_rows}</table>"
            if chat
            else ""
        )
        + f"{band}</body></html>\n"
    ).encode()
