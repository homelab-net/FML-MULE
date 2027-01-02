#!/usr/bin/env python3
"""Draw the nodes and people on the topographic map (FTX 2027, B-116).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). The map of the Operations
page. Program Owner, 2027-01-01: "it should drop everything onto an appropriately
zoomed topo map", and always the topo map, however close.

It fits itself to the nodes, every emergency and everyone's last place today. One
person far away would leave the rest a single dot, so they become an arrow at the
edge with name, distance and age. A node or an emergency never does.

Its own pictures end at FIT_ZOOM. By hand it goes to CLOSEST with the deepest picture
enlarged, as ftx_closeup.py does for phones: soft, never blank.

The topographic pictures are light by day and by night, so the colors here are fixed.
"""

from __future__ import annotations

import html
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import ftx_operations_words as words
from ftx_report import TILE, world

FIT_ZOOM, CLOSEST, WIDEST = 16, 19, 3
#: Room around what is fitted, for the names.
EDGE = 46
#: Leaving the farthest people out must show the rest this many times closer.
WORTH_ZOOMS = 2
#: A map this close can still be read, about 3 km across on a phone: everyone is on it.
READABLE = 14
#: Never leave out more than this share of the places.
MOST_OUT = 1 / 3
#: Dots nearer than this, in pixels, are drawn as one.
TOGETHER = 20.0
CHAR_W, LINE_H = 9.0, 15
#: The age of a position is written by its name from here on.
OLD_S = 300
SIZES = (280, 1000)

INK, HALO, GREEN, ORANGE, RED = "#14211b", "#fff", "#0f5a3e", "#b84300", "#b3261e"

Point = tuple[float, float]


@dataclass(frozen=True)
class View:
    """The part of the map shown: its center, zoom and size in pixels."""

    lat: float
    lon: float
    zoom: int
    width: int
    height: int

    def at(self, lat: float, lon: float) -> Point:
        """Return where a place falls in the picture."""
        x, y = world(lat, lon, self.zoom)
        mid_x, mid_y = world(self.lat, self.lon, self.zoom)
        return x - mid_x + self.width / 2, y - mid_y + self.height / 2

    def holds(self, p: Point, edge: float = 0) -> bool:
        """Whether a point of the picture is inside it."""
        inside = edge <= p[0] <= self.width - edge
        return inside and edge <= p[1] <= self.height - edge


def unworld(x: float, y: float, zoom: int) -> Point:
    """Return the place at these map pixels: the reverse of world()."""
    size = TILE * 2**zoom
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / size))))
    return lat, x / size * 360 - 180


def fit(points: list[Point], width: int, height: int) -> View:
    """Return the closest view that holds every place, FIT_ZOOM at most."""
    for zoom in range(FIT_ZOOM, WIDEST - 1, -1):
        spots = [world(lat, lon, zoom) for lat, lon in points]
        xs, ys = [s[0] for s in spots], [s[1] for s in spots]
        wide, tall = max(xs) - min(xs), max(ys) - min(ys)
        if zoom == WIDEST or (wide <= width - 2 * EDGE and tall <= height - 2 * EDGE):
            break
    lat, lon = unworld((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2, zoom)
    return View(lat, lon, zoom, width, height)


def metres(a: Point, b: Point) -> float:
    """Return the distance between two places."""
    la, lb = math.radians(a[0]), math.radians(b[0])
    half = math.sin((lb - la) / 2) ** 2
    half += math.cos(la) * math.cos(lb) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(half))


COMPASS = ("north", "northeast", "east", "southeast", "south", "southwest", "west")


def direction(a: Point, b: Point) -> str:
    """Say in which direction b is from a."""
    east = (b[1] - a[1]) * math.cos(math.radians(a[0]))
    turn = math.degrees(math.atan2(east, b[0] - a[0])) % 360
    return (*COMPASS, "northwest")[round(turn / 45) % 8]


