#!/usr/bin/env python3
"""Keep many people on the real nodes for hours, and count what goes missing.

Run it on a computer on the exercise Wi-Fi, not on a node: soak.py stops services
and is for a disposable lab. Synthetic phones report positions, take turns to
send a message, and connect again when they are cut off. With --far, one person
after another moves to a relay on the other node, and back the next time round
(``live_picture_run.py relay 10.77.0.2 18089 10.77.0.1 8089 SECONDS``).

    load_run.py --password-file FILE --people 20 --minutes 120 [--far 10.77.0.2]

The people are named ``load_...``. They are deleted at the end, also when the run
fails or is stopped. After a crash, the next run deletes them first, or use
--clean. All phones share this computer's one Wi-Fi connection, so this does not
show how many phones a node's Wi-Fi can hold. Positions are in the sea near 0, 0.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import math
import secrets
import signal
import socket
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import live_picture_run as live
import onboarding_run as onboarding

PREFIX = "load_"
#: How long a phone waits before it connects again.
RECONNECT_S = 5.0
#: A message must arrive within this. Phones cut or moved meanwhile are excused.
MESSAGE_S = 15.0
#: No phone may go longer than this without another's position.
GAP_S = 60.0


@dataclass
class Tally:
    """What was sent and heard, kept small enough for a night."""

    people: set[str]
    #: person -> when they connected. Missing while they are not connected.
    online: dict[str, float] = field(default_factory=dict)
    #: message -> (sender, time, who should get it).
    open: dict[str, tuple[str, float, set[str]]] = field(default_factory=dict)
    last: dict[tuple[str, str], float] = field(default_factory=dict)
    #: People who have heard anything since they connected.
    hearing: set[str] = field(default_factory=set)
    #: The longest anyone waited, once connected, for the first thing to arrive.
    slowest_start: float = 0.0
    longest: float = 0.0
    sent: int = 0
    due: int = 0
    delays: list[float] = field(default_factory=list)
    lost: list[tuple[str, str, float]] = field(default_factory=list)
    #: (person, time, whether the run did it on purpose).
    cuts: list[tuple[str, float, bool]] = field(default_factory=list)

    def connected(self, who: str, now: float) -> None:
        """Note a new connection. What was heard before it says nothing now."""
        self.online[who] = now
        self.hearing.discard(who)
        for pair in [p for p in self.last if who in p]:
            del self.last[pair]

    def hears(self, who: str, now: float) -> None:
        """Note that the server has begun to send to this phone."""
        if who in self.online and who not in self.hearing:
            self.hearing.add(who)
            self.slowest_start = max(self.slowest_start, now - self.online[who])

    def cut(self, who: str, now: float, meant: bool) -> None:
        """Note a lost connection and excuse what it would have missed."""
        if self.online.pop(who, None) is None:
            return
        self.cuts.append((who, now, meant))
        for _, _, missing in self.open.values():
            if who in missing:
                missing.discard(who)
                self.due -= 1

    def message(self, key: str, sender: str, now: float) -> None:
        """Note a message as it leaves."""
        # A phone is connected a little before the server knows it. That wait is
        # counted on its own, in slowest_start.
        should = (self.hearing & set(self.online)) - {sender}
        self.open[key] = (sender, now, should)
        self.sent += 1
        self.due += len(should)

    def heard(self, who: str, key: str, now: float) -> None:
        """Note a message that arrived."""
        self.hears(who, now)
        if key in self.open and who in self.open[key][2]:
            self.open[key][2].discard(who)
            self.delays.append(now - self.open[key][1])

    def seen(self, who: str, sender: str, now: float) -> None:
        """Note a position that arrived."""
        self.hears(who, now)
        self.longest = max(self.longest, now - self.last.get((who, sender), now))
        self.last[who, sender] = now

    def sweep(self, now: float) -> None:
        """Count messages that are too late, and gaps that are still open."""
        for key, (_, at, missing) in list(self.open.items()):
            if now - at > MESSAGE_S:
                self.lost += [(who, key, at) for who in missing]
                del self.open[key]
        for who, since in self.online.items():
            for sender, started in self.online.items():
                if who != sender:
                    begun = self.last.get((who, sender), max(since, started))
                    self.longest = max(self.longest, now - begun)

    def result(self) -> dict[str, Any]:
        """Return the figures and whether they pass."""
        delays = sorted(self.delays)
        unmeant = [(who, round(at)) for who, at, meant in self.cuts if not meant]
        return {
            "people": len(self.people),
            "messages_sent": self.sent,
            "deliveries_due": self.due,
            "deliveries_lost": len(self.lost),
            "lost_first": [(w, k, round(at)) for w, k, at in self.lost[:10]],
            "delivery_s_95": round(delays[len(delays) * 95 // 100], 2)
            if delays
            else None,
            "longest_gap_s": round(self.longest, 1),
            "slowest_start_s": round(self.slowest_start, 1),
            "moves": sum(meant for _, _, meant in self.cuts),
            "cut_off": len(unmeant),
            "cut_off_first": unmeant[:10],
            "ok": bool(delays)
            and not self.lost
            and not unmeant
            and self.longest <= GAP_S,
        }


class Run:
    """The clock, the tally and the end of one run, shared by its people."""

    def __init__(self, names: list[str], every: float) -> None:
        """Start the clock."""
        self.began = time.monotonic()
        self.every = every
        self.tally = Tally(set(names))
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.who: dict[str, str] = {}

    def clock(self) -> float:
        """Seconds since the start."""
        return time.monotonic() - self.began


class Person(live.Phone):
    """One synthetic phone that stays connected until the run ends."""

    def ready(self, run: Run, number: int) -> None:
        """Take part in this run."""
        self.run_, self.number = run, number
        self.via: tuple[str, int] | None = None
        self.moving = threading.Event()
        self.to_say = ""
        run.who[self.uid] = self.callsign

    def move(self, via: tuple[str, int] | None) -> None:
        """Lose this connection and come back by the other node."""
        self.via = via
        self.moving.set()

    def stay(self) -> None:
        """Connect, take part, and connect again whenever that ends."""
        run = self.run_
        while not run.done.is_set():
            with contextlib.suppress(OSError):
                raw = socket.create_connection(
                    self.via or (self.host, self.port), timeout=8
                )
                self.link = self.context.wrap_socket(raw, server_hostname=self.host)
                self._take_part(self.link)
            with run.lock:
                meant = self.moving.is_set() or run.done.is_set()
                run.tally.cut(self.callsign, run.clock(), meant)
            pause = 0.5 if self.moving.is_set() else RECONNECT_S
            self.moving.clear()
            self.leave()
            run.done.wait(pause)

    def _take_part(self, link: Any) -> None:  # noqa: ANN401 - an SSL socket
        run, text, next_at = self.run_, b"", 0.0
        self.be_at(*self._place())
        with run.lock:
            run.tally.connected(self.callsign, run.clock())
        link.settimeout(0.5)
        while not run.done.is_set() and not self.moving.is_set():
            if run.clock() >= next_at:
                self.be_at(*self._place())
                next_at = run.clock() + run.every
            if self.to_say:
                key, self.to_say = self.to_say, ""
                with run.lock:
                    run.tally.message(key, self.callsign, run.clock())
                self.say(key)
            try:
                part = link.recv(65536)
            except TimeoutError:
                continue
            if not part:
                return
            *whole, text = (text + part).split(b"</event>")
            for one in whole:
                self._note(one)

    def _place(self) -> tuple[float, float]:
        angle = self.run_.clock() / 300 + self.number
        return 0.02 + 0.005 * math.sin(angle), 0.02 + 0.005 * math.cos(angle)

    def _note(self, text: bytes) -> None:
        run, start = self.run_, text.find(b"<event")
        with contextlib.suppress(ET.ParseError):
            event = ET.fromstring(text[max(start, 0) :] + b"</event>")  # noqa: S314
            with run.lock:
                if event.get("type") == "b-t-f":
                    said = event.findtext("detail/remarks") or ""
                    run.tally.heard(self.callsign, said, run.clock())
                elif sender := run.who.get(event.get("uid", "")):
                    if sender != self.callsign:
                        run.tally.seen(self.callsign, sender, run.clock())


def sign_up(base: str, password: str, names: list[str]) -> list[bytes]:
    """Add the people as the administrator and get each one's file."""
    admin, csrf, _ = onboarding.admin_page(base, password)
    status, _, page = admin.form("/setup/users", csrf=csrf, names="\n".join(names))
    if status != 200 or page.decode().count(">created<") != len(names):
        raise RuntimeError(f"the setup page did not add everyone: HTTP {status}")
    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(lambda n: onboarding.phone_file(base, password, n), names))


