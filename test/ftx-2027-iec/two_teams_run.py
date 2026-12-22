#!/usr/bin/env python3
"""Two teams walk to a node; compare every phone's map with where people really were.

The Program Owner asked on 2026-12-21 for a test that tracks "two teams moving to
a point (with the mule as a point itself)". Synthetic phones join with the
exercise code, Blue from the east and Red from the west, and report a position
every few seconds until they meet. One person joins late and one loses the
connection for a while. With --far, Red connects through a relay on another node
(``live_picture_run.py relay 10.77.0.2 18089 10.77.0.1 8089 400``), so its
positions cross the link between the nodes.

Run it on a computer on the exercise Wi-Fi whose clock is right, not on a node:
the phones are named like real ones so that the TAK host counts them
(TEST_DEVICES in fml-lora-gw.py). Sharing one address, they are one phone to the
node's radio, so the node is shown at whichever of them connected last.

Positions are in the sea near 0, 0; all accounts are deleted.

    two_teams_run.py --password-file FILE [--far 10.77.0.2] [--out result.json]
"""

from __future__ import annotations

import argparse
import contextlib
import itertools
import json
import math
import secrets
import socket
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import live_picture_run as live
import onboarding_run as onboarding

METRES = 111_320.0  # in a degree, at the equator
MEET = (0.02, 0.02)
MEET_RADIUS_M = 10
#: ftx_where.py measures every 30 s and the gateway shows the nodes every 30 s.
NODE_LAG_S = 75
JOIN_LATE, DROP_OUT, COME_BACK = 0.4, 0.5, 0.7  # of the walk
NODE_UID = "fml-mule-"
BESIDE_M = 5  # a node is drawn this far east of its phone (fml-lora-gw.py)


@dataclass(frozen=True)
class Seen:
    """One marker as a phone received it."""

    when: float
    uid: str
    lat: float
    lon: float
    name: str
    team: str
    remarks: str


