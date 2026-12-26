#!/usr/bin/env python3
"""Check that two people on real ATAK join, see each other and talk.

Run on a PC with two Android emulators and a way to the TAK host. Each phone gets
ATAK newly installed, then imports the ``android.zip`` its person downloaded from
the join page, as the exercise card says. It needs ``adb``, ATAK's APK (x86_64)
and phones of 720 x 1600. The result is ``SIMULATED``.

    atak_run.py --apk FILE --phone emulator-5554=ann.zip --phone emulator-5556=bob.zip

The files hold identities: keep them out of the repository, and delete the people
from the node afterwards. Positions are in the sea, near 0, 0.
"""

from __future__ import annotations

import argparse
import re
import secrets
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

APP = "com.atakmap.app.civ"
SOURCES = "/sdcard/atak/imagery"
SIZE = "720x1600"
#: Buttons ATAK draws without a name, on a phone of SIZE held sideways.
MENU, CONTACTS, LOCAL_SD, COPY = (1552, 97), (928, 92), (400, 376), (600, 496)
TEAM_CHAT, CHAT_LINE, CHAT_SEND = (1552, 262), (1150, 545), (1548, 539)
#: ATAK takes exactly 0, 0 for a phone without GPS.
AT_SEA = ("0.01", "0.01")
#: ATAK reports a phone that stands still every 30 s or so.
WAIT_S = 60.0


class RunError(Exception):
    """A step of the card did not work on this phone."""