def clean(base: str, password: str, tries: int = 10) -> None:
    """Delete every person any load run made. Wait for a node that is away."""
    for left in range(tries - 1, -1, -1):
        try:
            onboarding.clean_up(base, password, PREFIX)
        except (OSError, ValueError, KeyError, RuntimeError) as e:
            if not left:
                raise RuntimeError(f"{PREFIX} people are left: run --clean") from e
            time.sleep(30)
        else:
            return


def drive(run: Run, people: list[Person], a: argparse.Namespace) -> None:
    """Take turns to talk and to move until the time is up."""
    end, turn, moved = a.minutes * 60, 0, 0
    next_say, next_move = 10.0, a.move_every * 60
    next_line = 600.0
    while run.clock() < end:
        time.sleep(0.5)
        now = run.clock()
        with run.lock:
            run.tally.sweep(now)
        if now >= next_say and now < end - MESSAGE_S - 2:
            people[turn % len(people)].to_say = f"load-{secrets.token_hex(6)}"
            turn, next_say = turn + 1, now + a.say_every
        if a.far and now >= next_move:
            person = people[moved % len(people)]
            person.move(None if person.via else (a.far, a.far_port))
            moved, next_move = moved + 1, now + a.move_every * 60
        if now >= next_line:
            with run.lock:
                told = run.tally.result()
            print(f"{now / 60:.0f} min: {json.dumps(told)}", flush=True)
            next_line += 600


