#!/usr/bin/env python3
"""Range walk: record how strongly our own radio is heard, then estimate a place.

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``), O-26 and B-52. One radio
stays put. Someone carries another of ours, with GPS on, around it. Each position
the walker's radio sends says where it was, and the radio that stays says how
strongly it was heard. From many of those, ``estimate`` works out where the radio
that stayed is, and ``--true-place`` says how far off that was.

It records only the radios named with ``--radio``, and never what they say. It
sends nothing and changes no setting. The file holds real places: keep it out of
the repository.

Use a radio the LoRa gateway is not using: one program can hold a radio's port.

Usage:
  range_log.py record --dev /dev/ttyACM0 --radio '!1234abcd' --out walk.jsonl
  range_log.py estimate walk.jsonl --true-place LAT,LON
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

#: A place at full precision. Fewer bits are rounded, often by kilometers.
FULL_PRECISION = 32
M_PER_DEG = 111_320.0
#: Readings this close together are one place, so a pause does not outvote the walk.
PLACE_M = 10.0
#: Fewer places than this cannot tell a near radio from a loud one.
MIN_PLACES = 10
#: Closer than this the distance is not worth more, GPS being off by as much.
NEAREST_M = 5.0
#: Loss exponents tried: 2 is open air, and woods or buildings are higher.
EXPONENTS = (1.5, 5.0)
#: Signal strength scatters by at least about this much outdoors. Assumed: the
#: walk is what measures it.
SCATTER_DB = 6.0
#: The share of the likelihood the area holds.
AREA_SHARE = 0.9
GRID = 81
#: The grid goes this far past the walk on each side, as a share of its size.
MARGIN = 1.0
SMALLEST_SPAN_M = 100.0

Place = tuple[float, float]


class TooFewPlacesError(ValueError):
    """The walk has too few different places to work anything out."""


@dataclass(frozen=True)
class Estimate:
    """Where the radio seems to be, and the area it is likely inside."""

    lat: float
    lon: float
    radius_m: float
    places: int
    scatter_db: float


def reading(packet: dict[str, Any], radios: Collection[str]) -> dict[str, Any] | None:
    """Return what to record of a packet, or None if it says nothing usable."""
    if packet.get("fromId") not in radios:
        return None
    # The library leaves out a field that is 0. Without hopStart nobody can say
    # whether the packet was relayed, and a relayed one has the relay's strength.
    start = packet.get("hopStart", 0)
    if not start or packet.get("hopLimit", 0) != start:
        return None
    decoded = packet.get("decoded") or {}
    place = decoded.get("position") or {}
    if decoded.get("portnum") != "POSITION_APP" or "rxRssi" not in packet:
        return None
    if place.get("precisionBits") != FULL_PRECISION:
        return None
    if "latitude" not in place or "longitude" not in place:
        return None
    return {
        "time": packet.get("rxTime") or int(time.time()),
        "radio": packet["fromId"],
        "lat": place["latitude"],
        "lon": place["longitude"],
        "rssi": packet["rxRssi"],
        "snr": packet.get("rxSnr", 0.0),
    }


def strength(record: dict[str, Any]) -> float:
    """Return the signal's own level: below the noise, RSSI is mostly the noise."""
    return float(record["rssi"]) + min(0.0, float(record["snr"]))


def distance_m(a: Place, b: Place) -> float:
    """Return the distance on flat ground, good to a few kilometers."""
    north = (a[0] - b[0]) * M_PER_DEG
    east = (a[1] - b[1]) * M_PER_DEG * math.cos(math.radians(a[0]))
    return math.hypot(north, east)


def by_place(records: Sequence[dict[str, Any]]) -> list[tuple[float, float, float]]:
    """Return (meters north, meters east, mean strength) for each place walked."""
    lat0, lon0 = records[0]["lat"], records[0]["lon"]
    east_per_deg = M_PER_DEG * math.cos(math.radians(lat0))
    cells: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    for x in records:
        n, e = (x["lat"] - lat0) * M_PER_DEG, (x["lon"] - lon0) * east_per_deg
        key = (round(n / PLACE_M), round(e / PLACE_M))
        cells.setdefault(key, []).append((n, e, strength(x)))
    return [
        (
            sum(v[0] for v in vs) / len(vs),
            sum(v[1] for v in vs) / len(vs),
            sum(v[2] for v in vs) / len(vs),
        )
        for vs in cells.values()
    ]


