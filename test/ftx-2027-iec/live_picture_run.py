#!/usr/bin/env python3
"""Check that people see each other join, move, talk, mark and leave, live.

Run as root on the TAK host. Three synthetic phones join with the exercise code.
With --far, two of them connect through a relay on another node, so everything
they send and hear crosses the link between the nodes twice. Start it there with
``live_picture_run.py relay 10.77.0.2 18089 10.77.0.1 8089``.

The phones are strict in two ways a person would notice: a late phone must see
who is already there without anyone moving, and a phone that leaves must be
reported as gone. One that was away must get each chat it missed exactly once. With
--cut a phone also goes out of range without a word, by a temporary firewall table on
this machine. Positions are in the sea at 0, 0; all accounts are deleted.
"""

from __future__ import annotations

import argparse
import contextlib
import secrets
import selectors
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path

import onboarding_run as onboarding

#: How long each change may take to reach another phone.
WAIT_S = 8.0


def relay(listen: tuple[str, int], target: tuple[str, int], seconds: float) -> None:
    """Pass TCP connections on, for a limited time."""
    end = time.monotonic() + seconds
    with socket.create_server(listen) as server, selectors.DefaultSelector() as ready:
        server.settimeout(1)
        ready.register(server, selectors.EVENT_READ, None)
        while time.monotonic() < end:
            for key, _ in ready.select(1):
                if key.data is None:
                    near, _ = server.accept()
                    try:
                        far = socket.create_connection(target, timeout=8)
                    except OSError:
                        near.close()  # the phone tries again
                        continue
                    for one, other in ((near, far), (far, near)):
                        one.settimeout(8)
                        ready.register(one, selectors.EVENT_READ, other)
                    continue
                passed = False
                with contextlib.suppress(OSError):
                    data = key.fileobj.recv(65536)  # type: ignore[union-attr]
                    if data:
                        key.data.sendall(data)
                        passed = True
                if not passed:
                    for one in (key.fileobj, key.data):
                        with contextlib.suppress(KeyError, ValueError):
                            ready.unregister(one)
                        one.close()  # type: ignore[union-attr]


def detail(kind: str, uid: str, lat: float, lon: float, inner: str) -> bytes:
    """Return one TAK event."""
    return (
        f'<event version="2.0" uid="{uid}" type="{kind}" how="m-g" '
        f'time="{onboarding.stamp()}" start="{onboarding.stamp()}" '
        f'stale="{onboarding.stamp(300)}">'
        f'<point lat="{lat}" lon="{lon}" hae="1" ce="10" le="10"/>'
        f"<detail>{inner}</detail></event>"
    ).encode()


class Phone(onboarding.Phone):
    """A phone that keeps everything it hears, with the time it heard it."""

    def join(self, address: tuple[str, int] | None) -> None:
        """Connect, by way of address if given, and start listening."""
        self.heard: list[tuple[float, ET.Element]] = []
        self.closing = False
        raw = socket.create_connection(address or (self.host, self.port), timeout=8)
        self.link = self.context.wrap_socket(raw, server_hostname=self.host)
        self.link.settimeout(None)
        threading.Thread(target=self._listen, args=(self.link,), daemon=True).start()

    def _listen(self, link: socket.socket) -> None:
        text = b""
        with contextlib.suppress(OSError):
            while part := link.recv(65536):
                *whole, text = (text + part).split(b"</event>")
                for one in whole:
                    with contextlib.suppress(ET.ParseError):
                        start = one.index(b"<event")
                        got = ET.fromstring(one[start:] + b"</event>")  # noqa: S314
                        self.heard.append((time.monotonic(), got))

    def be_at(self, lat: float, lon: float) -> None:
        """Send this phone's position."""
        assert self.link is not None
        inner = (
            f'<contact callsign="{self.callsign}" endpoint="*:-1:stcp"/>'
            '<takv platform="iTAK" device="test" os="1" version="1"/>'
            '<__group name="Cyan" role="Team Member"/>'
        )
        self.link.sendall(detail("a-f-G-U-C", self.uid, lat, lon, inner))

    def say(self, text: str, to: Phone | None = None) -> None:
        """Send a message to everyone, or to one phone."""
        assert self.link is not None
        data = onboarding.event(self.uid, self.callsign, text).decode()
        if to:
            data = data.replace("All Chat Rooms", to.callsign)
            data = data.replace(f'uid1="{to.callsign}"', f'uid1="{to.uid}"')
            data = data.replace(f' id="{to.callsign}"', f' id="{to.uid}"')
            end = f'<marti><dest callsign="{to.callsign}"/></marti></detail>'
            data = data.replace("</detail>", end)
        self.link.sendall(data.encode())

    def mark(self, uid: str, lat: float, lon: float) -> None:
        """Put a marker on the map."""
        assert self.link is not None
        inner = (
            f'<contact callsign="TEST MARK"/><link uid="{self.uid}" '
            'type="a-f-G-U-C" relation="p-p"/><archive/>'
        )
        self.link.sendall(detail("a-h-G", uid, lat, lon, inner))

    def leave(self) -> None:
        """Close the app."""
        if self.link:
            with contextlib.suppress(OSError):
                self.link.shutdown(socket.SHUT_RDWR)
            self.link.close()
            self.link = None

    def waits(self, right: Callable[[ET.Element], bool], since: float) -> float | None:
        """Return seconds from since until an event that is right, or None."""
        while True:
            late = time.monotonic() > since + WAIT_S
            for when, got in list(self.heard):
                if since - 0.5 <= when <= since + WAIT_S and right(got):
                    return max(0.0, when - since)
            if late:
                return None
            time.sleep(0.05)


