#!/usr/bin/env python3
"""List the places that matter in an area, for ftx-map-plan.py.

Reads a whole state's OpenStreetMap file on this computer, so the area of the
exercise is not sent to anyone. Needs the osmium package (pip install osmium).
The data is "(c) OpenStreetMap contributors", under the ODbL.

    ftx-map-places.py colorado-latest.osm.pbf --bbox W,S,E,N --out places.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

#: OpenStreetMap tag values and the planner's kind for each.
TAGS: dict[str, dict[str, str]] = {
    "place": {k: k for k in ("city", "town", "village", "suburb", "hamlet")},
    "amenity": {k: k for k in ("hospital", "fire_station", "police")},
    "aeroway": {
        "aerodrome": "aerodrome",
        "helipad": "helipad",
        "heliport": "helipad",
    },
    "emergency": {"landing_site": "landing_site"},
    "highway": {"trailhead": "trailhead"},
    "man_made": {"communications_tower": "communications_tower"},
    "power": {"substation": "substation"},
    "waterway": {"dam": "dam"},
}


def kind_of(tags: dict[str, str]) -> str | None:
    """Return the first kind this object counts as, or None."""
    for key, values in TAGS.items():
        if tags.get(key) in values:
            return values[tags[key]]
    return None


def read(source: Path, bbox: tuple[float, float, float, float]) -> list[dict]:
    """Every place in the area: a point, or the middle of an outline."""
    import osmium

    w, s, e, n = bbox
    out = []
    objects = (
        osmium.FileProcessor(str(source))
        .with_locations()
        .with_filter(osmium.filter.KeyFilter(*TAGS))
    )
    for o in objects:
        kind = kind_of({t.k: t.v for t in o.tags})
        if kind is None or not (o.is_node() or o.is_way()):
            continue
        spots = (
            [o.location]
            if o.is_node()
            else [x.location for x in o.nodes if x.location.valid()]
        )
        if not spots:
            continue
        lat = sum(p.lat for p in spots) / len(spots)
        lon = sum(p.lon for p in spots) / len(spots)
        if s <= lat <= n and w <= lon <= e:
            out.append({"kind": kind, "lat": round(lat, 6), "lon": round(lon, 6)})
    return out


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("source", type=Path)
    p.add_argument("--bbox", required=True, help="W,S,E,N")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    w, s, e, n = (float(v) for v in a.bbox.split(","))
    places = read(a.source, (w, s, e, n))
    a.out.write_text(json.dumps(places) + "\n")
    for kind, count in Counter(x["kind"] for x in places).most_common():
        print(f"{count:5d} {kind}")
    return 0 if places else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