def misfit(spots: Sequence[tuple[float, float, float]], n: float, e: float) -> float:
    """Return the squared error if the radio were here, at its best power and loss."""
    xs = [
        -10 * math.log10(max(NEAREST_M, math.hypot(a - n, b - e))) for a, b, _ in spots
    ]
    ys = [s for _, _, s in spots]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    k = min(max(sxy / sxx if sxx else EXPONENTS[0], EXPONENTS[0]), EXPONENTS[1])
    return sum((y - my - k * (x - mx)) ** 2 for x, y in zip(xs, ys, strict=True))


def axis(values: Sequence[float]) -> list[float]:
    """Return the grid's steps along one side, past the walk at both ends."""
    low, high = min(values), max(values)
    pad = MARGIN * max(high - low, SMALLEST_SPAN_M)
    step = (high - low + 2 * pad) / (GRID - 1)
    return [low - pad + i * step for i in range(GRID)]


def estimate(records: Sequence[dict[str, Any]]) -> Estimate:
    """Work out where the radio that stayed put is likely to be."""
    spots = by_place(records) if records else []
    if len(spots) < MIN_PLACES:
        msg = f"{len(spots)} different places; it takes {MIN_PLACES}"
        raise TooFewPlacesError(msg)
    cells = [
        (misfit(spots, n, e), n, e)
        for n in axis([s[0] for s in spots])
        for e in axis([s[1] for s in spots])
    ]
    best, n0, e0 = min(cells)
    # Place (2), power and loss are fitted, so four readings are spent on them.
    scatter = math.sqrt(best / (len(spots) - 4))
    var = max(SCATTER_DB, scatter) ** 2
    weights = [(math.exp((best - m) / (2 * var)), n, e) for m, n, e in cells]
    total = sum(w for w, _, _ in weights)
    held, radius = 0.0, 0.0
    for d, w in sorted((math.hypot(n - n0, e - e0), w) for w, n, e in weights):
        held, radius = held + w, d
        if held >= AREA_SHARE * total:
            break
    lat0, lon0 = records[0]["lat"], records[0]["lon"]
    return Estimate(
        lat=lat0 + n0 / M_PER_DEG,
        lon=lon0 + e0 / (M_PER_DEG * math.cos(math.radians(lat0))),
        radius_m=radius,
        places=len(spots),
        scatter_db=scatter,
    )


def record(dev: str, radios: Collection[str], out: Path) -> int:
    """Append each usable reading to the file until interrupted."""
    from meshtastic.serial_interface import SerialInterface
    from pubsub import pub

    with out.open("a", encoding="utf-8") as f:

        def heard(packet: dict[str, Any], interface: Any) -> None:  # noqa: ANN401
            x = reading(packet, radios)
            if x is None:
                return
            f.write(json.dumps(x) + "\n")
            f.flush()
            print(f"{x['radio']} RSSI {x['rssi']} SNR {x['snr']}", flush=True)

        pub.subscribe(heard, "meshtastic.receive")
        iface = SerialInterface(dev)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return 0
        finally:
            iface.close()


def place(text: str) -> Place:
    """Read LAT,LON."""
    lat, lon = (float(v) for v in text.split(","))
    return lat, lon


def report(path: Path, true_place: Place | None) -> int:
    """Print the estimate, and how far off it is when the true place is known."""
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        e = estimate([json.loads(x) for x in lines if x.strip()])
    except TooFewPlacesError as err:
        print(f"not enough places: {err}", file=sys.stderr)
        return 1
    said: dict[str, Any] = asdict(e)
    if true_place is not None:
        off = distance_m((e.lat, e.lon), true_place)
        said = {**said, "off_by_m": round(off, 1), "inside_area": off <= e.radius_m}
    print(json.dumps(said, indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run one of the two commands."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    rec = sub.add_parser("record", help="write down each position heard directly")
    rec.add_argument("--dev", required=True)
    rec.add_argument(
        "--radio", required=True, action="append", help="one of our own, as !1234abcd"
    )
    rec.add_argument("--out", required=True, type=Path)
    est = sub.add_parser("estimate", help="work out where the radio that stayed is")
    est.add_argument("file", type=Path)
    est.add_argument("--true-place", type=place, help="LAT,LON of where it really was")
    a = p.parse_args(argv)
    if a.command == "record":
        return record(a.dev, set(a.radio), a.out)
    return report(a.file, a.true_place)


if __name__ == "__main__":
    sys.exit(main())