def position(of: Phone, lat: float | None = None) -> Callable[[ET.Element], bool]:
    """Match a position of this phone, at this latitude if given."""

    def right(got: ET.Element) -> bool:
        point = got.find("point")
        return (
            got.get("uid") == of.uid
            and got.get("type") == "a-f-G-U-C"
            and point is not None
            and (lat is None or abs(float(point.get("lat", 99)) - lat) < 1e-6)
        )

    return right


def gone(who: Phone) -> Callable[[ET.Element], bool]:
    """Match the server's report that this phone left."""
    return lambda got: (
        got.get("type") == "t-x-d-d"
        and any(link.get("uid") == who.uid for link in got.iter("link"))
    )


def away(who: Phone, lat: float) -> Callable[[ET.Element], bool]:
    """Match this phone's last place, marked as old."""
    here = position(who, lat)
    return lambda got: (
        here(got)
        and (got.findtext("detail/remarks") or "").startswith("Away. Last here ")
        and got.get("stale", "~") < onboarding.stamp()
    )


def said(text: str) -> Callable[[ET.Element], bool]:
    """Match a message."""
    return lambda got: text in (got.findtext("detail/remarks") or "")


def live(
    report: onboarding.Report,
    phones: list[Phone],
    far: tuple[str, int] | None,
) -> None:
    """Join, move, talk, mark, leave and return."""
    ann, bo, cy = phones
    where = {ann.uid: "the host", bo.uid: "the other node" if far else "the host"}
    where[cy.uid] = where[bo.uid]

    def check(step: str, reader: Phone, right: Callable, since: float) -> None:  # type: ignore[type-arg]
        took = reader.waits(right, since)
        report.add(step, took is not None, "" if took is None else f"{took:.1f} s")

    ann.join(None)
    ann.be_at(0.01, 0.01)
    time.sleep(1)
    bo.join(far)
    now = time.monotonic()
    bo.be_at(0.02, 0.02)
    check("the first person sees a second join", ann, position(bo), now)
    check("the second sees who was already there", bo, position(ann), now)

    for n, (mover, reader) in enumerate(((ann, bo), (bo, ann))):
        now, lat = time.monotonic(), 0.03 + n / 100
        mover.be_at(lat, 0.05)
        step = f"a person on {where[mover.uid]} moves and the other sees it"
        check(step, reader, position(mover, lat), now)

    now = time.monotonic()
    cy.join(far)
    cy.be_at(0.05, 0.02)
    for seen, lat in ((ann, 0.03), (bo, 0.04)):
        step = f"a late joiner sees the person on {where[seen.uid]} where they are now"
        check(step, cy, position(seen, lat), now)
    for reader in (ann, bo):
        step = f"the person on {where[reader.uid]} sees the late joiner"
        check(step, reader, position(cy), now)

    for sender, reader in ((ann, cy), (bo, ann), (cy, bo)):
        text, now = f"all {secrets.token_hex(4)}", time.monotonic()
        sender.say(text)
        step = f"a message to everyone, {where[sender.uid]} to {where[reader.uid]}"
        check(step, reader, said(text), now)
    for sender, reader, other in ((ann, bo, cy), (bo, ann, cy), (bo, cy, ann)):
        text, now = f"one {secrets.token_hex(4)}", time.monotonic()
        sender.say(text, to=reader)
        way = f"{where[sender.uid]} to {where[reader.uid]}"
        check(f"a message to one person, {way}", reader, said(text), now)
        time.sleep(1)
        leaked = any(said(text)(got) for _, got in list(other.heard))
        report.add("nobody else gets it", not leaked)

    mark, now = f"MARK-{uuid.uuid4()}", time.monotonic()
    bo.mark(mark, 0.06, 0.06)
    for reader in (ann, cy):
        check("a marker appears for another person", reader,
              lambda got: got.get("uid") == mark, now)  # fmt: skip

    now = time.monotonic()
    cy.leave()
    for reader in (ann, bo):
        step = f"the person on {where[reader.uid]} is told someone left"
        check(step, reader, gone(cy), now)

    bo.leave()
    time.sleep(2)
    now = time.monotonic()
    bo.join(far)
    bo.be_at(0.04, 0.05)
    check("someone who arrives sees who is away, and where", bo, away(cy, 0.05), now)
    check("and who is here, as here", bo, position(ann, 0.03), now)
    wrong = [g for _, g in bo.heard if away(ann, 0.03)(g) or away(bo, 0.04)(g)]
    report.add("nobody who is here is shown as away", not wrong)

    waiting, missed = f"away {secrets.token_hex(4)}", f"all {secrets.token_hex(4)}"
    ann.say(waiting, to=cy)
    ann.say(missed)
    time.sleep(1)
    now = time.monotonic()
    cy.join(far)
    cy.be_at(0.07, 0.02)
    check("a person who comes back is seen again", ann, position(cy, 0.07), now)
    check("and sees the others again", cy, position(ann), now)
    check("and gets the message sent to them meanwhile", cy, said(waiting), now)
    check("and the one sent to everyone", cy, said(missed), now)
    once(report, cy, waiting, missed)
    cy.be_at(0.07, 0.02)
    time.sleep(1)
    cy.leave()
    time.sleep(2)
    cy.join(far)
    cy.be_at(0.07, 0.02)
    time.sleep(WAIT_S)
    again = sum(said(text)(got) for text in (waiting, missed) for _, got in cy.heard)
    report.add("coming back again repeats nothing", not again)