def apart(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Return the metres between two points near the equator."""
    return math.hypot((a[0] - b[0]) * METRES, (a[1] - b[1]) * METRES)


class Walker(live.Phone):
    """A person on a team who walks in a straight line."""

    def ready(
        self,
        team: str,
        start: tuple[float, float],
        end: tuple[float, float],
        via: tuple[str, int] | None,
    ) -> None:
        """Set where this person starts and stops, and the way to the host."""
        self.team, self.start, self.end, self.via = team, start, end, via
        self.track: list[tuple[float, float, float]] = []
        self.seen: list[Seen] = []
        self.online: list[list[float]] = []

    def connect_tak(self) -> None:
        """Connect and start listening."""
        raw = socket.create_connection(self.via or (self.host, self.port), timeout=8)
        self.link = self.context.wrap_socket(raw, server_hostname=self.host)
        self.link.settimeout(None)
        self.online.append([time.monotonic(), math.inf])
        threading.Thread(target=self._hear, args=(self.link,), daemon=True).start()

    def drop(self) -> None:
        """Lose the connection."""
        self.leave()
        if self.online:
            self.online[-1][1] = min(self.online[-1][1], time.monotonic())

    def _hear(self, link: socket.socket) -> None:
        text = b""
        with contextlib.suppress(OSError):
            while part := link.recv(65536):
                now = time.monotonic()
                *whole, text = (text + part).split(b"</event>")
                for one in whole:
                    with contextlib.suppress(ET.ParseError, ValueError):
                        start = one.index(b"<event")
                        event = ET.fromstring(one[start:] + b"</event>")  # noqa: S314
                        self._note(event, now)

    def _note(self, event: ET.Element, now: float) -> None:
        point, contact = event.find("point"), event.find("detail/contact")
        if point is None or contact is None:
            return
        group = event.find("detail/__group")
        self.seen.append(
            Seen(
                now,
                event.get("uid", ""),
                float(point.get("lat", "nan")),
                float(point.get("lon", "nan")),
                contact.get("callsign", ""),
                group.get("name", "") if group is not None else "",
                event.findtext("detail/remarks") or "",
            )
        )

    def step(self, part: float) -> None:
        """Report the position this far along the walk."""
        assert self.link is not None
        lat, lon = (
            round(a + (b - a) * part, 7)
            for a, b in zip(self.start, self.end, strict=True)
        )
        inner = (
            f'<contact callsign="{self.callsign}" endpoint="*:-1:stcp"/>'
            '<takv platform="iTAK" device="iPhone" os="1" version="1"/>'
            f'<__group name="{self.team}" role="Team Member"/>'
        )
        now = time.monotonic()
        self.link.sendall(live.detail("a-f-G-U-C", self.uid, lat, lon, inner))
        self.track.append((now, lat, lon))

    def should_hear(self, when: float) -> bool:
        """Whether this phone was connected around then, long enough to be told."""
        return any(a + 1 < when and when + live.WAIT_S < b for a, b in self.online)


def line_up(people: list[Walker], far: tuple[str, int] | None) -> None:
    """Put Blue in the east and Red in the west, about 800 m out."""
    each = len(people) // 2
    for n, person in enumerate(people):
        red, place = n >= each, n % each
        side, turn = (-1 if red else 1), 2 * math.pi * n / len(people)
        start = (
            MEET[0] + (500 - 25 * place) / METRES,
            MEET[1] + side * (600 + 20 * place) / METRES,
        )
        end = (
            MEET[0] + MEET_RADIUS_M * math.cos(turn) / METRES,
            MEET[1] + MEET_RADIUS_M * math.sin(turn) / METRES,
        )
        person.ready("Red" if red else "Blue", start, end, far if red else None)


def walk(people: list[Walker], seconds: float, every: float) -> tuple[float, float]:
    """Walk everyone in; return when the late one joined and the lost one returned."""
    late, lost = people[len(people) // 2 - 1], people[-1]
    for person in people:
        if person is not late:
            person.connect_tak()
    joined = back = 0.0
    begin, steps = time.monotonic(), int(seconds / every)
    for n in range(steps + 2):
        part = min(1.0, n / steps)
        if part >= JOIN_LATE and not joined:
            late.connect_tak()
            joined = time.monotonic()
        if DROP_OUT <= part < COME_BACK and lost.link:
            lost.drop()
        if part >= COME_BACK and not lost.link:
            lost.connect_tak()
            back = time.monotonic()
        for person in people:
            if person.link:
                person.step(part)
        time.sleep(max(0.0, begin + (n + 1) * every - time.monotonic()))
    time.sleep(live.WAIT_S)
    return joined, back


def check_movement(report: onboarding.Report, people: list[Walker]) -> None:
    """Compare each phone's picture with the true tracks."""
    lags: list[float] = []
    missing = wrong = backwards = colour = 0
    for reader in people:
        for walker in people:
            if walker is reader:
                continue
            shown: dict[tuple[float, float], float] = {}
            for s in reader.seen:
                if s.uid == walker.uid:
                    shown.setdefault((s.lat, s.lon), s.when)
                    colour += s.team != walker.team
            truth = {(lat, lon) for _, lat, lon in walker.track}
            wrong += len(shown.keys() - truth)
            for when, lat, lon in walker.track:
                if reader.should_hear(when):
                    if (lat, lon) in shown:
                        lags.append(max(0.0, shown[lat, lon] - when))
                    else:
                        missing += 1
            left = [apart(p, walker.end) for p in sorted(shown, key=lambda p: shown[p])]
            backwards += sum(b > a + 0.5 for a, b in itertools.pairwise(left))
    lags.sort()
    slowest = lags[-1] if lags else math.inf
    half = lags[len(lags) // 2] if lags else math.inf
    report.add(
        "every position reaches every connected phone",
        bool(lags) and not missing,
        f"{len(lags)} shown, {missing} missing",
    )
    report.add(
        f"each within {live.WAIT_S:.0f} s",
        slowest <= live.WAIT_S,
        f"half within {half:.1f} s, slowest {slowest:.1f} s",
    )
    report.add("nobody is shown where they were not", not wrong, f"{wrong} wrong")
    report.add("nobody goes backwards on the map", not backwards, f"{backwards} times")
    report.add("everyone's team colour is right", not colour, f"{colour} wrong")


def check_arrivals(
    report: onboarding.Report, people: list[Walker], joined: float, back: float
) -> None:
    """Check the late phone, the one that came back, and the end."""
    late, lost = people[len(people) // 2 - 1], people[-1]
    for step, reader, since in (
        ("a late joiner sees both teams", late, joined),
        ("a phone that dropped out sees both teams again", lost, back),
    ):
        took = max(
            min((s.when for s in reader.seen if s.uid == w.uid and s.when > since),
                default=math.inf) - since
            for w in people
            if w is not reader
        )  # fmt: skip
        report.add(step, took <= live.WAIT_S, f"{took:.1f} s")
    ends = [
        apart(next(((s.lat, s.lon) for s in reversed(reader.seen) if s.uid == w.uid),
                   (9.0, 9.0)), MEET)
        for reader in people
        for w in people
        if w is not reader
    ]  # fmt: skip
    report.add(
        "at the end every phone shows both teams together",
        max(ends) < MEET_RADIUS_M + 5,
        f"furthest {max(ends):.0f} m from the point",
    )


def check_nodes(report: onboarding.Report, people: list[Walker], joined: float) -> None:
    """Check that the nodes show themselves where their strongest phone was."""
    names, off = {p.callsign: p for p in people}, []
    for reader in people:
        for s in reader.seen:
            if not s.uid.startswith(NODE_UID) or not s.remarks.startswith("At "):
                continue
            who = names.get(s.remarks[3:].split(",")[0])
            off.append(
                min((apart((lat, lon), (s.lat, s.lon - BESIDE_M / METRES))
                     for when, lat, lon in (who.track if who else [])
                     if s.when - NODE_LAG_S < when <= s.when), default=math.inf)
            )  # fmt: skip
    count = sum(any(s.uid.startswith(NODE_UID) for s in p.seen) for p in people)
    report.add(
        "every phone shows the node", count == len(people), f"{count} of {len(people)}"
    )
    report.add(
        "the node is drawn beside its strongest phone",
        bool(off) and max(off) < 1,
        f"{len(off)} markers, at most {max(off, default=math.inf):.1f} m from there",
    )
    late = people[len(people) // 2 - 1]
    first = min((s.when for s in late.seen if s.uid.startswith(NODE_UID)),
                default=math.inf) - joined  # fmt: skip
    report.add("a late joiner sees the node", first < 45, f"{first:.0f} s")


def run(a: argparse.Namespace) -> int:
    """Make the accounts, walk, compare and clean up."""
    password = a.password_file.read_text().strip().partition("=")[2].strip("'\"")
    base, report = f"https://ots.{a.domain}", onboarding.Report()
    prefix = f"run_{secrets.token_hex(3)}_"
    before = onboarding.shown_code(onboarding.admin_page(base, password)[2])
    code = before or onboarding.set_joining(base, password, True)
    people: list[Walker] = []
    try:
        link = onboarding.join_link(f"http://go.{a.domain}/", base)
        with tempfile.TemporaryDirectory() as folder:

            def join(name: str) -> Walker:
                # Each taps Join twice, all from this computer's address, and the
                # sign-up page allows an address 15 (ftx_join.ATTEMPTS).
                _, file = onboarding.join_with_code(base, link, prefix + name, code)
                return Walker(file, Path(folder), prefix + name)

            names = [f"{t}{n}" for t in ("blue", "red") for n in range(1, a.each + 1)]
            with ThreadPoolExecutor(4) as pool:
                people = list(pool.map(join, names))
            line_up(people, (a.far, a.far_port) if a.far else None)
            joined, back = walk(people, a.seconds, a.every)
        check_movement(report, people)
        check_arrivals(report, people, joined, back)
        check_nodes(report, people, joined)
    finally:
        for person in people:
            person.leave()
        if not before:
            onboarding.set_joining(base, password, False)
        onboarding.clean_up(base, password, prefix)
    if a.out:
        a.out.write_text(json.dumps(report.rows, indent=2) + "\n")
    bad = [r for r in report.rows if not r["ok"]]
    print(f"{len(report.rows) - len(bad)} passed, {len(bad)} failed")
    return 1 if bad else 0


def main() -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--domain", default="ftx.lan")
    p.add_argument(
        "--each",
        type=int,
        default=3,
        help="people on each team, 3 at most within 10 minutes",
    )
    p.add_argument("--seconds", type=float, default=150, help="how long they walk")
    p.add_argument("--every", type=float, default=5, help="seconds between positions")
    p.add_argument("--far", help="address of the relay on another node")
    p.add_argument("--far-port", type=int, default=18089)
    p.add_argument("--password-file", type=Path, required=True)
    p.add_argument("--out", type=Path)
    return run(p.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