def where_line(place: Point, mules: list[dict[str, Any]]) -> str:
    """Say where a place is, to read out: coordinates, and from the nearest node."""
    at = f"{place[0]:.5f}, {place[1]:.5f}"
    known = [m for m in mules if m["point"]]
    if not known:
        return at
    m = min(known, key=lambda m: metres(m["point"], place))
    far = metres(m["point"], place)
    if far < 30:
        return f"{at}, at {m['name']}"
    return f"{at}, {distance(far)} {direction(m['point'], place)} of {m['name']}"


def far_away(
    fixed: list[Point], people: list[dict[str, Any]], width: int, height: int
) -> set[str]:
    """Return who would leave the rest unreadable: the fewest that make it worth it."""
    places = {p["uid"]: (p["point"][0], p["point"][1]) for p in people}
    every = [*fixed, *places.values()]
    if len(every) < 3:
        return set()
    middle = (
        sorted(p[0] for p in every)[len(every) // 2],
        sorted(p[1] for p in every)[len(every) // 2],
    )
    now = fit(every, width, height).zoom
    if now >= READABLE:
        return set()
    order = sorted(places, key=lambda u: -metres(places[u], middle))
    for count in range(1, int(len(every) * MOST_OUT) + 1):
        out = set(order[:count])
        rest = [*fixed, *(p for u, p in places.items() if u not in out)]
        if len(out) == count and rest:
            if fit(rest, width, height).zoom - now >= WORTH_ZOOMS:
                return out
    return set()


def tile_at(
    z: int, x: int, y: int, stored: Callable[[int, int, int], bytes | None]
) -> bytes | None:
    """Return the topo picture for a tile, enlarged from a wider one if need be."""
    if not (0 <= z <= CLOSEST and 0 <= x < 2**z and 0 <= y < 2**z):
        return None
    for up in range(min(z, CLOSEST) + 1):
        data = stored(z - up, x >> up, y >> up)
        if data is not None:
            if up == 0:
                return data
            import ftx_closeup  # needs Pillow, which only this line does

            return ftx_closeup.enlarge(data, up, x, y)
    return None


def pictures(v: View) -> str:
    """Return the map tiles under everything."""
    mid_x, mid_y = world(v.lat, v.lon, v.zoom)
    left, top = mid_x - v.width / 2, mid_y - v.height / 2
    most = 2**v.zoom - 1
    out = []
    for x in range(int(left // TILE), int((left + v.width) // TILE) + 1):
        for y in range(int(top // TILE), int((top + v.height) // TILE) + 1):
            if 0 <= x <= most and 0 <= y <= most:
                out.append(
                    f'<image x="{x * TILE - left:.1f}" y="{y * TILE - top:.1f}" '
                    f'width="{TILE}" height="{TILE}" '
                    f'href="operations/topo/{v.zoom}/{x}/{y}"/>'
                )
    return "".join(out)


class Labels:
    """Puts each name where it covers no other name and no dot."""

    def __init__(self, v: View, dots: list[Point], mules: list[Point]) -> None:
        """Keep these dots free, and the larger ones of the nodes."""
        self.v = v
        self.taken = [(x - 7, y - 7, x + 7, y + 7) for x, y in dots]
        self.taken += [(x - 15, y - 15, x + 15, y + 15) for x, y in mules]

    def put(
        self,
        at: Point,
        lines: list[str],
        color: str,
        gap: float = 11,
        reach: int = 56,
    ) -> str:
        """Write a name by its dot; beside it if there is room, else farther off.

        With no room within ``reach`` the dot stays without a name: it has one again
        as soon as someone zooms in.
        """
        wide = max(len(t) for t in lines) * CHAR_W
        tall = len(lines) * LINE_H
        x, y = at
        for more in range(0, reach + 1, 14):
            g = gap + more
            for left, top in (
                (x + g, y - tall / 2),
                (x - g - wide, y - tall / 2),
                (x - wide / 2, y - g - tall),
                (x - wide / 2, y + g),
                (x + g, y + g / 2),
                (x - g - wide, y + g / 2),
                (x + g, y - g / 2 - tall),
                (x - g - wide, y - g / 2 - tall),
            ):
                box = (left, top, left + wide, top + tall)
                if self._free(box):
                    self.taken.append(box)
                    lead = (
                        f'<path d="M{x:.0f} {y:.0f}L{left + wide / 2:.0f} '
                        f'{top + tall / 2:.0f}" stroke="{color}" stroke-width="1.5"/>'
                        if more
                        else ""
                    )
                    return lead + text(left, top, lines, color)
        return ""

    def _free(self, box: tuple[float, float, float, float]) -> bool:
        a, b, c, d = box
        if a < 2 or b < 2 or c > self.v.width - 2 or d > self.v.height - 2:
            return False
        return all(c <= p or a >= r or d <= q or b >= s for p, q, r, s in self.taken)


def text(left: float, top: float, lines: list[str], color: str) -> str:
    """Write lines of text with a light edge, to be read on any map."""
    return "".join(
        f'<text x="{left:.0f}" y="{top + LINE_H * (i + 0.8):.0f}" fill="{color}" '
        f'font-weight="{400 if i else 700}">{html.escape(t)}</text>'
        for i, t in enumerate(lines)
    )


def edge_arrow(
    v: View, place: Point, lines: list[str], labels: Labels, color: str = ORANGE
) -> str:
    """Point at someone off the map from its edge."""
    x, y = v.at(*place)
    cx, cy = v.width / 2, v.height / 2
    dx, dy = x - cx, y - cy
    near = min(
        (cx - 14) / abs(dx) if dx else math.inf,
        (cy - 14) / abs(dy) if dy else math.inf,
    )
    ax, ay = cx + dx * near, cy + dy * near
    turn = math.degrees(math.atan2(dy, dx))
    return (
        f'<path transform="translate({ax:.0f} {ay:.0f}) rotate({turn:.0f})" '
        f'd="M10 0L-7 -8V8z" fill="{color}" stroke="{HALO}" stroke-width="2"/>'
        + labels.put((ax, ay), lines, color, gap=13)
    )


def scale_bar(v: View) -> str:
    """Return a bar of a round length."""
    metre = TILE * 2**v.zoom / (40_075_017 * math.cos(math.radians(v.lat)))
    want = v.width / 4 / metre
    ten = 10 ** math.floor(math.log10(want))
    length = max(n * ten for n in (1, 2, 5) if n * ten <= want)
    name = f"{length / 1000:g} km" if length >= 1000 else f"{length:g} m"
    x, y = 12, v.height - 12
    return (
        f'<path d="M{x} {y - 5}v5h{length * metre:.0f}v-5" fill="none" '
        f'stroke="{INK}" stroke-width="2.5"/>' + text(x + 4, y - 20, [name], INK)
    )


def distance(m: float) -> str:
    """Write a distance."""
    return f"{m / 1000:.1f} km" if m >= 1000 else f"{round(m, -1):.0f} m"


def groups(
    v: View, people: list[dict[str, Any]], mules: list[Point]
) -> list[tuple[Point, list[dict[str, Any]]]]:
    """Put people who would cover each other together; quiet ones stay apart."""
    found: list[tuple[Point, list[dict[str, Any]], bool]] = []
    for p in people:
        x, y = v.at(*p["point"])
        # Beside a node, not on it: a node is where its strongest phone is.
        if any(math.dist((x, y), m) < 16 for m in mules):
            x += 24
        for i, (at, who, silent) in enumerate(found):
            if silent == p["quiet"] and math.dist(at, (x, y)) < TOGETHER:
                found[i] = (at, [*who, p], silent)
                break
        else:
            found.append(((x, y), [p], p["quiet"]))
    return [(at, who) for at, who, _silent in found]


def link_lines(
    v: View, mules: list[dict[str, Any]], links: list[dict[str, Any]], old: bool
) -> tuple[str, list[tuple[Point, str, str]]]:
    """Return the line between each two nodes: its best link that works."""
    places = {m["name"]: v.at(*m["point"]) for m in mules if m["point"]}
    drawn, names = "", []
    for pair in dict.fromkeys((x["a"], x["b"]) for x in links):
        if pair[0] not in places or pair[1] not in places:
            continue
        found = {x["kind"]: x["state"] for x in links if (x["a"], x["b"]) == pair}
        ok = [k for k in ("cable", "wifi", "halow", "lora") if found.get(k) == "ok"]
        if set(found.values()) <= {"none"}:
            continue  # no direct link, and none expected
        lost = bool({"lost", "one-way"} & set(found.values()))
        if old:
            color, dash, name = "#5b6b63", "3 8", "unknown"
        elif ok:
            dash = {"cable": "", "wifi": "", "halow": "13 7", "lora": "2 9"}[ok[0]]
            name = words.RADIOS[ok[0]] + (" only" if len(ok) == 1 and lost else "")
            color = GREEN if ok[0] != "lora" else ORANGE
        else:
            color, dash = ORANGE, "2 10"
            one_way = "one-way" in found.values()
            name = "one way only" if one_way else "lost" if lost else "unknown"
        (x1, y1), (x2, y2) = places[pair[0]], places[pair[1]]
        line = f'd="M{x1:.0f} {y1:.0f}L{x2:.0f} {y2:.0f}" stroke-linecap="round"'
        drawn += (
            f'<path {line} stroke="{HALO}" stroke-width="8" opacity=".8"/>'
            f'<path {line} stroke="{color}" stroke-width="4" '
            f'stroke-dasharray="{dash}"/>'
        )
        names.append((((x1 + x2) / 2, (y1 + y2) / 2), name, color))
    return drawn, names


def draw(s: dict[str, Any], width: int, height: int, asked: View | None = None) -> str:
    """Return the map as SVG, or "" when nothing has a place.

    ``s`` is an aged summary (ftx_operations_words.aged). ``asked`` is the view
    someone chose by hand; without one it fits itself.
    """
    old = words.stale(s)
    silent = {p["uid"] for p in words.quiet(s)}
    alerts = []
    for e in words.emergencies(s)[0]:
        place, age = words.emergency_place(e, s["people"])
        if place:
            alerts.append({**e, "point": place, "point_age": age})
    raised = {words.who(e, s["people"]) for e in alerts}
    people = [
        {**p, "quiet": p["uid"] in silent}
        for p in s["people"]
        if p["point"]
        and p["uid"] not in raised
        and not p["blocked"]
        and (p["age"] or 0) <= words.GONE_S
    ]
    mules = [m for m in s["mules"] if m["point"]]
    fixed = [(x["point"][0], x["point"][1]) for x in (*mules, *alerts)]
    if not fixed and not people:
        return ""
    out = set() if asked else far_away(fixed, people, width, height)
    near = [p for p in people if p["uid"] not in out]
    v = asked or fit(
        [*fixed, *((p["point"][0], p["point"][1]) for p in near)], width, height
    )
    spots = [v.at(*m["point"]) for m in mules]
    crowd = [g for g in groups(v, near, spots) if v.holds(g[0], -4)]
    sos = [(v.at(*a["point"]), a) for a in alerts]
    labels = Labels(v, [*(at for at, _ in crowd), *(at for at, _ in sos)], spots)
    lines, link_names = link_lines(v, mules, s["links"], old)
    dots, names, red = "", "", ""
    # Names are placed in order of importance: the first find room most easily.
    for (x, y), a in sos:
        label = [a["callsign"] or "Unknown sender", "emergency"]
        if v.holds((x, y)):
            tip = (x, y)
            if any(math.dist(tip, m) < 27 for m in spots):
                # Above the node, so that both can be read, with a line to its place.
                y = y - 36 if y > 60 else y + 36
                red += (
                    f'<path d="M{x:.0f} {y:.0f}L{tip[0]:.0f} {tip[1]:.0f}" '
                    f'stroke="{RED}" stroke-width="3"/>'
                )
            labels.taken.append((x - 15, y - 15, x + 15, y + 15))
            red += (
                f'<path d="M{x:.0f} {y - 14:.0f}l14 14l-14 14l-14 -14z" fill="{RED}" '
                f'stroke="{HALO}" stroke-width="3"/><path d="M{x:.0f} {y - 7:.0f}v8m0 '
                f'4v.5" stroke="{HALO}" stroke-width="3" stroke-linecap="round"/>'
            )
            red += labels.put((x, y), label, RED, gap=19)
        else:
            far = distance(metres((v.lat, v.lon), a["point"]))
            red += edge_arrow(v, a["point"], [*label, far], labels, RED)
    for (x, y), m in zip(spots, mules, strict=True):
        number = m["name"].rsplit("-", 1)[-1][:2]
        color = GREEN if m["here"] and not old else ORANGE
        dots += (
            f'<circle cx="{x:.0f}" cy="{y:.0f}" r="13" fill="{HALO}" stroke="{color}" '
            f'stroke-width="4"/><text class="in" x="{x:.0f}" y="{y + 5:.0f}" '
            f'fill="{INK}" text-anchor="middle" font-weight="700">'
            f"{html.escape(number)}</text>"
        )
        label = [m["name"], *(["set by hand"] if m["how"] == "hand" else [])]
        names += labels.put((x, y), label, color, gap=17)
    for (x, y), who in sorted(crowd, key=lambda g: not g[1][0]["quiet"]):
        first, rest = who[0], len(who) - 1
        color = ORANGE if first["quiet"] else INK
        fill = HALO if first["quiet"] else INK
        label = [first["callsign"][:14] + (f" +{rest}" if rest else "")]
        oldest = max(p["point_age"] or 0 for p in who)
        if oldest > OLD_S:
            label.append(words.ago(oldest))
        dots += (
            f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{8 if rest else 6}" fill="{fill}" '
            f'stroke="{color if fill == HALO else HALO}" stroke-width="2.5"/>'
        )
        reach = 56 if first["quiet"] else 14
        names += labels.put((x, y), label, color, reach=reach)
    for p in sorted(people, key=lambda p: not p["quiet"]):
        if p["uid"] in out:
            far = distance(metres((v.lat, v.lon), p["point"]))
            lines_ = [p["callsign"][:14], f"{far}, {words.ago(p['point_age'])}"]
            names += edge_arrow(v, p["point"], lines_, labels)
    for at, name, color in link_names:
        names += labels.put(at, [name], color, gap=8)
    return (
        f'<svg id="opsmap" viewBox="0 0 {v.width} {v.height}" role="img" '
        f'aria-label="Map of the mules and people" data-z="{v.zoom}" '
        f'data-lat="{v.lat:.6f}" data-lon="{v.lon:.6f}">'
        f'<g class="live"><rect width="100%" height="100%" fill="#e2eae5"/>'
        f'{pictures(v)}<g fill="none">{lines}</g>{dots}<g class="names">{names}'
        f'{scale_bar(v)}</g></g><g class="names">{red}</g>'
        "</svg>"
    )


def asked_view(query: dict[str, list[str]]) -> tuple[int, int, View | None]:
    """Read the size and, if given, the view a browser asks for; bad values are not."""

    def number(key: str) -> float | None:
        try:
            value = float(query[key][0])
        except (KeyError, IndexError, ValueError):
            return None
        return value if math.isfinite(value) else None

    def size(key: str, usual: int) -> int:
        value = number(key)
        return int(min(max(value, SIZES[0]), SIZES[1])) if value else usual

    width, height = size("w", 360), size("h", 340)
    zoom, lat, lon = number("z"), number("lat"), number("lon")
    if zoom is None or lat is None or lon is None:
        return width, height, None
    if not (WIDEST <= zoom <= CLOSEST and abs(lat) <= 85 and abs(lon) <= 180):
        return width, height, None
    return width, height, View(lat, lon, int(zoom), width, height)