def once(report: onboarding.Report, reader: Phone, *texts: str) -> None:
    """Check that each message came once."""
    time.sleep(WAIT_S)
    for text in texts:
        times = sum(said(text)(got) for _, got in list(reader.heard))
        report.add("each comes once", times == 1, f"{times} times")


def out_of_range(report: onboarding.Report, ann: Phone, cy: Phone) -> None:
    """Cut a phone off without a word, talk, and let it come back."""
    assert cy.link is not None
    port = cy.link.getsockname()[1]
    rule = "table inet cc_cut {{ chain c {{ type filter hook output priority 0; "
    rule += "tcp sport {0} drop; tcp dport {0} drop; }}; }}"
    texts = [f"cut {secrets.token_hex(4)}" for _ in range(2)]
    try:
        subprocess.run(["/usr/sbin/nft", rule.format(port)], check=True)  # noqa: S603
        ann.say(texts[0])
        ann.say(texts[1], to=cy)
        time.sleep(5)
        cy.leave()
        time.sleep(1)
        cy.join(None)
        cy.be_at(0.08, 0.02)
        # The server gives the old link up a minute later. That must repeat nothing.
        time.sleep(60)
        once(report, cy, *texts)
    finally:
        subprocess.run(
            ["/usr/sbin/nft", "delete", "table", "inet", "cc_cut"], check=False
        )


def run(a: argparse.Namespace) -> int:
    """Make the accounts, run the checks and clean up."""
    password = a.password_file.read_text().strip().partition("=")[2].strip("'\"")
    base, report = f"https://ots.{a.domain}", onboarding.Report()
    prefix = f"run_{secrets.token_hex(3)}_"
    before = onboarding.shown_code(onboarding.admin_page(base, password)[2])
    code = before or onboarding.set_joining(base, password, True)
    phones: list[Phone] = []
    try:
        link = onboarding.join_link(f"http://go.{a.domain}/", base)
        with tempfile.TemporaryDirectory() as folder:
            for name in ("ann", "bo", "cy"):
                _, file = onboarding.join_with_code(base, link, prefix + name, code)
                phones.append(Phone(file, Path(folder), prefix + name))
            live(report, phones, (a.far, a.far_port) if a.far else None)
            if a.cut:
                out_of_range(report, phones[0], phones[2])
    finally:
        for phone in phones:
            phone.leave()
        if not before:
            onboarding.set_joining(base, password, False)
        onboarding.clean_up(base, password, prefix)
    bad = [r for r in report.rows if not r["ok"]]
    print(f"{len(report.rows) - len(bad)} passed, {len(bad)} failed")
    return 1 if bad else 0


def main() -> int:
    """Command-line entry point."""
    if sys.argv[1:2] == ["relay"]:
        host, port, to, to_port, *seconds = sys.argv[2:7]
        relay(
            (host, int(port)), (to, int(to_port)), float(seconds[0] if seconds else 90)
        )
        return 0
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("--domain", default="ftx.lan")
    p.add_argument("--far", help="address of the relay on another node")
    p.add_argument("--cut", action="store_true", help="also cut a phone off")
    p.add_argument("--far-port", type=int, default=18089)
    p.add_argument(
        "--password-file", type=Path, default=Path("/etc/fml-ftx/ots-admin.env")
    )
    return run(p.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