def texts(screen: str) -> list[tuple[str, tuple[int, int], str]]:
    """Return each named thing on a dumped screen: its words, middle and class."""
    found = []
    for node in ET.fromstring(screen).iter("node"):  # noqa: S314 (our own emulator)
        words = node.get("text") or node.get("content-desc") or ""
        edges = [int(n) for n in re.findall(r"-?\d+", node.get("bounds", ""))]
        if len(edges) == 4:
            middle = ((edges[0] + edges[2]) // 2, (edges[1] + edges[3]) // 2)
            found.append((words, middle, node.get("class", "").rsplit(".", 1)[-1]))
    return found


def box_beside(
    seen: list[tuple[str, tuple[int, int], str]], words: str
) -> tuple[int, int]:
    """Return the tick box on the same line as these words."""
    line = next((at[1] for text, at, _ in seen if text == words), None)
    boxes = [at for _, at, kind in seen if kind == "CheckBox"]
    if line is None or not boxes:
        raise RunError(f"there is no tick box beside {words}")
    return min(boxes, key=lambda at: abs(at[1] - line))


def person(package: bytes) -> str:
    """Return whose file this is: the callsign it sets in ATAK."""
    outer = zipfile.ZipFile(BytesIO(package))
    inner_name = next((n for n in outer.namelist() if n.endswith(".zip")), None)
    if inner_name is None:
        raise RunError("this is not ATAK's file from the join page")
    inner = zipfile.ZipFile(BytesIO(outer.read(inner_name)))
    settings = next((n for n in inner.namelist() if n.endswith(".pref")), None)
    root = ET.fromstring(inner.read(settings)) if settings else None  # noqa: S314
    entry = None if root is None else root.find(".//entry[@key='locationCallsign']")
    if entry is None or not entry.text:
        raise RunError("the file does not name its person (BB-98)")
    return entry.text


class Phone:
    """One emulator, driven as a person would: by what is on its screen."""

    def __init__(self, serial: str, package: Path) -> None:
        """Hold the phone's adb name and the file its person downloaded."""
        self.serial, self.package = serial, package
        self.callsign = person(package.read_bytes())

    def adb(self, *args: str) -> str:
        """Run one adb command and return what it said."""
        # Not from our input: adb would swallow the rest of a piped script.
        done = subprocess.run(  # noqa: S603
            ["adb", "-s", self.serial, *args],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=120,
            stdin=subprocess.DEVNULL,
            check=False,
        )
        return done.stdout

    def shell(self, command: str) -> str:
        """Run one command on the phone."""
        return self.adb("shell", command)

    def tap(self, at: tuple[int, int], pause: float = 1.5) -> None:
        """Touch one place and give the app time to answer."""
        self.shell(f"input tap {at[0]} {at[1]}")
        time.sleep(pause)

    def see(self) -> list[tuple[str, tuple[int, int], str]]:
        """Return what is on the screen now. A moving map can refuse a look."""
        for _ in range(4):
            self.shell("uiautomator dump /sdcard/screen.xml")
            screen = self.shell("cat /sdcard/screen.xml; rm -f /sdcard/screen.xml")
            if screen.startswith("<?xml"):
                return texts(screen)
            time.sleep(1)
        return []

    def shows(self, words: str) -> bool:
        """Whether these exact words are on the screen."""
        return any(text == words for text, _, _ in self.see())

    def look_for(
        self, words: str, tries: int = 4, *, scroll: bool = False
    ) -> list[tuple[str, tuple[int, int], str]]:
        """Return the screen once it holds these words; scroll to find them if asked."""
        for _ in range(tries):
            seen = self.see()
            if any(text.casefold() == words.casefold() for text, _, _ in seen):
                return seen
            if scroll:
                self.shell("input swipe 1200 540 1200 400 500")
            time.sleep(1)
        raise RunError(f"{self.callsign}: there is no {words!r} on the screen")

    def press(self, words: str, tries: int = 4, *, scroll: bool = False) -> None:
        """Touch the thing with these words."""
        seen = self.look_for(words, tries, scroll=scroll)
        self.tap(next(at for t, at, _ in seen if t.casefold() == words.casefold()))

    def off_shared_wifi(self, tries: int = 10) -> bool:
        """Whether the phone has left the Wi-Fi it shares with the other emulator."""
        for _ in range(tries):
            # The word proves the phone answered: silence is no sign of no Wi-Fi.
            said = self.shell("ip -4 addr show wlan0; echo asked")
            if "asked" in said and "inet " not in said:
                return True
            time.sleep(1)
        return False

    def install(self, apk: Path) -> None:
        """Put a clean ATAK on the phone and pass its first screens."""
        if SIZE not in self.shell("wm size"):
            raise RunError(f"{self.serial} is not {SIZE}")
        self.shell("settings put secure stylus_handwriting_enabled 0")
        # Emulators on one PC share a virtual Wi-Fi, and ATAK also talks phone to
        # phone (UDP 6969 and 17012), so messages crossed with the server cut off
        # (2026-12-26). Without it each phone has only its own way to the host.
        self.shell("svc wifi disable")
        if not self.off_shared_wifi():
            raise RunError(f"{self.serial}: the emulators' shared Wi-Fi stays on")
        self.adb("uninstall", APP)
        self.shell("rm -rf /sdcard/atak")
        if "Success" not in self.adb("install", "-g", str(apk)):
            raise RunError(f"{self.serial}: ATAK did not install")
        self.shell(f"appops set --uid {APP} MANAGE_EXTERNAL_STORAGE allow")
        self.shell(f"dumpsys deviceidle whitelist +{APP}")
        self.adb("emu", "geo", "fix", *AT_SEA)
        self.shell(f"am start -n {APP}/com.atakmap.app.ATAKActivityCiv")
        time.sleep(8)
        self.press("I agree.")
        self.press("Done", tries=12)

    def join(self) -> None:
        """Import the person's file with ATAK's own Import tool."""
        name = f"join-{secrets.token_hex(3)}.zip"
        self.adb("push", str(self.package), f"/sdcard/Download/{name}")
        try:
            self.tap(MENU)
            self.press("Import", tries=14, scroll=True)
            self.tap(LOCAL_SD, pause=3)
            self.press("Download", tries=14, scroll=True)
            self.tap(box_beside(self.look_for(name, tries=20, scroll=True), name))
            self.press("OK")
            self.tap(COPY, pause=5)
        finally:
            self.shell(f"rm -f /sdcard/Download/{name}")

    def maps(self) -> list[str]:
        """Return the map sources the file brought."""
        return sorted(re.findall(r"\S+\.xml", self.shell(f"ls {SOURCES}")))

    def say(self, words: str) -> None:
        """Send one message to everyone. Leaves the chat open."""
        self.tap(CHAT_LINE)
        self.shell(f"input text {words}")
        self.tap(CHAT_SEND)


def appears(phone: Phone, words: str, seconds: float = WAIT_S) -> float:
    """Wait until these words are on a phone's screen; return how long it took."""
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        if phone.shows(words):
            return time.monotonic() - began
        time.sleep(1)
    raise RunError(f"{phone.callsign} did not see {words!r} in {seconds:.0f} s")


def talk(phone: Phone, other: Phone, tries: int = 3) -> int:
    """Send messages until one is read; return how many it took.

    A chat reaches only the people connected when it is sent, and for about 20 s
    after it imports a person's file ATAK connects again by itself, two or three
    times (2026-12-26).
    """
    for count in range(1, tries + 1):
        words = f"check-{secrets.token_hex(3)}"
        phone.say(words)
        try:
            appears(other, words, WAIT_S / tries)
        except RunError:
            continue
        return count
    raise RunError(f"{other.callsign} read none of {phone.callsign}'s messages")


def run(apk: Path, phones: list[Phone]) -> None:
    """Join both people, then check each sees and hears the other."""
    with ThreadPoolExecutor(len(phones)) as pool:
        list(pool.map(lambda p: p.install(apk), phones))
        list(pool.map(Phone.join, phones))
    print("joined:", ", ".join(p.callsign for p in phones))
    for phone in phones:
        if not phone.maps():
            raise RunError(f"{phone.callsign}: the file brought no map")
        print(f"{phone.callsign}: maps {', '.join(phone.maps())}")
        phone.tap(CONTACTS)
    first, second = phones
    for phone, other in ((first, second), (second, first)):
        took = appears(phone, other.callsign)
        print(f"{phone.callsign} sees {other.callsign}, after {took:.0f} s")
    for phone in phones:
        phone.tap(TEAM_CHAT)
    for phone, other in ((first, second), (second, first)):
        tries = talk(phone, other)
        print(f"{other.callsign} read {phone.callsign}'s message, try {tries}")


def main() -> int:
    """Run the check and say plainly how it ended."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apk", type=Path, required=True)
    ap.add_argument("--phone", action="append", required=True, metavar="SERIAL=FILE")
    a = ap.parse_args()
    try:
        phones = [Phone(s, Path(f)) for s, _, f in (p.partition("=") for p in a.phone)]
        if len(phones) != 2:
            raise RunError("give two phones")
        run(a.apk, phones)
    except (RunError, OSError, zipfile.BadZipFile, subprocess.TimeoutExpired) as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    print("PASS (SIMULATED)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
