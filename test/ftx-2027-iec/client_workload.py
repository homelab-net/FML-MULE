"""Characterize native synthetic EUD fan-out on a disposable FTX lab.

Reuses the existing smoke client primitives; no new runtime services.
"""

from __future__ import annotations

import argparse
import json
import math
import resource
import secrets
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path

import lab_smoke as smoke


def summarize(received: list[ET.Element], expected: set[str]) -> dict[str, int]:
    """Count unique expected chat deliveries and duplicates, excluding other traffic."""
    counts: Counter[str] = Counter()
    for event in received:
        if event.get("type") != "b-t-f":
            continue
        chat = event.find("detail/__chat")
        message = chat.get("messageId") if chat is not None else None
        if message is not None and message in expected:
            counts[message] += 1
    return {
        "expected": len(expected),
        "delivered": len(counts),
        "missing": len(expected - counts.keys()),
        "duplicates": sum(count - 1 for count in counts.values()),
    }


def positions(received: list[ET.Element], peers: set[str], latitude: float) -> int:
    """Count each peer once, ignoring warmup and previous round positions."""
    seen = set()
    for event in received:
        point = event.find("point")
        uid = event.get("uid")
        if (
            event.get("type") == "a-f-G-U-C"
            and uid in peers
            and point is not None
            and float(point.get("lat", "nan")) == latitude
            and float(point.get("lon", "nan")) == 0
        ):
            seen.add(uid)
    return len(seen)


def main(argv: list[str]) -> int:
    """Run a parameterized native-client workload and save aggregate results."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--secrets", type=Path, required=True)
    parser.add_argument("--host", required=True)
    parser.add_argument("--maps-host")
    parser.add_argument("--admin-api", default="http://127.0.0.1:8081")
    parser.add_argument("--clients", type=int, required=True)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--window-seconds", type=float, default=10)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if (
        args.clients < 2
        or args.rounds < 1
        or not math.isfinite(args.window_seconds)
        or args.window_seconds <= 0
    ):
        parser.error("need two or more clients, one or more rounds and a finite window")
    args.out.unlink(missing_ok=True)
    results = smoke.Results()
    api = smoke.ots_bootstrap.Api(args.admin_api)
    password = smoke.ots_bootstrap.read_secret(args.secrets, "OTS_ADMIN_PASSWORD")
    if not api.login("administrator", password):
        results.add("administrator login", False)
        return 1
    run = secrets.token_hex(4)
    roles = tuple(f"load{i}" for i in range(args.clients))
    report = []
    with (
        tempfile.TemporaryDirectory(prefix="ftx-load-") as directory,
        ExitStack() as stack,
    ):
        creds = smoke.enroll_clients(
            api, args.host, roles, run, Path(directory), results
        )
        if len(creds) != args.clients:
            return 1
        streams = {
            role: stack.enter_context(smoke.cot_connect(args.host, *creds[role]))
            for role in roles
        }
        readers = {role: smoke.EventReader(streams[role]) for role in roles}
        uids = {role: str(uuid.uuid4()) for role in roles}
        callsigns = {role: f"LOAD-{role}-{run}" for role in roles}
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=args.clients))
        # Announce synthetic identities before sending measured chat rounds.
        for role in roles:
            streams[role].sendall(smoke.sa(uids[role], callsigns[role], 0.0, 0.0))
        warmup = [
            pool.submit(reader.read, args.window_seconds) for reader in readers.values()
        ]
        for future in warmup:
            future.result()

        for index in range(args.rounds):
            started = time.monotonic()
            cpu = time.process_time()
            latitude = round((index + 1) / (args.rounds + 1), 7)
            ids = {role: str(uuid.uuid4()) for role in roles}
            for role in roles:
                streams[role].sendall(
                    smoke.sa(uids[role], callsigns[role], latitude, 0.0)
                )
                streams[role].sendall(
                    smoke.geochat(
                        uids[role], callsigns[role], "synthetic load", ids[role]
                    )
                )
            pending = {
                role: pool.submit(readers[role].read, args.window_seconds)
                for role in roles
            }
            maps = smoke.Results()
            for path in smoke.required_maps(smoke.MAPS, maps):
                smoke.tile_check(
                    args.maps_host or "maps." + args.host.removeprefix("ots."),
                    path.stem,
                    maps,
                )
            totals: Counter[str] = Counter()
            for role in roles:
                expected = set(ids.values()) - {ids[role]}
                events = pending[role].result()
                totals.update(summarize(events, expected))
                totals["positions"] += positions(
                    events, set(uids.values()) - {uids[role]}, latitude
                )
            row = dict(totals)
            row["closed_streams"] = sum(reader.closed for reader in readers.values())
            row["elapsed_seconds"] = round(time.monotonic() - started, 3)
            row["client_cpu_seconds"] = round(time.process_time() - cpu, 6)
            row["client_peak_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            row["maps_ok"] = maps.ok
            report.append(row)
            results.add(
                f"round {index + 1} positions and tiles",
                maps.ok and row["positions"] == row["expected"],
                f"clients={args.clients} expected={row['expected']} "
                f"positions={row['positions']} maps_ok={maps.ok}",
            )
            results.add(
                f"round {index + 1} chat fan-out",
                not (row["missing"] or row["duplicates"] or row["closed_streams"]),
                f"clients={args.clients} expected={row['expected']} "
                f"delivered={row['delivered']} missing={row['missing']} "
                f"duplicates={row['duplicates']} "
                f"closed_streams={row['closed_streams']}",
            )

    args.out.write_text(
        json.dumps(
            {
                "tier": "SIMULATED",
                "scenario": "native chat fan-out with position background traffic",
                "clients": args.clients,
                "rounds": args.rounds,
                "window_seconds": args.window_seconds,
                "results": report,
                "ok": results.ok,
            },
            indent=2,
        )
        + "\n"
    )
    return 0 if results.ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