def go(a: argparse.Namespace) -> int:
    """Add the people, keep them busy, count, and delete them."""
    password = a.password_file.read_text().strip().partition("=")[2].strip("'\"")
    base = f"https://ots.{a.domain}"
    clean(base, password)
    if a.clean:
        return 0
    group = secrets.token_hex(2)
    names = [f"{PREFIX}{group}_{n:02}" for n in range(a.people)]
    try:
        files = sign_up(base, password, names)
        with tempfile.TemporaryDirectory() as folder:
            people = [
                Person(f, Path(folder), n) for f, n in zip(files, names, strict=True)
            ]
        run = Run(names, a.every)
        for number, person in enumerate(people):
            person.ready(run, number)
        threads = [threading.Thread(target=p.stay, daemon=True) for p in people]
        for thread in threads:
            thread.start()
            time.sleep(0.5)
        try:
            drive(run, people, a)
        finally:
            with run.lock:
                result = run.tally.result()
            run.done.set()
            for thread in threads:
                thread.join(10)
            print(json.dumps(result, indent=2), flush=True)
            if a.out:
                a.out.write_text(json.dumps(result, indent=2) + "\n")
    finally:
        clean(base, password)
    return 0 if result["ok"] else 1


def _stop(_signal: int, _frame: object) -> None:
    sys.exit("stopped")


def main() -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--domain", default="ftx.lan")
    p.add_argument("--password-file", type=Path, required=True)
    p.add_argument("--people", type=int, default=20)
    p.add_argument("--minutes", type=float, default=120)
    p.add_argument("--every", type=float, default=10, help="seconds between positions")
    p.add_argument("--say-every", type=float, default=20, help="between messages")
    p.add_argument("--far", help="address of the relay on the other node")
    p.add_argument("--far-port", type=int, default=18089)
    p.add_argument("--move-every", type=float, default=9, help="minutes between moves")
    p.add_argument("--clean", action="store_true", help="only delete old load people")
    p.add_argument("--out", type=Path)
    signal.signal(signal.SIGTERM, _stop)
    return go(p.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
