#!/usr/bin/env python3
"""The FTX 2027 setup wizard: area of operations, map pull and field onboarding.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). A small web page on the
authority node, reached at https://ots.<domain>/setup/ from the deployer's
laptop or phone, so a headless node needs no keyboard or screen. It is not the
production design: `FML-ADR-084` (isolated onboarding network), `FML-ADR-047`
(Mission Trust Service) and `FML-ADR-036` (step-ca) are the decided route, and
INITIAL-CAPABILITY.md section 3 records the departure.

The Program Owner's choices (2026-12-14): maps are pulled online at setup time
from an area of operations (AOR) the deployer picks, which sets a 50 by 50 mile
map zone; satellite to zoom 18, which this page's source does not have (BB-89), so
it pulls to 16; users are dynamic, with new onboards in the
field. Everything else here is a default he may override.

On 2026-12-21 the Program Owner added a coarser ring: the topographic map also
covers a 100 by 100 mile square round the AOR, to zoom 13.

Commands:

  serve   the wizard itself, as user ftx-setup, on 127.0.0.1 behind nginx
  apply   as root: install the maps a pull left in staging (ftx-maps-apply.path)
  sync    an access node: copy node A's maps into staging, then apply; over
          the Wi-Fi mesh or a cable only, never HaLow (FML-ADR-092)
  code    write a new setup code's hash and print the code once

Privilege split. The wizard downloads into its own staging directory and asks
for an apply by writing a request file; a root path unit validates and installs
it. The web process never writes /etc or restarts a service itself.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import hmac
import html
import http.client
import http.cookiejar
import http.server
import importlib.util
import io
import ipaddress
import json
import math
import os
import random
import re
import secrets
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

HERE = Path(__file__).resolve().parent

#: The map zone the Program Owner set on 2026-12-14: a square 50 miles a side,
#: centred on the AOR the deployer picks.
AOR_SIDE_MILES = 50.0
#: International mile (exact, NIST SP 811 appendix B).
METRES_PER_MILE = 1609.344
#: Mean Earth radius, IUGG (6371.0088 km), for the square's corner offsets.
EARTH_RADIUS_M = 6371008.8
#: The Program Owner chose zoom 18 for satellite on 2026-12-14. The USGS tiles this
#: page pulls stop at 16: 17 and deeper answer 404 (2026-12-22, BB-89), so a pull that
#: asked for 18 could never finish. tools/ftx-map-photos.py makes the closer zooms.
IMAGERY_MAX_ZOOM = 16
#: No map this page can pull goes deeper than this.
SOURCE_MAX_ZOOM = 16
#: Default, not his choice: topographic raster stops at 16 because each zoom
#: level quadruples its size and the contour detail stops changing; he may raise
#: it in the form.
TOPO_MAX_ZOOM = 16
#: Lowest zoom pulled: about 150 m per pixel at the equator, a regional view.
MIN_ZOOM = 10
#: The Program Owner's choice on 2026-12-21: the topographic map also covers a
#: square this many miles a side round the AOR, coarsely, so a team can find its
#: way to a place outside the AOR (a hospital that still works, an airport).
REGION_SIDE_MILES = 100.0
#: The region's deepest zoom, also the Program Owner's choice on 2026-12-21:
#: about 15 m a pixel at 40 degrees north, where roads and towns read. Deeper
#: zooms cover the AOR only.
REGION_MAX_ZOOM = 13
#: Default parallel requests to the public map server per map. Not measured:
#: the USGS servers could not be reached from where this was written.
PULL_WORKERS = 4
#: ftx-mbtiles.py build's default pause between one worker's tiles (its delay
#: argument), which Pull leaves as it is.
BUILD_DELAY_S = 0.25
#: Space left free on the card when a pull is projected to fill it.
DISK_RESERVE_BYTES = 2 * 1024**3
#: A pull's size is projected from this many fetched tiles before it is trusted.
PROJECTION_SAMPLE_TILES = 200
#: Tiles fetched per map, spread at random over the whole plan, to estimate a
#: pull's size and time before it starts (audit, 2026-12-14). A sample, not a
#: measurement: the page says so.
ESTIMATE_SAMPLE_TILES = 24
#: OpenTAKServer user names: letters, digits, underscores, periods
#: (defaultconfig.py, 1.8.4), no hyphens.
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9_.]{1,64}")
#: Failed sign-ins allowed from one address in LOCKOUT_S before the page
#: refuses that address. Counted per address, so a stranger's guesses do not
#: lock the administrator out (finding setup-8).
MAX_FAILED_LOGINS = 10
#: Failed sign-ins from every address together in LOCKOUT_S before the page
#: refuses everyone: the ceiling on guessing from many addresses. A judgement,
#: five addresses' worth, not a measured figure. It also bounds the per-address
#: table, as no sign-in is checked, so none is counted, past it.
MAX_FAILED_LOGINS_ALL = 5 * MAX_FAILED_LOGINS
LOCKOUT_S = 15 * 60
#: The administration cable (B-39): a laptop on the node's network port takes an
#: address of its own in 169.254.0.0/16 and reaches the node on 169.254.77.N
#: (ftx_render.admin_address, templates/uplink.network). The node's answer to
#: such an address leaves by that port, never to the Wi-Fi, and bridge-filter.nft
#: drops one on the Wi-Fi besides. A sign-in from it is held to its own limit
#: only, so guesses from many addresses on the Wi-Fi cannot lock it out.
ADMIN_CABLE = ipaddress.IPv4Network("169.254.0.0/16")
#: A wizard session lasts an exercise day.
SESSION_S = 12 * 3600
#: The largest form body read. The biggest form is the user list.
MAX_FORM_BYTES = 65536
#: Content-Security-Policy for every page (security review, 2026-12-18). MDN:
#: default-src "Serves as a fallback for the other fetch directives", but not
#: for form-action, frame-ancestors or base-uri, so those are named. img-src
#: "Specifies valid sources of images and favicons": the area picker's tiles
#: come from this page's own basemap/ path. 'unsafe-inline' allows inline
#: <script> and <style>, which the area picker and ftx_look.STYLE are; nothing is
#: loaded from anywhere else. form-action "Restricts the URLs which can be used
#: as the target of a form submissions"; frame-ancestors "Specifies valid
#: parents that may embed a page" (X-Frame-Options DENY stays for older
#: browsers); base-uri "Restricts the URLs which can be used in a document's
#: <base> element". Without this header a browser applies no policy at all.
PAGE_CSP = (
    "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; "
    "script-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; "
    "base-uri 'none'"
)
#: The recordings page plays them from this server (ftx_recordings.py).
RECORDING_CSP = "; media-src 'self'"
#: The host page's people, loaded after the page: the TAK server takes 7 to 10 s to
#: list them on a busy host (Pi 4, 2026-12-27). Without scripts the link works.
PEOPLE_LINK = "<div id=people><p><a href=people>Show everyone's accounts</a></p></div>"
PEOPLE_JS = (
    "<script>(function(){var b=document.getElementById('people'),old=b.innerHTML;"
    "b.innerHTML='<p class=hint role=status>Loading the accounts.</p>';"
    "fetch('people?part').then(function(r){if(!r.ok)throw r;return r.text()})"
    ".then(function(t){b.innerHTML=t})"
    ".catch(function(){b.innerHTML='<p class=bad>The accounts did not load. "
    "Refresh this page.</p>'"
    "+old})})()</script>"
)
#: Added to PAGE_CSP for a page that asks this server for more. Not for the sign-in
#: and join pages, which anyone on the Wi-Fi can open.
CALLS_HOME = "; connect-src 'self'"
#: Limit pending node requests per source address.
JOIN_LIMIT = 5
JOIN_WINDOW_S = 10 * 60
#: Where nginx forwards the administrator wizard.
SETUP_PREFIX = "/setup/"
#: The way back at the top of a page under the host page.
SETUP_LINK = '<a href="./">Back to setup</a>'
JOIN_PREFIX = "/join/"
#: OpenTAKServer's own pages are the administrator's alone (Program Owner,
#: 2026-12-30): a browser without this mark is sent to ours (nginx-ots.conf,
#: patch-ots-map.mjs). Set only here, for a signed-in administrator. It chooses
#: pages and lets nobody in: OpenTAKServer still asks for its own password.
OTS_MARK = "ftxots=1; Path=/; Max-Age=43200; Secure; SameSite=Strict"
OTS_PAGES = (
    "<h2>OpenTAKServer's own pages</h2><p class=sub>Its dashboard, accounts and video "
    "lists. Participants are sent to the join page and the browser map instead.</p>"
    "<p><a class=button href=ots>Open OpenTAKServer</a></p><p class=hint>It asks for "
    "the administrator's password again. This browser keeps them for 12 hours.</p>"
)
#: A person's own connection file, by a link only they are shown (ftx_person.py).
FILE_PREFIX = SETUP_PREFIX + "file/"
#: The administrator's own TAK package: the file and the form around it.
OWN_PACKAGE_UPLOAD = SETUP_PREFIX + "own-package"
OWN_PACKAGE_SLACK = 1 << 20
#: Where the internet check connects: the map source itself.
MAP_HOST = ("basemap.nationalmap.gov", 443)

#: The two maps one AOR pull makes: kind, builder source, title.
AOR_MAPS = (
    ("imagery", "usgs-imagery", "Satellite"),
    ("topo", "usgs-topo", "Topographic"),
)
#: tools/ftx-mbtiles.py COPY_ONLY_KEY: a store marked so has tiles its recipe
#: cannot fetch again (ftx-map-photos.py's photos), so it gets no recipe.
COPY_ONLY_KEY = "ftx_copy_only"


class SetupError(ValueError):
    """An input the wizard refuses, with a message for the deployer."""


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def tools_module(tools_dir: Path) -> ModuleType:
    """Load the map builder (tools/ftx-mbtiles.py) by path."""
    return _load("ftx_mbtiles", tools_dir / "ftx-mbtiles.py")


# --- position -----------------------------------------------------------------

_MGRS = re.compile(r"(\d{1,2})([C-HJ-NP-X])([A-HJ-NP-Z])([A-HJ-NP-V])(\d*)")
#: 100 km column letters in one zone; the next zone's set starts after them.
_MGRS_COLUMNS = 8
#: Minimum northing of each latitude band (NGA MGRS; as in the proj4js mgrs
#: module's getMinNorthing).
_BAND_MIN_NORTHING = dict(
    zip(
        "CDEFGHJKLMNPQRSTUVWX",
        (
            1100000,
            2000000,
            2800000,
            3700000,
            4600000,
            5500000,
            6400000,
            7300000,
            8200000,
            9100000,
            0,
            800000,
            1700000,
            2600000,
            3500000,
            4400000,
            5300000,
            6200000,
            7000000,
            7900000,
        ),
        strict=True,
    )
)


def _letter_steps(origin: str, target: str, last: str) -> int:
    """How many 100 km squares from origin to target, skipping I and O."""
    cur, steps, wrapped = ord(origin), 0, False
    while chr(cur) != target:
        cur += 1
        if chr(cur) in "IO":
            cur += 1
        if cur > ord(last):
            if wrapped:
                raise SetupError(f"MGRS letter {target} is not valid here")
            cur, wrapped = ord("A"), True
        steps += 1
    return steps


def utm_to_latlon(zone: int, band: str, easting: float, northing: float) -> tuple:
    """WGS 84 UTM to latitude and longitude (Snyder, USGS PP 1395, eq. 8-12)."""
    k0, a, ecc = 0.9996, 6378137.0, 0.00669438
    e1 = (1 - math.sqrt(1 - ecc)) / (1 + math.sqrt(1 - ecc))
    ep = ecc / (1 - ecc)
    x, y = easting - 500000.0, northing
    if band < "N":
        y -= 10000000.0
    mu = (y / k0) / (a * (1 - ecc / 4 - 3 * ecc**2 / 64 - 5 * ecc**3 / 256))
    p = (
        mu
        + (3 * e1 / 2 - 27 * e1**3 / 32) * math.sin(2 * mu)
        + (21 * e1**2 / 16 - 55 * e1**4 / 32) * math.sin(4 * mu)
        + (151 * e1**3 / 96) * math.sin(6 * mu)
    )
    n1 = a / math.sqrt(1 - ecc * math.sin(p) ** 2)
    t1, c1 = math.tan(p) ** 2, ep * math.cos(p) ** 2
    r1 = a * (1 - ecc) / (1 - ecc * math.sin(p) ** 2) ** 1.5
    d = x / (n1 * k0)
    lat = p - (n1 * math.tan(p) / r1) * (
        d**2 / 2
        - (5 + 3 * t1 + 10 * c1 - 4 * c1**2 - 9 * ep) * d**4 / 24
        + (61 + 90 * t1 + 298 * c1 + 45 * t1**2 - 252 * ep - 3 * c1**2) * d**6 / 720
    )
    lon = (
        d
        - (1 + 2 * t1 + c1) * d**3 / 6
        + (5 - 2 * c1 + 28 * t1 - 3 * c1**2 + 8 * ep + 24 * t1**2) * d**5 / 120
    ) / math.cos(p)
    return math.degrees(lat), (zone - 1) * 6 - 180 + 3 + math.degrees(lon)


def mgrs_to_latlon(text: str) -> tuple[float, float]:
    """Return the south-west corner of an MGRS square as latitude, longitude."""
    s = re.sub(r"\s+", "", text).upper()
    m = _MGRS.fullmatch(s)
    if not m:
        raise SetupError(f"{text!r} is not an MGRS reference")
    zone, band, col, row, digits = m.groups()
    z = int(zone)
    if not 1 <= z <= 60 or len(digits) % 2 or len(digits) > 10:
        raise SetupError(f"{text!r} is not an MGRS reference")
    half = len(digits) // 2
    scale = 10 ** (5 - half)
    east = int(digits[:half] or 0) * scale
    north = int(digits[half:] or 0) * scale
    sset = z % 6 or 6
    column = _letter_steps("AJSAJS"[sset - 1], col, "Z")
    if column >= _MGRS_COLUMNS:  # a letter of another zone's set
        raise SetupError(f"MGRS letter {col} is not used in zone {z}")
    east += 100000 * (1 + column)
    north100k = 100000 * _letter_steps("AFAFAF"[sset - 1], row, "V")
    while north100k < _BAND_MIN_NORTHING[band]:
        north100k += 2000000
    return utm_to_latlon(z, band, east, north + north100k)


def parse_position(text: str) -> tuple[float, float]:
    """Latitude, longitude from "lat, lon" in decimal degrees or MGRS."""
    t = text.strip()
    nums = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)", t)
    if nums:
        lat, lon = float(nums.group(1)), float(nums.group(2))
        if not (-80 <= lat <= 84 and -180 <= lon <= 180):
            raise SetupError("latitude must be -80 to 84 and longitude -180 to 180")
        return lat, lon
    return mgrs_to_latlon(t)


def aor_bbox(
    lat: float, lon: float, side_miles: float = AOR_SIDE_MILES
) -> tuple[float, float, float, float]:
    """West, south, east, north of the square side_miles a side around lat, lon."""
    half = side_miles * METRES_PER_MILE / 2
    dlat = math.degrees(half / EARTH_RADIUS_M)
    dlon = math.degrees(half / (EARTH_RADIUS_M * math.cos(math.radians(lat))))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat


def region_bbox(
    bbox: tuple[float, float, float, float], side_miles: float = REGION_SIDE_MILES
) -> tuple[float, float, float, float]:
    """Return the square side_miles a side with the AOR square's centre.

    aor_bbox's offsets grow in step with the side at a given latitude, so
    scaling the AOR about its centre gives aor_bbox(lat, lon, side_miles).
    """
    w, s, e, n = bbox
    k = side_miles / AOR_SIDE_MILES
    cx, cy = (w + e) / 2, (s + n) / 2
    return cx - (cx - w) * k, cy - (cy - s) * k, cx + (e - cx) * k, cy + (n - cy) * k


# --- users --------------------------------------------------------------------


def reserved_account(name: str) -> bool:
    """Keep service identities outside participant administration."""
    return name.lower() == "administrator" or name.lower().startswith("gw_")


def parse_usernames(text: str) -> list[str]:
    """One user name a line, in lower case; refuse what OpenTAKServer would refuse.

    A phone's keyboard starts a line with a capital. OpenTAKServer ignores case
    at sign-in but not when it makes a connection file: "Rescue2" signed in as
    "rescue2" and was then told that name did not exist (BB-53, 2026-12-19).
    """
    names, bad = [], []
    for line in text.splitlines():
        name = line.strip().lower()
        if not name:
            continue
        if reserved_account(name):
            raise SetupError("that user name is reserved; pick another")
        (names if USERNAME_PATTERN.fullmatch(name) else bad).append(name)
    if bad:
        raise SetupError(
            "callsigns may use letters, digits, underscores and periods only: "
            + ", ".join(bad)
        )
    if len(set(n.lower() for n in names)) != len(names):
        raise SetupError("the list names someone twice")
    return names


class OtsApi:
    """A cookie-holding JSON client for OpenTAKServer's web API on loopback."""

    def __init__(self, base: str) -> None:
        """Remember the base URL; nothing connects yet."""
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def post(self, path: str, body: dict[str, Any]) -> tuple[int, dict]:
        """POST JSON; return the status and the decoded body ({} if none)."""
        req = urllib.request.Request(  # noqa: S310 (loopback http)
            self.base + path,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self.opener.open(req, timeout=10) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except json.JSONDecodeError:
                return e.code, {}


def ots_get(api: OtsApi, path: str) -> list | dict | None:
    """GET JSON from OpenTAKServer with the api's session."""
    with api.opener.open(api.base + path, timeout=10) as r:
        return json.loads(r.read() or b"null")


def list_users(admin_password: str, api: OtsApi) -> list[tuple[str, bool]]:
    """Every account as (name, active), the administrator and gateways left out."""
    admin_login(admin_password, api)
    # OTS 1.8.4 user_api.get_all_users returns every User.serialize()
    # including the signed-in administrator. A failed read is not an empty list.
    roster = ots_get(api, "/api/users/all")
    if not isinstance(roster, list):
        raise SetupError("Account list unavailable.")
    rows = []
    seen: set[str] = set()
    for user in roster:
        if not isinstance(user, dict):
            raise SetupError("Invalid account record.")
        name, active = user.get("username"), user.get("active")
        if (
            not isinstance(name, str)
            or not USERNAME_PATTERN.fullmatch(name)
            or not isinstance(active, bool)
            or name in seen
        ):
            raise SetupError("Invalid account record.")
        # Two names may differ only in capitals: OpenTAKServer allows it, and
        # refusing the list for that left nobody able to block anyone (BB-61).
        seen.add(name)
        if not reserved_account(name):
            rows.append((name, active))
    if "administrator" not in seen:
        raise SetupError("Incomplete account list.")
    return sorted(rows)


def set_blocked(name: str, blocked: bool, admin_password: str, api: OtsApi) -> None:
    """Block or unblock one account.

    OpenTAKServer's CoT handler looks the account up by the certificate's
    common name and closes the connection of one that is deactivated or gone
    (EudHandler.py, 1.8.4), so blocking stops an already-issued certificate.
    Measured in the lab on 2026-12-14: a blocked account's positions stop
    reaching others when its phone next connects; an open connection carries
    on until the connection closes or the native service restarts.
    """
    if not USERNAME_PATTERN.fullmatch(name) or reserved_account(name):
        raise SetupError("that account cannot be blocked here")
    admin_login(admin_password, api)
    path = "/api/user/deactivate" if blocked else "/api/user/activate"
    status, body = api.post(path, {"username": name})
    if status != 200 or not body.get("success", True):
        if "already" not in json.dumps(body):
            raise SetupError(f"OpenTAKServer refused: HTTP {status}")


def admin_login(admin_password: str, api: OtsApi) -> None:
    """Sign the api in as the administrator, or refuse."""
    status, _ = api.post(
        "/api/login", {"username": "administrator", "password": admin_password}
    )
    if status != 200:
        raise SetupError("OpenTAKServer refused the administrator login")


def add_users(
    names: list[str],
    admin_password: str,
    api: OtsApi,
    token: Callable[[], str] = lambda: secrets.token_urlsafe(9),
) -> list[tuple[str, str, str]]:
    """Create each user; return (name, password or "", outcome) rows.

    BB-15: a server that stops answering half way must not lose the passwords
    of the accounts already made, which are shown only once.

    A name that differs from an account only in capitals counts as that account:
    otherwise a blocked person could come back by changing one (BB-61).
    """
    taken = {name.lower() for name, _ in list_users(admin_password, api)}
    rows = []
    for i, name in enumerate(names):
        if name.lower() in taken:
            rows.append((name, "", "already exists"))
            continue
        pw = token()
        try:
            status, body = api.post(
                "/api/user/add",
                {
                    "username": name,
                    "password": pw,
                    "confirm_password": pw,
                    "roles": ["user"],
                },
            )
        except (OSError, http.client.HTTPException, ValueError):
            rows.append((name, pw, "no answer: may exist with this password"))
            rows += [(n, "", "not tried: add again") for n in names[i + 1 :]]
            break
        if status == 200:
            rows.append((name, pw, "created"))
        elif "exist" in json.dumps(body).lower():
            rows.append((name, "", "already exists"))
        else:
            rows.append((name, "", f"refused (HTTP {status})"))
    return rows


# --- access -------------------------------------------------------------------


class SignInUnavailable(Exception):
    """The local TAK service could not verify an administrator sign-in."""


class Gate:
    """Sign-in with the TAK administrator's password, sessions, and a lockout.

    The Program Owner chose on 2026-12-14 that the deployer uses the same login
    as the TAK administrator, so there is no second credential to manage.
    """

    def __init__(
        self,
        verify: Callable[[str], bool | None],
        clock: Callable[[], float] = time.time,
    ) -> None:
        """verify(password) asks OpenTAKServer; sessions live in memory only."""
        self.verify = verify
        self.clock = clock
        #: When each recent failure was, by the address it came from.
        self.failures: dict[str, list[float]] = {}
        self.sessions: dict[str, tuple[float, str]] = {}
        self.disconnect_reviews: dict[str, str] = {}
        #: Sign-ins being checked now, by address.
        self.checking: dict[str, int] = {}
        self.lock = threading.Lock()

    def _forget_old(self) -> None:
        now = self.clock()
        for client in list(self.failures):
            kept = [t for t in self.failures[client] if now - t < LOCKOUT_S]
            if kept:
                self.failures[client] = kept
            else:
                del self.failures[client]

    def _over(self, client: str, pending: bool) -> bool:
        mine = len(self.failures.get(client, []))
        everyone = sum(len(times) for times in self.failures.values())
        if pending:
            mine += self.checking.get(client, 0)
            everyone += sum(self.checking.values())
        if on_admin_cable(client):
            return mine >= MAX_FAILED_LOGINS  # B-39: the way in for a person there
        return mine >= MAX_FAILED_LOGINS or everyone >= MAX_FAILED_LOGINS_ALL

    def locked(self, client: str = "") -> bool:
        """Whether this address, or everyone together, tried too many recently."""
        with self.lock:
            self._forget_old()
            return self._over(client, pending=False)

    def login(self, password: str, client: str = "") -> str | None:
        """Return a session or None for a refusal. Report outages separately.

        client is the address the sign-in came from; failures count against
        it and against the ceiling for every address together.
        """
        with self.lock:
            # Count guesses still being checked as failures, or parallel
            # requests all pass this test before the first failure is noted
            # (security review, 2026-12-18).
            self._forget_old()
            if self._over(client, pending=True):
                return None
            self.checking[client] = self.checking.get(client, 0) + 1
        try:
            ok = bool(password) and self.verify(password)
        finally:
            with self.lock:
                self.checking[client] -= 1
                if not self.checking[client]:
                    del self.checking[client]
        with self.lock:
            if not ok:
                self.failures.setdefault(client, []).append(self.clock())
                # TBR-HA-01: preserve the attempt limit through a TAK outage.
                if ok is None:
                    raise SignInUnavailable
                return None
            sid = secrets.token_urlsafe(32)
            self.sessions[sid] = (self.clock() + SESSION_S, secrets.token_urlsafe(16))
            return sid

    def review_disconnect(self, sid: str, action: str = "disconnect") -> str:
        """Replace any earlier review for this administrator session.

        The token names what was reviewed, so that it confirms nothing else.
        """
        with self.lock:
            token = f"{action}.{secrets.token_urlsafe(16)}"
            self.disconnect_reviews[sid] = token
            return token

    def consume_disconnect(self, sid: str, token: str) -> bool:
        """Accept the latest review once, including when the user cancels."""
        with self.lock:
            expected = self.disconnect_reviews.get(sid)
            if not expected or not secrets.compare_digest(
                expected.encode(), token.encode()
            ):
                return False
            del self.disconnect_reviews[sid]
            return True

    def csrf(self, sid: str | None) -> str | None:
        """Return the session's form token, or None if the session is not valid."""
        with self.lock:
            entry = self.sessions.get(sid or "")
            if entry is None or entry[0] <= self.clock():
                self.sessions.pop(sid or "", None)
                self.disconnect_reviews.pop(sid or "", None)
                return None
            return entry[1]


def admin_verifier(api: Callable[[], OtsApi]) -> Callable[[str], bool | None]:
    """Check a password against OpenTAKServer's administrator login."""

    def verify(password: str) -> bool | None:
        try:
            status, _ = api().post(
                "/api/login", {"username": "administrator", "password": password}
            )
        except (OSError, http.client.HTTPException, ValueError):
            return None
        if status == http.HTTPStatus.TOO_MANY_REQUESTS or status >= 500:
            return None
        return status == http.HTTPStatus.OK

    return verify


class Throttle:
    """At most `limit` uses per key in `window` seconds (node requests)."""

    def __init__(
        self, limit: int, window: float, clock: Callable[[], float] = time.time
    ) -> None:
        """Remember the limit; uses are kept in memory only."""
        self.limit, self.window, self.clock = limit, window, clock
        self.uses: dict[str, list[float]] = {}
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        """Count one use for key; False once over the limit."""
        with self.lock:
            now = self.clock()
            recent = [t for t in self.uses.get(key, []) if now - t < self.window]
            if len(recent) >= self.limit:
                self.uses[key] = recent
                return False
            self.uses[key] = [*recent, now]
            return True


# --- pulling and applying maps ------------------------------------------------


def internet_ok(addr: tuple[str, int] = MAP_HOST, timeout: float = 3.0) -> bool:
    """Whether the map server answers a TCP connection over whatever WAN exists."""
    try:
        with socket.create_connection(addr, timeout):
            return True
    except OSError:
        return False


def map_set_id(stamp: float) -> str:
    """Name one AOR pull: kept beside earlier pulls, not over them."""
    return time.strftime("aor-%y%m%d-%H%M", time.gmtime(stamp))


def plan_maps(
    mb: ModuleType,
    bbox: tuple[float, float, float, float],
    imagery_max: int = IMAGERY_MAX_ZOOM,
    topo_max: int = TOPO_MAX_ZOOM,
    stamp: float | None = None,
) -> list[dict[str, Any]]:
    """List the maps one pull makes, with exact tile counts.

    Each map is made of parts, each a box and a zoom range. Imagery is the AOR
    alone. Topography is the region round it to REGION_MAX_ZOOM, then the AOR
    alone deeper, so one map reads wide when zoomed out and in detail at home.
    """
    if not all(MIN_ZOOM <= z <= SOURCE_MAX_ZOOM for z in (topo_max, imagery_max)):
        raise SetupError(
            f"choose a zoom from {MIN_ZOOM} to {SOURCE_MAX_ZOOM}: the map server has "
            "no closer pictures"
        )
    prefix = map_set_id(time.time() if stamp is None else stamp)
    w, s, e, n = bbox
    where = f"{(s + n) / 2:.3f}, {(w + e) / 2:.3f}"
    day = prefix[4:10]
    out = []
    for kind, source, title in AOR_MAPS:
        zmax = imagery_max if kind == "imagery" else topo_max
        template, attribution = mb.SOURCES[source]
        parts = map_parts(kind, bbox, zmax)
        out.append(
            {
                "id": f"{prefix}-{kind}",
                "set": prefix,
                "source": source,
                "template": template,
                "title": f"{title} {where} ({day})",
                "attribution": attribution,
                "zooms": [MIN_ZOOM, zmax],
                "parts": parts,
                "tiles": sum(
                    mb.count(tuple(p["bbox"]), tuple(p["zooms"])) for p in parts
                ),
            }
        )
    return out


def map_parts(
    kind: str, bbox: tuple[float, float, float, float], zmax: int
) -> list[dict[str, Any]]:
    """List the boxes and zoom ranges one map of an AOR pull is built from.

    The parts never share a zoom, so their tile counts add up and no tile is
    fetched twice.
    """
    if kind != "topo":
        whole = {"bbox": list(bbox), "zooms": [MIN_ZOOM, zmax]}
        return [{**whole, "miles": AOR_SIDE_MILES}]
    top = min(REGION_MAX_ZOOM, zmax)
    parts = [
        {
            "bbox": list(region_bbox(bbox)),
            "zooms": [MIN_ZOOM, top],
            "miles": REGION_SIDE_MILES,
        }
    ]
    if zmax > top:
        parts.append(
            {"bbox": list(bbox), "zooms": [top + 1, zmax], "miles": AOR_SIDE_MILES}
        )
    return parts


def _box(v: list[Any]) -> tuple[float, float, float, float]:
    w, s, e, n = (float(x) for x in v)
    return w, s, e, n


def zoom_cell(m: dict[str, Any]) -> str:
    """Say a planned map's zooms, part by part where it has more than one."""
    parts = m.get("parts") or [{"zooms": m["zooms"]}]
    if len(parts) == 1:
        return f"{m['zooms'][0]} to {m['zooms'][1]}"
    return ", ".join(
        f"{p['zooms'][0]} to {p['zooms'][1]} over {p['miles']:g} miles" for p in parts
    )


def plan_parts(
    m: dict[str, Any], bbox: tuple[float, float, float, float]
) -> list[tuple[tuple[float, float, float, float], tuple[int, int]]]:
    """Return a planned map's parts as (box, zooms); an older plan is one part."""
    if "parts" not in m:
        return [(bbox, (int(m["zooms"][0]), int(m["zooms"][1])))]
    return [
        (
            _box(p["bbox"]),
            (int(p["zooms"][0]), int(p["zooms"][1])),
        )
        for p in m["parts"]
    ]


def sample_tiles(
    mb: ModuleType,
    bbox: tuple[float, float, float, float],
    zooms: tuple[int, int],
    n: int,
    rng: random.Random,
) -> list[tuple[int, int, int]]:
    """Pick n tiles at random from one box and zoom range; see sample_parts."""
    return sample_parts(mb, [(bbox, zooms)], n, rng)


def sample_parts(
    mb: ModuleType,
    parts: list[tuple[tuple[float, float, float, float], tuple[int, int]]],
    n: int,
    rng: random.Random,
) -> list[tuple[int, int, int]]:
    """Pick n tiles at random from the whole plan, each tile equally likely.

    Most tiles of a plan are at its deepest zoom, so a uniform pick over the
    tiles (not over the zooms) is what makes the average tile size fair.
    """
    ranges = []
    for (w, s, e, n_), zooms in parts:
        for z in range(zooms[0], zooms[1] + 1):
            x0, y0 = mb.tile_xy(w, n_, z)
            x1, y1 = mb.tile_xy(e, s, z)
            ranges.append((z, x0, y0, x1 - x0 + 1, y1 - y0 + 1))
    total = sum(cols * rows for *_, cols, rows in ranges)
    out = []
    for _ in range(min(n, total)):
        i = rng.randrange(total)
        for z, x0, y0, cols, rows in ranges:
            if i < cols * rows:
                out.append((z, x0 + i % cols, y0 + i // cols))
                break
            i -= cols * rows
    return out


def estimate_pull(
    mb: ModuleType,
    maps: list[dict[str, Any]],
    bbox: tuple[float, float, float, float],
    fetch: Callable[[str], bytes],
    clock: Callable[[], float] = time.monotonic,
    rng: random.Random | None = None,
    n: int = ESTIMATE_SAMPLE_TILES,
    workers: int = PULL_WORKERS,
) -> dict[str, float]:
    """Estimate a pull's bytes and seconds from a random sample of its tiles.

    Time counts each worker's fetches one after another, as ftx-mbtiles.py
    build does, with its pause between tiles.
    """
    rng = rng or random.Random()  # noqa: S311 - sampling, not security
    total_bytes = total_s = 0.0
    sampled = 0
    for m in maps:
        tiles = sample_parts(mb, plan_parts(m, bbox), n, rng)
        got, spent = 0, 0.0
        for z, x, y in tiles:
            t0 = clock()
            try:
                got += len(fetch(m["template"].format(z=z, x=x, y=y)))
            except (OSError, ValueError):
                pass
            spent += clock() - t0
        if not tiles:
            continue
        sampled += len(tiles)
        per_tile_s = spent / len(tiles) + BUILD_DELAY_S
        total_bytes += m["tiles"] * got / len(tiles)
        total_s += m["tiles"] * per_tile_s / workers
    return {"bytes": total_bytes, "seconds": total_s, "sampled": sampled}


def evictable(maps_dir: Path, keep: set[str]) -> list[Path]:
    """List stores a pull may remove for room, oldest first, never one in keep."""
    stores = [p for p in maps_dir.glob("*.mbtiles") if p.stem not in keep]
    return sorted(stores, key=lambda p: p.stat().st_mtime)


class Pull:
    """One background map pull into staging, with progress for the page.

    Maps already on the node stay: the Program Owner chose on 2026-12-14 that a
    new AOR does not replace them, except where the card would otherwise fill.
    Then the oldest stores go first, through the same root apply step.
    """

    def __init__(
        self,
        mb: ModuleType,
        staging: Path,
        maps_dir: Path,
        maps: list[dict[str, Any]],
        bbox: tuple[float, float, float, float],
        request: Callable[[dict[str, Any]], None],
        workers: int = PULL_WORKERS,
        fetch: Callable[[str], bytes] | None = None,
        free_bytes: Callable[[], int] | None = None,
        handed_over: Callable[[], None] = lambda: None,
    ) -> None:
        """Set up; start() runs it. ``handed_over`` is called once it is finished."""
        self.handed_over = handed_over
        self.mb, self.staging, self.maps_dir = mb, staging, maps_dir
        self.maps, self.bbox, self.request, self.workers = maps, bbox, request, workers
        self.fetch = fetch or mb.fetch_http
        self.free_bytes = free_bytes or (lambda: shutil.disk_usage(staging).free)
        self.state: dict[str, Any] = {
            "running": False,
            "map": "",
            "done": 0,
            "total": sum(m["tiles"] for m in maps),
            "bytes": 0,
            # Tiles fetched in this run: those a resumed pull already had
            # are done but bring no bytes, so they are no sample of size.
            "fetched": 0,
            "failed": 0,
            "removed": [],
            "error": "",
            "full": False,
            "finished": False,
        }
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        """Run in a background thread."""
        self.state["running"] = True
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        """Ask the pull to stop after the current batch; it can be resumed."""
        self._stop.set()

    def _make_room(self) -> None:
        done, have = self.state["done"], self.state["bytes"]
        fetched = self.state["fetched"]
        if fetched < PROJECTION_SAMPLE_TILES or not have:
            return
        need = (self.state["total"] - done) * have / fetched
        short = need - (self.free_bytes() - DISK_RESERVE_BYTES)
        if short <= 0:
            return
        keep = {m["id"] for m in self.maps}
        remove = []
        for store in evictable(self.maps_dir, keep):
            if short <= 0:
                break
            remove.append(store.stem)
            short -= store.stat().st_size
        if short > 0:
            self.state["full"] = True
            self.state["error"] = (
                f"not enough space: about {need / 1024**3:.1f} GB more is needed "
                "even with the older maps removed. Lower the zooms, then start again."
            )
            self._stop.set()
            return
        self.request({"add": [], "remove": remove})
        self.state["removed"] += remove

    def clear_abandoned(self) -> None:
        """Delete the stores another plan left in staging; this plan's are resumed.

        A finished pull's stores wait there to be installed: those stay.
        """
        if request_waiting(self.staging):
            return
        keep = {m["id"] for m in self.maps}
        for path in self.staging.glob(f"*{STORE_SUFFIX}*"):
            if path.name.split(STORE_SUFFIX)[0] not in keep:
                path.unlink(missing_ok=True)

    def run(self) -> None:
        """Pull every map, then ask for them to be installed."""
        self.staging.mkdir(parents=True, exist_ok=True)
        base = 0
        try:
            self.clear_abandoned()
            for m in self.maps:
                self.state["map"] = m["title"]

                def progress(done: int, base: int = base) -> None:
                    self.state["done"] = base + done
                    self._make_room()

                stats = build_parts(
                    self.mb,
                    self.staging / f"{m['id']}.mbtiles",
                    m["template"],
                    m["attribution"],
                    m["title"],
                    plan_parts(m, self.bbox),
                    fetch=self._counting_fetch,
                    workers=self.workers,
                    progress=progress,
                    stop=self._stop.is_set,
                )
                self.state["failed"] += stats["failed"]
                base += m["tiles"]
                if self._stop.is_set():
                    break
            if self._stop.is_set():
                return
            if self.state["failed"]:
                self.state["error"] = (
                    f"{self.state['failed']:,} tiles failed to download. Those that "
                    "came are kept."
                )
                return
            self.request(
                {
                    "add": [{"id": m["id"], "title": m["title"]} for m in self.maps],
                    "remove": [],
                }
            )
            self.state["finished"] = True
            self.handed_over()
        except Exception as e:
            self.state["error"] = f"pull failed: {e}"
        finally:
            self.state["running"] = False

    def _counting_fetch(self, url: str) -> bytes:
        data = self.fetch(url)
        with self._lock:
            self.state["bytes"] += len(data)
            self.state["fetched"] += 1
        return data


def build_parts(
    mb: ModuleType,
    path: Path,
    template: str,
    attribution: str,
    title: str,
    parts: list[tuple[tuple[float, float, float, float], tuple[int, int]]],
    fetch: Callable[[str], bytes],
    workers: int = PULL_WORKERS,
    progress: Callable[[int], None] | None = None,
    stop: Callable[[], bool] | None = None,
) -> dict[str, int]:
    """Build one store from its parts, one ftx-mbtiles.py build each.

    A build resumes the file it is given, so each part adds to the last. Each
    build writes the metadata for its own part; once all are in, the store's
    metadata is made to describe the whole of it (record_parts).
    ``progress(done)`` counts tiles over all the parts.
    """
    total = {"fetched": 0, "skipped": 0, "failed": 0, "bytes": 0}
    base = 0
    for bbox, zooms in parts:

        def one(done: int, _total: int, base: int = base) -> None:
            if progress is not None:
                progress(base + done)

        stats = mb.build(
            path,
            template,
            attribution,
            title,
            bbox,
            zooms,
            fetch=fetch,
            workers=workers,
            progress=one,
            stop=stop,
        )
        for k in total:
            total[k] += stats.get(k, 0)
        base += mb.count(bbox, zooms)
        if stop is not None and stop():
            return total
    if len(parts) > 1:
        record_parts(mb, path, parts)
    return total


def record_parts(
    mb: ModuleType,
    path: Path,
    parts: list[tuple[tuple[float, float, float, float], tuple[int, int]]],
) -> None:
    """Make a store's metadata describe all its parts, and list them.

    bounds is the box round every part and the zooms run from the shallowest
    to the deepest, as a phone reads them. ftx_parts keeps the parts, so a node
    can build the same store again (pull_recipe).
    """
    meta = mb_metadata(path)
    w = min(b[0] for b, _ in parts)
    s = min(b[1] for b, _ in parts)
    e = max(b[2] for b, _ in parts)
    n = max(b[3] for b, _ in parts)
    lo = min(z[0] for _, z in parts)
    meta.update(
        {
            "bounds": f"{w},{s},{e},{n}",
            "center": f"{(w + e) / 2},{(s + n) / 2},{lo}",
            "minzoom": str(lo),
            "maxzoom": str(max(z[1] for _, z in parts)),
            "ftx_parts": json.dumps(
                [{"bbox": list(b), "zooms": list(z)} for b, z in parts]
            ),
        }
    )
    db = sqlite3.connect(path)
    try:
        mb.set_metadata(db, meta)
    finally:
        db.close()


#: Beside the staging folder while someone's new account waits to be copied to the
#: standby; ftx-join-copy.service removes it.
COPY_DUE = "copy-due"
#: The wizard's request to the root step, and the same file once that step has
#: taken it. A request made meanwhile waits under the first name.
REQUEST = "request.json"
WORKING = "request.working"
#: How long a second request waits for the root step to take the first.
REQUEST_WAIT_S = 5.0
#: How long the page waits to show a switch as it was just set (BB-192).
SWITCH_WAIT_S = 4.0
#: Held by every process putting a request in place (the wizard, the map
#: sync), so nothing but the root step's claim comes between the blocklist
#: merge's check and its replace (finding setup-5).
REQUEST_LOCK = "request.lock"


def claim_request(staging: Path) -> Path:
    """As root: take the waiting request, so nothing can replace or lose it."""
    working = staging / WORKING
    os.replace(staging / REQUEST, working)
    return working


def request_waiting(staging: Path) -> bool:
    """Whether the root step still has a request to take or to finish."""
    return any((staging / name).exists() for name in (REQUEST, WORKING))


@contextlib.contextmanager
def _request_lock(staging: Path) -> Iterator[None]:
    with (staging / REQUEST_LOCK).open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _waiting_blocklist(path: Path) -> bool:
    try:
        return set(json.loads(path.read_text())) == {"blocklist"}
    except (OSError, ValueError, TypeError):
        return False


#: BB-11: root steps whose failure only reached the journal, and what to say.
ROOT_STEPS = {
    "wifi-password": "The Wi-Fi password was not changed",
    "disconnect": "The phones were not disconnected",
    "places": "The places were not installed",
    "places_notes": "Places with notes were not changed",
    "internet": "The MULE was not connected to the internet",
    "reset": "Starting again after a lost mule",
}
NO_INTERNET = (
    "This MULE has no internet. Connect it under Internet on the setup page, then "
    "start again."
)
#: What anyone who joins or changes something here is told meanwhile.
HANDING_OVER = (
    "Another MULE is taking over as the main one. Try again in 5 minutes, on the same "
    "Wi-Fi."
)


def report_step(staging: Path, step: str, error: str | None) -> None:
    """As root: leave why a step failed for the host page, or clear it."""
    path = staging / f"failed-{step}.txt"
    if error is None:
        path.unlink(missing_ok=True)
    else:
        publish_record(path, error + "\n", public=True)


def failed_steps(staging: Path) -> list[str]:
    """Return what the administrator asked for that did not happen."""
    out = []
    for step, text in ROOT_STEPS.items():
        try:
            why = (staging / f"failed-{step}.txt").read_text("utf-8").strip()
        except FileNotFoundError:
            continue
        except OSError:
            why = "the reason could not be read"
        out.append(f"{text}: {why}")
    return out


def write_tak_map(conf: Path, on: object) -> None:
    """As root: keep the administrator's choice of the TAK-style browser map (B-111).

    The browser map reads it through /api/ftx/browser/access (ftx_browser_position).
    """
    if not isinstance(on, bool):
        raise ValueError("not a TAK-style map setting")
    publish_record(conf / TAK_MAP_FILE, json.dumps({"on": on}) + "\n", public=True)


def tak_map_on(conf: Path) -> bool:
    """Say whether the TAK-style browser map is on. Never chosen is off."""
    try:
        return json.loads((conf / TAK_MAP_FILE).read_text("utf-8")) == {"on": True}
    except (OSError, ValueError):
        return False


def tak_map_card(conf: Path, csrf: str) -> str:
    """Return the administrator page's switch for the TAK-style browser map."""
    on = tak_map_on(conf)
    token = f"<input type=hidden name=csrf value={csrf}>"
    return (
        f"<details><summary>TAK-style map: {'on' if on else 'off'}</summary>"
        "<p>When on, the map in people's browsers looks more like a TAK app: always "
        "dark, a north badge, your own name and place in a box, people as circles in "
        "their team colour, a short card when you tap someone, a list of people, and "
        "switches to hide people, points or lines.</p>"
        "<p class=hint>Only the browser map changes. ATAK, iTAK, WinTAK, TAK Aware and "
        "TAKX are not changed. People see it when they next open or reload the map. "
        "Nothing new is sent: your place shows only on your own screen.</p>"
        f"<form method=post action=tak-map>{token}"
        f"<button name=tak_map value={'off' if on else 'on'}>Turn the TAK-style map "
        f"{'off' if on else 'on'}</button></form></details>"
    )


def request_apply(
    staging: Path,
    wait_s: float = REQUEST_WAIT_S,
    clock: Callable[[], float] = time.monotonic,
) -> Callable[[dict[str, Any]], None]:
    """Return a function that asks the root apply unit to act.

    The unit is ftx-maps-apply.path.

    The request is linked into place whole, so the path unit never reads half a
    file and a second request never replaces one that is still waiting. The
    root step takes a request within moments (claim_request), so a second one
    waits briefly before it is refused. A blocklist replaces a waiting
    blocklist, which the wizard merged into it; the check and the replace are
    made under REQUEST_LOCK, so no other writer's request can arrive between
    them and be replaced instead.
    """

    def ask(req: dict[str, Any]) -> None:
        staging.mkdir(parents=True, exist_ok=True)
        dest = staging / REQUEST
        with tempfile.NamedTemporaryFile(dir=staging, mode="w") as tmp:
            json.dump(req, tmp)
            tmp.flush()
            os.fsync(tmp.fileno())
            until = clock() + wait_s
            while True:
                with _request_lock(staging):
                    if set(req) == {"blocklist"} and _waiting_blocklist(dest):
                        # The wizard merged the waiting list into this one.
                        merged = Path(f"{tmp.name}.merged")
                        os.link(tmp.name, merged)
                        os.replace(merged, dest)
                        break
                    try:
                        os.link(tmp.name, dest)
                        break
                    except FileExistsError as error:
                        if clock() >= until:
                            raise SetupError(
                                "Another setup action is pending."
                            ) from error
                time.sleep(0.1)
        sync_directory(staging)

    return ask


def file_sha256(path: Path) -> str:
    """SHA-256 of a file, read in 1 MiB blocks."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


#: The metadata each installed store's entry in the map list is built from.
MAP_LIST_KEYS = ("format", "minzoom", "maxzoom", "attribution")
#: The one file name a map's store has, beside its map id (ftx_render.py).
STORE_SUFFIX = ".mbtiles"


def mb_metadata(path: Path) -> dict[str, str]:
    """Read an MBTiles file's metadata table."""
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        return dict(db.execute("SELECT name, value FROM metadata"))


def apply(
    staging: Path,
    maps_dir: Path,
    conf: Path,
    mb: ModuleType,
    render: ModuleType,
    out_root: Path = Path("/"),
    restart: Callable[[], None] = lambda: None,
    req_path: Path | None = None,
) -> list[str]:
    """Carry out the request as root; return the maps now installed.

    A request adds stores from staging, removes named stores, or with
    ``replace`` makes the node's maps exactly the added set (an access node
    copying the host). An added map marked ``keep`` stays as installed, whatever
    staging holds under its id (a pull somebody left part-made), so the map sync
    need not copy the maps the node has. Every added store is validated as ATAK
    reads it before anything moves, and the map list is rebuilt from the stores'
    own metadata, so the renderer's store check cannot disagree with them.
    """
    import yaml  # the node's python3-yaml, as the renderer uses

    req_path = req_path or staging / REQUEST
    req = json.loads(req_path.read_text())
    dep_path, node_path = conf / "deployment.yml", conf / "node.yml"
    dep = yaml.safe_load(dep_path.read_text())
    remove = set(req.get("remove", []))
    added = []
    for a in req.get("add", []):
        mid = str(a["id"])
        if not render.MAP_ID_PATTERN.fullmatch(mid):
            raise SetupError(f"map id {mid!r} refused")
        store = (maps_dir if a.get("keep") else staging) / f"{mid}{STORE_SUFFIX}"
        problems = mb.validate(store)
        if problems:
            raise SetupError(f"{mid}: " + "; ".join(problems))
        # Read before anything moves: a store without its zooms was moved in
        # and then failed, leaving it installed but off the map list.
        meta = mb_metadata(store)
        lacking = [k for k in MAP_LIST_KEYS if k not in meta]
        if lacking:
            raise SetupError(f"{mid}: no {', '.join(lacking)} in its metadata")
        try:
            zooms = int(meta["minzoom"]), int(meta["maxzoom"])
        except ValueError as e:
            raise SetupError(f"{mid}: its zooms are not numbers") from e
        added.append((mid, str(a.get("title", mid)), meta, zooms, store))
    keep = [] if req.get("replace") else list(dep.get("maps") or [])
    entries = [m for m in keep if m["id"] not in remove | {a[0] for a in added}]
    maps_dir.mkdir(parents=True, exist_ok=True)
    for mid, title, meta, (min_zoom, max_zoom), store in added:
        if store.parent == staging:
            os.replace(store, maps_dir / f"{mid}{STORE_SUFFIX}")
        entries.append(
            {
                "id": mid,
                "title": title,
                "format": meta["format"],
                "min_zoom": min_zoom,
                "max_zoom": max_zoom,
                "attribution": meta["attribution"],
            }
        )
    current = {m["id"] for m in entries}
    for old in maps_dir.glob("*.mbtiles"):
        if old.stem not in current:
            old.unlink()
    dep["maps"] = entries
    tmp = dep_path.with_suffix(".yml.new")
    tmp.write_text(yaml.safe_dump(dep, sort_keys=False))
    os.replace(tmp, dep_path)
    render.check_map_stores(render.resolve_maps(dep), maps_dir)
    node = yaml.safe_load(node_path.read_text())
    rendered = staging / "render"
    shutil.rmtree(rendered, ignore_errors=True)
    render.render(dep, node, render.read_secrets(conf / "secrets.env"), rendered)
    for f in rendered.rglob("*"):
        rel = f.relative_to(rendered).as_posix()
        if f.is_file() and rel.startswith(("etc/fml-ftx/martin.yaml", "var/lib/")):
            dest = out_root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dest)
            dest.chmod(0o644)
    for old in (out_root / "var/lib/fml-ftx/www/sources").glob("*.xml"):
        if old.stem not in current:
            old.unlink()
    shutil.rmtree(rendered, ignore_errors=True)
    publish_manifest(maps_dir, entries)
    req_path.unlink()
    restart()
    return [m["id"] for m in entries]


def pull_recipe(map_id: str, path: Path) -> dict[str, Any] | None:
    """Return how to download a store again, from its id and metadata.

    An AOR pull names its stores <set>-imagery and <set>-topo (plan_maps), and
    ftx-mbtiles.py build records bounds and zooms in the store's metadata, so a
    node with internet can make the same store itself instead of copying it.
    """
    kind = map_id.rsplit("-", 1)[-1]
    source = {k: src for k, src, _ in AOR_MAPS}.get(kind)
    if source is None:
        return None
    try:
        meta = mb_metadata(path)
        bounds = [float(v) for v in meta["bounds"].split(",")]
        zooms = [int(meta["minzoom"]), int(meta["maxzoom"])]
        parts = json.loads(meta["ftx_parts"]) if "ftx_parts" in meta else None
    except (KeyError, ValueError, sqlite3.Error):
        return None
    if COPY_ONLY_KEY in meta:
        return None  # a node built from the recipe would lack the photos
    if not parts:
        return {"source": source, "bounds": bounds, "zooms": zooms}
    # A node from before parts reads only bounds and zooms: give it the deepest
    # part's box at every zoom, the store it made before, not the whole region
    # at every zoom, which would be many times the size.
    deepest = max(parts, key=lambda p: p["zooms"][1])
    return {
        "source": source,
        "bounds": [float(v) for v in deepest["bbox"]],
        "zooms": zooms,
        "parts": parts,
    }


def known_sums(manifest: Path) -> dict[tuple[str, int, int], str]:
    """Return each listed map's sum by its name, size and time of last change.

    Reading a map whole takes a Pi 4 about 30 s for each GB, and every takeover
    writes this list (BB-90). A list that cannot be read, or one from before it kept
    the times, gives none, so those maps are read again.
    """
    try:
        listed = json.loads(manifest.read_text("utf-8"))["maps"]
        return {
            (m["file"], m["size"], m["mtime_ns"]): m["sha256"]
            for m in listed
            if "mtime_ns" in m
        }
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def keep_maps_here(conf: Path, maps_dir: Path) -> list[str]:
    """Drop maps this node has no file of from its deployment; return their ids.

    A node that joins, or takes over, gets the host's list. The map server does not
    start while a listed file is missing, and the join stopped half way (BB-112).
    ``sync`` copies the maps later and lists them again.
    """
    import yaml

    path = conf / "deployment.yml"
    dep = yaml.safe_load(path.read_text())
    listed = list(dep.get("maps") or [])
    here = [m for m in listed if (maps_dir / f"{m['id']}{STORE_SUFFIX}").is_file()]
    if len(here) == len(listed):
        return []
    tmp = path.with_suffix(".yml.new")
    tmp.write_text(yaml.safe_dump({**dep, "maps": here}, sort_keys=False))
    shutil.copymode(path, tmp)
    os.replace(tmp, path)
    return [m["id"] for m in listed if m not in here]


def publish_manifest(maps_dir: Path, entries: list[dict[str, Any]]) -> None:
    """maps/manifest.json, which access nodes copy from (served at /maps/)."""
    files = []
    known = known_sums(maps_dir / "manifest.json")
    for e in entries:
        p = maps_dir / f"{e['id']}.mbtiles"
        recipe = pull_recipe(str(e["id"]), p)
        now = p.stat()
        same = (p.name, now.st_size, now.st_mtime_ns)
        files.append(
            {
                **e,
                "file": p.name,
                "size": now.st_size,
                "mtime_ns": now.st_mtime_ns,
                "sha256": known.get(same) or file_sha256(p),
                **({"pull": recipe} if recipe else {}),
            }
        )
    # The browser map lists "sources" when there are any (patch-ots-map.mjs): every
    # map but the add-ons, which nobody chooses. Other nodes copy all of "maps".
    shown = [m for m in files if not ftx_sharper.ADDON.fullmatch(str(m["id"]))]
    listed = {"maps": files} | ({"sources": shown} if shown != files else {})
    tmp = maps_dir / "manifest.json.new"
    tmp.write_text(json.dumps(listed, indent=1))
    os.replace(tmp, maps_dir / "manifest.json")


# --- an access node copying the host's maps -------------------------------------


def http_get(url: str, start: int = 0, timeout: float = 30) -> http.client.HTTPResponse:
    """Open url, asking for bytes from start onwards."""
    headers = {"Range": f"bytes={start}-"} if start else {}
    req = urllib.request.Request(url, headers=headers)  # noqa: S310 (the host, LAN)
    return urllib.request.urlopen(req, timeout=timeout)  # noqa: S310


#: SQLite's result codes for a file that is not a whole database, as a copy
#: from the host cut off part way is (sqlite.org/rescode.html: SQLITE_CORRUPT
#: "the database file has been corrupted", SQLITE_NOTADB "the file being
#: opened does not appear to be an SQLite database file").
BROKEN_STORE_CODES = frozenset({sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB})


def pull_from_source(
    mb: ModuleType, m: dict[str, Any], staging: Path, fetch: Callable[[str], bytes]
) -> bool:
    """Download one of the host's stores from its source over WAN; True if whole.

    A partial store is kept in staging and finished on the next run, as on
    the host (ftx-mbtiles.py build resumes). A file there that SQLite cannot
    read as a database, such as a copy from the host cut off part way, cannot
    be resumed: it is removed and the store built again from the start.
    """
    recipe = m["pull"]
    template, attribution = mb.SOURCES[recipe["source"]]
    parts = plan_parts(recipe, _box(recipe["bounds"]))
    path = staging / m["file"]
    try:
        stats = build_parts(mb, path, template, attribution, m["title"], parts, fetch)
    except sqlite3.DatabaseError as e:
        if getattr(e, "sqlite_errorcode", None) not in BROKEN_STORE_CODES:
            raise
        print(f"{m['file']}: {e}; removed and built again", file=sys.stderr)
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(f"{path}{suffix}").unlink(missing_ok=True)
        stats = build_parts(mb, path, template, attribution, m["title"], parts, fetch)
    return not stats["failed"] and not mb.validate(path)


#: The bearers a node may copy the host's maps over: the 2.4/5 GHz Wi-Fi mesh
#: radio or an Ethernet cable, never HaLow or LoRa (Program Owner, 2026-12-21,
#: FML-ADR-092). A store is up to the 25 GB card limit, which would hold a
#: HaLow link, and the traffic sharing it, for days.
MAP_COPY_BEARERS = frozenset({"wifi", "cable"})
#: Places may cross HaLow as well: 32 MB at most (ftx_places.MAX_BYTES), under
#: the 50 MB that may (Program Owner, 2026-12-22).
PLACE_COPY_BEARERS = MAP_COPY_BEARERS | {"halow"}
#: Bytes copied between checks that the path to the host is still one of those:
#: a route can move to HaLow part way through a copy when the Wi-Fi link drops.
ROUTE_CHECK_BYTES = 64 << 20
#: Where ftx_mesh.py, which runs as root every 10 s, writes the interface the
#: best route to the host leaves by. batman-adv's originator and translation
#: table dumps need CAP_NET_ADMIN (net/batman-adv/netlink.c, GENL_UNS_ADMIN_PERM),
#: which this process, user ftx-setup, does not have.
ROUTE_FILE = Path("/run/fml-ftx/route-to-host.json")
#: A route reading older than this is no reading: ftx_mesh.py has stopped.
ROUTE_MAX_AGE_S = 30.0
#: Why the last sync copied nothing, for a person to read (staging directory).
SYNC_WAITING = "sync-waiting.txt"
#: Which of the host's map entries the last sync refused, and why (staging).
SYNC_REFUSED = "sync-refused.txt"


class PathRefused(SetupError):
    """The route to the host is not one maps may be copied over."""


def host_bearer(
    route_file: Path = ROUTE_FILE,
    node_conf: Path = Path("/etc/fml-ftx/node.json"),
    sys_net: Path | None = None,
    now: Callable[[], float] = lambda: time.clock_gettime(time.CLOCK_BOOTTIME),
) -> str | None:
    """Return the bearer the best route to the host leaves by, or None.

    "cable" for the Ethernet uplink, the mesh radio's bearer ("wifi" or
    "halow") for a radio, and None when it cannot be said: no reading, one
    older than ROUTE_MAX_AGE_S, no route, or an interface that is neither. The
    reading's time is CLOCK_BOOTTIME, which a clock step does not move, and
    /run is empty after a reboot. Only the first hop is known: batman-adv
    shows a node its next hop, not the path beyond it.
    """
    try:
        reading = json.loads(route_file.read_text())
        node = json.loads(node_conf.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(reading, dict) or not isinstance(node, dict):
        return None
    taken = reading.get("boottime")
    if not isinstance(taken, (int, float)) or not 0 <= now() - taken <= ROUTE_MAX_AGE_S:
        return None
    interface = reading.get("interface")
    if not isinstance(interface, str) or not interface:
        return None
    if interface == node.get("uplink_interface"):
        return "cable"
    driver = (node.get("mesh_drivers") or {}).get(interface)
    if driver:  # what this node was set up with, whoever made it
        return "halow" if driver == ftx_hardware.HALOW else "wifi"
    for link in detect_mesh_links(sys_net or SYS_NET) or []:
        if link["interface"] == interface:
            return link["bearer"]
    return None


def check_path(
    route: Callable[[], str | None],
    staging: Path,
    waiting: str = SYNC_WAITING,
    what: str = "Maps",
    allowed: frozenset[str] = MAP_COPY_BEARERS,
) -> None:
    """Raise PathRefused, saying why in staging, unless maps may go this way.

    Places have their own note and may cross HaLow too (PLACE_COPY_BEARERS).
    """
    bearer = route()
    if bearer in allowed:
        return
    why = (
        f"the route to the host leaves by {bearer}"
        if bearer
        else "the route to the host is not known"
    )
    path, over = "a Wi-Fi mesh or cable path", "the Wi-Fi mesh or an Ethernet cable"
    if "halow" in allowed:
        path, over = "a path", "the Wi-Fi mesh, HaLow or an Ethernet cable"
    note = (
        f"Waiting for {path} to the host: {why}. {what} are copied only over {over} "
        "(FML-ADR-092); a part-copied map is kept and finished later.\n"
    )
    staging.mkdir(parents=True, exist_ok=True)
    (staging / waiting).write_text(note)
    raise PathRefused(note.strip())


def copy_checked(
    src: io.BufferedIOBase,
    dst: io.BufferedIOBase,
    route: Callable[[], str | None],
    staging: Path,
) -> None:
    """Copy src to dst, checking the path every ROUTE_CHECK_BYTES."""
    since = 0
    while chunk := src.read(1 << 20):
        dst.write(chunk)
        since += len(chunk)
        if since >= ROUTE_CHECK_BYTES:
            dst.flush()
            check_path(route, staging)
            since = 0


def refused_entry(m: object) -> str | None:
    """Why a host's manifest entry may not be copied, or None if it may.

    Its id is a map id and its file is that id's store, so the name staging
    writes is one only a map can have: not request.json, which the root step
    acts on, and nothing outside staging (finding setup-1).
    """
    import ftx_render  # python3-yaml, as apply's renderer; only when syncing

    if not isinstance(m, dict):
        return "not a map entry"
    mid, file = m.get("id"), m.get("file")
    if not isinstance(mid, str) or not ftx_render.MAP_ID_PATTERN.fullmatch(mid):
        return f"map id {mid!r} is not a map id"
    if file != mid + STORE_SUFFIX:
        return f"map {mid!r} names the file {file!r}, not {mid + STORE_SUFFIX!r}"
    return None


def sync(
    base: str,
    maps_dir: Path,
    staging: Path,
    request: Callable[[dict[str, Any]], None],
    opener: Callable[..., Any] = http_get,
    online: Callable[[], bool] = lambda: False,
    from_source: Callable[[dict[str, Any], Path], bool] | None = None,
    route: Callable[[], str | None] = lambda: None,
) -> bool:
    """Bring this node's maps to the host's set; True if anything changed.

    The Program Owner's rules: a node with normal internet downloads each map
    itself over WAN (2026-12-14); without it, it copies the host's store only
    over the Wi-Fi mesh or a cable, never HaLow (2026-12-21, FML-ADR-092).
    route() names the bearer the route to the host leaves by; it is asked
    before each store is copied and every ROUTE_CHECK_BYTES during it, and any
    other answer raises PathRefused with the part copied kept. A copy resumes
    with an HTTP range request and is checked against the host's SHA-256
    before the apply; a download is checked as ATAK reads it, since tiles
    fetched at another time need not match byte for byte. The sets are
    compared by map id, so a store made here is not copied again, and a map
    this node already has is asked for with ``keep``: apply leaves it where it
    is rather than having it copied into staging each time. An entry
    whose id is not a map id, or whose file is not that id's store, is
    refused, copied nowhere, and named in SYNC_REFUSED with the reason.
    """
    with opener(f"{base}/maps/manifest.json") as r:
        remote = json.loads(r.read())
    checked = [(m, refused_entry(m)) for m in remote["maps"]]
    remote["maps"] = [m for m, why in checked if why is None]
    refused = [why for _m, why in checked if why is not None]
    staging.mkdir(parents=True, exist_ok=True)
    if refused:
        note = "".join(f"Refused from the host's map list: {w}\n" for w in refused)
        (staging / SYNC_REFUSED).write_text(note)
        print(note, end="", file=sys.stderr)
    else:
        (staging / SYNC_REFUSED).unlink(missing_ok=True)
    local_path = maps_dir / "manifest.json"
    local = json.loads(local_path.read_text()) if local_path.exists() else {"maps": []}
    if [m["id"] for m in remote["maps"]] == [m["id"] for m in local["maps"]]:
        (staging / SYNC_WAITING).unlink(missing_ok=True)
        return False
    staging.mkdir(parents=True, exist_ok=True)
    have_here = {m["id"] for m in local["maps"]}
    use_wan = online()
    add = []
    for m in remote["maps"]:
        if m["id"] in have_here:
            add.append({"id": m["id"], "title": m["title"], "keep": True})
            continue
        if use_wan and from_source is not None and m.get("pull"):
            if not from_source(m, staging):
                raise SetupError(
                    f"{m['file']}: some tiles did not download over the internet; "
                    "the next run finishes it"
                )
            add.append({"id": m["id"], "title": m["title"]})
            continue
        dest = staging / m["file"]
        if dest.exists() and dest.stat().st_size >= m["size"]:
            if file_sha256(dest) == m["sha256"]:
                add.append({"id": m["id"], "title": m["title"]})
                continue
            dest.unlink()
        check_path(route, staging)
        have = dest.stat().st_size if dest.exists() else 0
        with opener(f"{base}/maps/{m['file']}", have) as r:
            if have and getattr(r, "status", 206) != 206:
                have = 0  # the server ignored the range: start over
            with dest.open("ab" if have else "wb") as f:
                copy_checked(r, f, route, staging)
        if file_sha256(dest) != m["sha256"]:
            dest.unlink()
            raise SetupError(f"{m['file']} did not match the host's checksum")
        add.append({"id": m["id"], "title": m["title"]})
    (staging / SYNC_WAITING).unlink(missing_ok=True)
    request({"add": add, "remove": [], "replace": True})
    return True


# --- one setup for every node: TAK host or client --------------------------------

#: The address plan every deployment made by the wizard uses: one /16, the host
#: at .1 and clients at .2 to .9 (ftx_render.py allows indexes 1 to 9). A
#: deployment needing another plan still has the deployment file.
DEFAULT_PREFIX = "10.77.0.0/16"
DEFAULT_DOMAIN = "ftx.lan"
#: Region profile; the only one this track has (regions/us-915).
DEFAULT_REGION = "us-915"
#: 2.4 GHz channel 6: one of the three that do not overlap (1, 6, 11).
DEFAULT_WIFI_CHANNEL = 6
#: WPA2 takes 8 to 63 characters; 20 random letters and digits is about 119
#: bits, typed once from the wizard's last page.
WIFI_PSK_LENGTH = 20
#: The Meshtastic channel key: 32 random bytes is AES-256, the longest the
#: firmware takes (channel.proto, psk).
MESHTASTIC_PSK_BYTES = 32
#: The mesh links' SAE passphrase. SAE resists offline guessing, so its
#: strength is against online tries; 16 of 32 symbols is 80 bits. It is typed
#: on a new node as part of its join code, so the symbols are capitals and
#: digits with none that read alike (no I, O, 0 or 1).
MESH_SAE_LENGTH = 16
JOIN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
#: Shortest administrator password the host page accepts.
MIN_ADMIN_PASSWORD = 12
#: How long a client's join request waits for the administrator's approval.
JOIN_REQUEST_S = 30 * 60
#: How often a joining node asks the host, with or without its page open (BB-48).
#: The waiting page used to be the only thing asking, every 5 s as it refreshed.
JOIN_POLL_S = 5.0
#: Digits in a node's join code. Six, typed by the administrator from the
#: joining node's own screen (audit, 2026-12-14).
JOIN_CODE_DIGITS = 6


def node_for(index: int, prefix: str = DEFAULT_PREFIX) -> dict[str, Any]:
    """Return the node file for this index: .1 is the host."""
    net = ipaddress.IPv4Network(prefix)
    return {
        "name": f"mule-{index}",
        "role": "authority" if index == 1 else "access",
        "index": index,
        "address": str(net.network_address + index),
        "ap_interface": "wlan0",
        "uplink_interface": "eth0",
    }


sys.path.insert(0, str(HERE))
import ftx_again  # noqa: E402
import ftx_before  # noqa: E402
import ftx_handover  # noqa: E402
import ftx_hardware  # noqa: E402
import ftx_join  # noqa: E402
import ftx_lend  # noqa: E402
import ftx_look  # noqa: E402
import ftx_operations  # noqa: E402
import ftx_operations_log  # noqa: E402
import ftx_operations_map  # noqa: E402
import ftx_operations_page  # noqa: E402
import ftx_own_package  # noqa: E402
import ftx_parts  # noqa: E402
import ftx_people  # noqa: E402
import ftx_person  # noqa: E402
import ftx_pick  # noqa: E402
import ftx_places  # noqa: E402
import ftx_points  # noqa: E402
import ftx_radio  # noqa: E402
import ftx_recordings  # noqa: E402
import ftx_sharper  # noqa: E402
import ftx_sharper_page  # noqa: E402
import ftx_start_page  # noqa: E402
import ftx_team  # noqa: E402
import ftx_unfinished  # noqa: E402
import ftx_video  # noqa: E402
import ftx_voice  # noqa: E402
import ftx_wan  # noqa: E402
from ftx_ap import (  # noqa: E402
    AP_OPEN,
    MAX_PASSWORD,
    MIN_PASSWORD,
    PasswordError,
    check_password,
)
from ftx_ap import apply_request as apply_password  # noqa: E402
from ftx_ap import read_env as read_env_file  # noqa: E402
from ftx_ap import serve as serve_password  # noqa: E402
from ftx_browser_position import TAK_MAP_FILE  # noqa: E402
from ftx_durable import publish_record, sync_directory  # noqa: E402

sys.path.insert(0, str(HERE.parents[1]))
from mule.sysfs import NETWORK_ROOT as SYS_NET  # noqa: E402
from mule.sysfs import network_modules  # noqa: E402


def detect_mesh_links(sys_net: Path = SYS_NET) -> list[dict[str, str]] | None:
    """List the radios that can link to another node, without selecting a channel.

    HaLow by its driver, Wi-Fi by what Linux says the adapter can do (B-28).
    """
    found = ftx_hardware.scan(sys_net)
    if found is None:
        return None
    return [
        {"interface": r.name, "bearer": "halow" if r.halow else "wifi"}
        for r in found.radios
        if r.halow or r.can_mesh()
    ]


def with_mesh_links(
    deployment: dict[str, Any],
    node: dict[str, Any],
    links: list[dict[str, str]] | None,
    render: ModuleType,
) -> tuple[dict[str, Any], str]:
    """Return the node with the links the renderer accepts, and why any were not.

    A HaLow HAT on a node whose deployment has no HaLow channel, or whose
    region profile does not permit HaLow, sets up without it rather than
    failing the whole setup.
    """
    if links is None:
        return node, "Could not read network interfaces. Check mesh setup manually."
    if not links:
        return node, ""
    selected: list[dict[str, str]] = []
    notes = []
    for link in links:
        label = {"halow": "HaLow", "wifi": "Wi-Fi"}.get(link["bearer"], "Mesh")
        if link["interface"] in (
            node.get("uplink_interface"),
            node.get("ap_interface"),
        ):
            notes.append(f"{label} left off: interface already assigned.")
            continue
        if sum(other["bearer"] == link["bearer"] for other in links) > 1:
            message = f"{label} left off: multiple candidates, check manually."
            if message not in notes:
                notes.append(message)
            continue
        try:
            render.check(deployment, {**node, "mesh_links": [*selected, link]})
        except render.DeploymentError as e:
            notes.append(f"{label} left off: {e}")
        else:
            selected.append(link)
    return ({**node, "mesh_links": selected} if selected else node), " ".join(notes)


def mesh_channel() -> int | None:
    """Return the region's channel for links by Wi-Fi: an adapter must have it."""
    render = _load("ftx_render", HERE / "ftx_render.py")
    region = render.load_region(DEFAULT_REGION)
    return (region.get("wifi") or {}).get("mesh_channel")


def sync_places(
    base: str,
    staging: Path,
    route: Callable[[], str | None],
    opener: Callable[..., Any] = http_get,
    folder: Path = ftx_places.FOLDER,
) -> None:
    """Copy the host's places if newer. Whatever goes wrong, maps still sync."""

    def check() -> None:
        check_path(route, staging, ftx_places.WAITING, "Places", PLACE_COPY_BEARERS)

    try:
        asked = ftx_places.sync(base, request_apply(staging), opener, check, folder)
    except PathRefused as e:
        print(e)
        return
    except Exception as e:
        print(f"places not copied: {e}", file=sys.stderr)
        return
    (staging / ftx_places.WAITING).unlink(missing_ok=True)
    print("places", "copied" if asked else "current")


#: How long a participant's TAK certificate lasts, as the host page offers it
#: (Program Owner, 2026-12-18: "the ability to set certificate life
#: (incremental windows of 3 days, 7 days, 1 month, 3 month, 6 month, 1 year,
#: no expiration)"). Value: days, or "none". A month is 30 days.
CERT_LIFETIMES = {
    "3": "3 days",
    "7": "7 days",
    "30": "1 month",
    "90": "3 months",
    "180": "6 months",
    "365": "1 year",
    # Short: a select is as wide as its longest option, and a longer one
    # overflowed a 320 px screen (setup_layout.py, 2026-12-18).
    "none": "No expiration (10 years)",
}
#: Preselected on the host page: covers a rehearsal a week before the exercise
#: and the exercise itself, and stops working within a month.
DEFAULT_CERT_LIFETIME = "30"


#: The LoRa frequency, fixed at setup: every radio must be on the same one
#: (ftx_radio.FREQUENCY_SLOT; Program Owner, 2026-12-25).
LORA_FREQUENCIES = {
    "public": "Public Meshtastic mesh (906.875 MHz)",
    "private": "Our own frequency (902.875 MHz)",
}
DEFAULT_LORA_FREQUENCY = "public"


def new_wifi_password(rand: Callable[[int], bytes] = os.urandom) -> str:
    """Return a Wi-Fi password nobody chose, without letters that look alike."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
    return "".join(alphabet[b % len(alphabet)] for b in rand(WIFI_PSK_LENGTH))


def host_config(
    exercise: str,
    ssid: str,
    admin_password: str,
    rand: Callable[[int], bytes] = os.urandom,
    halow: tuple[str, str] = ("", ""),
    cert_days: str = DEFAULT_CERT_LIFETIME,
    lora: str = DEFAULT_LORA_FREQUENCY,
    marking: str = "",
) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """Make a new deployment from the host page: deployment, node, secrets.

    Nobody types a passphrase or key: the Wi-Fi passphrase and the Meshtastic
    channel key are generated here and shown once on the last page.
    """
    exercise, ssid = exercise.strip(), ssid.strip()
    if not exercise or len(exercise) > 60:
        raise SetupError("give the exercise a name of up to 60 characters")
    if not 1 <= len(ssid.encode()) <= 32:
        raise SetupError("the Wi-Fi name must be 1 to 32 characters")
    if not ssid.isprintable():
        # ftx_render.check refuses it too, but only once everything is typed.
        raise SetupError(
            "the Wi-Fi name has a hidden character in it. Type it instead of pasting it"
        )
    if len(admin_password) < MIN_ADMIN_PASSWORD:
        raise SetupError(
            f"the administrator password must be at least {MIN_ADMIN_PASSWORD} "
            "characters"
        )
    if set("@:") & set(admin_password):
        # OpenTAKServer 1.8.4, PasswordValidator.py: "Passwords should not
        # include @ or : characters". Found only after the restart, it left a
        # host with no setup page to correct it on.
        raise SetupError("the administrator password cannot contain @ or :")
    if not admin_password.isprintable() or admin_password != admin_password.strip():
        # Kept as one line in ots-admin.env, which loses spaces at the ends.
        raise SetupError("the administrator password cannot start or end with a space")
    if cert_days not in CERT_LIFETIMES:
        raise SetupError("pick how long participants' certificates last")
    if lora not in LORA_FREQUENCIES:
        raise SetupError("pick a LoRa radio frequency from the list")
    psk = new_wifi_password(rand)
    channel = re.sub(r"[^A-Za-z0-9]", "", exercise.upper())[:11] or "FTX"
    deployment = {
        "name": exercise,
        "domain": DEFAULT_DOMAIN,
        "region": DEFAULT_REGION,
        "lan": {
            "prefix": DEFAULT_PREFIX,
            "authority_address": node_for(1)["address"],
        },
        "wifi": {"ssid": ssid, "channel": DEFAULT_WIFI_CHANNEL},
        "meshtastic": {
            "channel_name": channel,
            "frequency": lora,
            "relay_node_positions": True,
        },
        "maps": [],
        # ots_config.py --certificate-days: participants' certificates only;
        # the CA, the server and the gateways keep OpenTAKServer's 10 years.
        "tak": {
            "certificate_days": cert_days if cert_days == "none" else int(cert_days)
        },
        # Short enough to type in a node's join code (ftx_render.MESH_ID).
        "mesh_id": f"ftx-{rand(3).hex()}",
    }
    if marking:
        deployment["marking"] = marking
    channel, op_class = (x.strip() for x in halow)
    if channel or op_class:
        if not (channel.isdigit() and op_class.isdigit()):
            raise SetupError(
                "the HaLow channel and operating class are whole numbers, both "
                "or neither"
            )
        deployment["halow"] = {"channel": int(channel), "op_class": int(op_class)}
    import base64

    secrets_env = {
        "WIFI_PSK": psk,
        "MESHTASTIC_PSK": base64.b64encode(rand(MESHTASTIC_PSK_BYTES)).decode(),
        # The mesh links' SAE passphrase (backlog B-13), shared with every node.
        "MESH_SAE": "".join(
            JOIN_ALPHABET[b % len(JOIN_ALPHABET)] for b in rand(MESH_SAE_LENGTH)
        ),
        # The nodes' LoRa channel and heartbeat key (B-26), shared with every node.
        "NODES_KEY": base64.b64encode(rand(MESHTASTIC_PSK_BYTES)).decode(),
        "OTS_ADMIN_PASSWORD": admin_password,
    }
    return deployment, node_for(1), secrets_env


#: The marker that says this node has not been set up yet.
SETUP_MARKER = "setup-mode"
CONFIG_PENDING = "configure.pending"
CONFIG_FAILED = "configure.failed"
CONFIG_INSTALLING = "configure.installing"
#: Setup mode's own network, apart from DEFAULT_PREFIX.
SETUP_LAN = "10.78.0.0/16"
#: Why this node has no setup Wi-Fi, when no adapter can make one (B-28).
NO_SETUP_WIFI = "no-setup-wifi.txt"
SETUP_ADDRESS = "10.78.0.1"
#: The port cabled to the HaLow unit, as node_for() names it.
UPLINK_PORT = "eth0"
#: The batman-adv interface a client in setup mode joins the host over.
JOIN_MESH = "bat0"
#: In the staging directory: why the last try to reach the host failed.
UPLINK_ERROR = "uplink-error.txt"
#: networkd's files that last until the next restart (systemd.network(5)).
NETWORKD_RUNTIME = Path("/run/systemd/network")
JOIN_NETWORK_FILE = "05-ftx-join.network"
NMCLI = Path("/usr/bin/nmcli")
#: The wizard reads the host's join inputs. NodeRegistry.bundle limits
#: each response to the approved node's role (B-26, TBR-SEC-01).
JOIN_SECRETS = "join-secrets.env"
#: The header a standby presents to fetch the host's copy (ftx_replica.py).
REPLICA_HEADER = "X-FTX-Replica"
#: ftx_replica.MANIFEST, the first thing a standby asks for.
MANIFEST_NAME = "snapshot.json"
#: What ftx_replica.export writes to until the copy is whole.
COPY_BEING_MADE = "snapshot.tar.new"


def join_network(prefix: str = DEFAULT_PREFIX) -> ipaddress.IPv4Network:
    """Return the /24 joining clients take on the HaLow side (x.y.255.0/24).

    No node index and no DHCP slice uses it, so the host accepts node join
    requests only from it: a phone on the Wi-Fi gets its address elsewhere.
    """
    base = ipaddress.IPv4Network(prefix).network_address + (255 << 8)
    return ipaddress.IPv4Network(f"{base}/24")


def join_address(rand: Callable[[int], bytes] = os.urandom) -> str:
    """Return a temporary address in the deployment's subnet, with its prefix."""
    host = 2 + rand(1)[0] % 250
    addr = join_network().network_address + host
    return f"{addr}/{ipaddress.IPv4Network(DEFAULT_PREFIX).prefixlen}"


def join_network_file(address: str) -> str:
    """Return the networkd file that takes bat0 out of br0 while joining.

    Commands alone do not last: attaching the cable makes bat0 lose and gain
    carrier, and networkd then applies bat0's own file again, which puts it
    back in br0 and drops the address (virtual node, 2026-12-18). An address
    on a bridge port gets no replies, and the open setup Wi-Fi must not reach
    the host's network.
    """
    return (
        "# Written by ftx_setup.py while this node asks to join a TAK host.\n"
        "# systemd.network(5): the file that sorts first wins; /run is empty\n"
        "# after a restart.\n"
        f"[Match]\nName={JOIN_MESH}\n\n"
        f"[Network]\nAddress={address}\nLinkLocalAddressing=no\n"
    )


def uplink_for_join(*, mesh_exists: bool) -> list[list[str]]:
    """Return the commands that put a client in setup mode on the host's network.

    The host's uplink port is a batman-adv hard interface (FML-ADR-056,
    templates/uplink.network), which carries the exercise network only inside
    batman-adv (its one plain address is the administrator's link-local one,
    for SSH by cable), so the client speaks batman-adv on the cable too. The
    kernel module's default routing algorithm is BATMAN_IV, the one
    FML-ADR-053 selects and the host's bat0.netdev sets.
    Bridge loop avoidance goes off as in bat0.netdev; left on, the host did
    not answer for the first 10 s (network namespaces on a Pi 4, 2026-12-18).

    The setup-mode bat0 is replaced, not reused: as a port of br0 it has
    learned the phone that sets this node up, and announces it to the host.
    After the node restarted with its exercise identity, the host kept that
    phone under the old setup identity for about 200 s, and the phone lost 10
    to 90 percent of its replies from the host (BB-40, three virtual nodes,
    2026-12-18). A new bat0 has learned no phone.
    """
    ip = "/usr/sbin/ip"
    old = [[ip, "link", "delete", JOIN_MESH]] if mesh_exists else []
    return [
        *old,
        [ip, "link", "add", JOIN_MESH, "type", "batadv"],
        ["/usr/sbin/batctl", "meshif", JOIN_MESH, "bridge_loop_avoidance", "0"],
        ["/usr/bin/networkctl", "reload"],
        [ip, "link", "set", UPLINK_PORT, "up"],
        [ip, "link", "set", UPLINK_PORT, "master", JOIN_MESH],
        [ip, "link", "set", JOIN_MESH, "up"],
    ]


#: Where a node in setup mode keeps the mesh profile it joins the host by.
RADIO_JOIN_DIR = Path("/run/fml-ftx-join")
#: The service that keeps the mesh radio on while a new node joins by it.
RADIO_JOIN_UNIT = "ftx-radio-join"
SYSTEMD_RUN = "/usr/bin/systemd-run"


def join_code(deployment: dict[str, Any], mesh_sae: str) -> str | None:
    """Return what a new node types to reach this host by radio, or None.

    The mesh ID's six hex digits, the mesh passphrase in four groups of four
    and, where the deployment has HaLow, its channel and operating class:
    everything the node needs to join the 802.11s mesh. A deployment made
    before join codes (an older mesh ID or passphrase) has none.
    """
    render = _load("ftx_render", HERE / "ftx_render.py")
    mesh = render.mesh_id(deployment)
    if not (
        render.MESH_ID.fullmatch(mesh)
        and len(mesh_sae) == MESH_SAE_LENGTH
        and set(mesh_sae) <= set(JOIN_ALPHABET)
    ):
        return None
    parts = [mesh[4:].upper()] + [mesh_sae[i : i + 4] for i in range(0, 16, 4)]
    halow = deployment.get("halow") or {}
    if isinstance(halow.get("channel"), int) and isinstance(halow.get("op_class"), int):
        parts += [str(halow["channel"]), str(halow["op_class"])]
    return "-".join(parts)


def parse_join_code(code: str) -> dict[str, Any]:
    """Read a join code as typed: spaces and case do not matter."""
    parts = [p for p in re.split(r"[-\s]+", code.strip().upper()) if p]
    if len(parts) not in (5, 7) or not re.fullmatch(r"[0-9A-F]{6}", parts[0]):
        raise SetupError("That join code is not complete. Copy it from the host.")
    sae = "".join(parts[1:5])
    if len(sae) != MESH_SAE_LENGTH or not set(sae) <= set(JOIN_ALPHABET):
        raise SetupError("That join code is not right. Copy it from the host.")
    out: dict[str, Any] = {"mesh_id": f"ftx-{parts[0].lower()}", "sae": sae}
    if len(parts) == 7:
        if not (parts[5].isdigit() and parts[6].isdigit()):
            raise SetupError("That join code is not right. Copy it from the host.")
        out["halow"] = {"channel": int(parts[5]), "op_class": int(parts[6])}
    return out


def radio_join_commands(
    link: dict[str, str],
    code: dict[str, Any],
    region: dict[str, Any],
    *,
    mesh_exists: bool,
    out: Path = RADIO_JOIN_DIR,
) -> list[list[str]]:
    """Write the mesh profile a new node joins by; return the commands to join.

    The same profile every node renders (ftx_render.py, mesh-wifi.conf or
    mesh-halow.conf), from the join code and the region profile, so a radio
    the region does not permit stays off. Then the radio is a batman-adv
    interface of bat0, as the cable is in uplink_for_join(); the host's own
    radio is a bat0 member too (B-13). join_uplink() gives bat0 its address.
    """
    render = _load("ftx_render", HERE / "ftx_render.py")
    deployment = {"halow": code.get("halow") or {}}
    # resolve_mesh reads only the node's mesh links, and checks each against
    # the region profile and the deployment's HaLow channel.
    node = SimpleNamespace(mesh_links=[link])
    try:
        (settings,) = render.resolve_mesh(deployment, region, node)
    except render.DeploymentError as e:
        raise SetupError(str(e)) from e
    values = {
        "node_name": "joining",
        "mesh_id": code["mesh_id"],
        "sae": code["sae"],
        **settings,
    }
    halow = link["bearer"] == "halow"
    template = "mesh-halow.conf" if halow else "mesh-wifi.conf"
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    profile = out / f"wpa_supplicant-{link['interface']}.conf"
    fd = os.open(profile, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:  # carries the mesh passphrase
        f.write(render._fill(template, values))
    supplicant = "/usr/local/sbin/wpa_supplicant_s1g" if halow else "wpa_supplicant"
    iface = link["interface"]
    # The cable's steps with the radio in the cable's place, so the two ways
    # in stay the same: bat0, bridge loop avoidance off, networkd told first.
    steps = [
        [iface if arg == UPLINK_PORT else arg for arg in cmd]
        for cmd in uplink_for_join(mesh_exists=mesh_exists)
    ]
    ip = "/usr/sbin/ip"
    steps.insert(
        steps.index([ip, "link", "set", iface, "up"]),
        [ip, "link", "set", iface, "mtu", str(render.MESH_MTU[link["bearer"]])],
    )
    return [
        [supplicant, "-B", "-D", "nl80211", "-i", iface, "-c", str(profile)],
        *steps,
    ]


def join_uplink(
    staging: Path,
    run: Callable[..., Any] = subprocess.run,
    mesh_exists: bool | None = None,
    runtime: Path = NETWORKD_RUNTIME,
    nmcli: Path = NMCLI,
    *,
    port: str = UPLINK_PORT,
    steps: list[list[str]] | None = None,
) -> int:
    """As root: reach the host's network, or leave the reason for the page.

    By the cable, or by a mesh radio when ``port`` and ``steps`` name it
    (radio_join_commands()).
    """
    if mesh_exists is None:
        mesh_exists = (SYS_NET / JOIN_MESH).exists()
    runtime.mkdir(parents=True, exist_ok=True)
    out = runtime / JOIN_NETWORK_FILE
    out.write_text(join_network_file(join_address()), "utf-8")
    out.chmod(0o644)  # networkd reads it as its own user
    if nmcli.exists():
        # Raspberry Pi OS: in setup mode NetworkManager still runs this port.
        run([str(nmcli), "device", "set", port, "managed", "no"], check=False)
    report = staging / UPLINK_ERROR
    for cmd in steps or uplink_for_join(mesh_exists=mesh_exists):
        r = run(cmd, capture_output=True, text=True, check=False)
        if r.returncode != 0:
            reason = f"{' '.join(cmd[1:])}: {r.stderr.strip()}"
            report.write_text(reason + "\n", "utf-8")
            report.chmod(0o644)
            print(f"uplink not ready: {reason}", file=sys.stderr)
            return 1
    report.unlink(missing_ok=True)
    return 0


def node_identity(conf: Path, rand: Callable[[int], bytes] = os.urandom) -> str:
    """Return this node's identity: the one node.yml holds, else a new one."""
    import yaml

    try:
        held = (yaml.safe_load((conf / "node.yml").read_text()) or {}).get("identity")
    except (OSError, AttributeError, yaml.YAMLError):
        held = None
    # The pattern ftx_render.NODE_IDENTITY checks.
    if isinstance(held, str) and re.fullmatch(r"[0-9a-f]{6}", held):
        return held
    return rand(3).hex()


def write_conf(
    conf: Path, deployment: dict[str, Any], node: dict[str, Any], env: dict[str, str]
) -> None:
    """Write deployment.yml, node.yml and secrets.env (0600) into conf.

    The node keeps the identity it was first given, its mesh addresses
    (ftx_render.node_mac): a host and the standby that took over from it have
    one index, and with one set of addresses neither could see the other
    (BB-37, 2026-12-19).
    """
    import yaml

    node = {**node, "identity": node_identity(conf)}
    conf.mkdir(parents=True, exist_ok=True)
    publish_record(
        conf / "deployment.yml",
        yaml.safe_dump(deployment, sort_keys=False),
        public=True,
    )
    publish_record(
        conf / "node.yml", yaml.safe_dump(node, sort_keys=False), public=True
    )
    publish_record(conf / "secrets.env", "".join(f"{k}={v}\n" for k, v in env.items()))


def on_admin_cable(address: str) -> bool:
    """Whether a request comes by the administration cable (ADMIN_CABLE, B-39)."""
    try:
        return ipaddress.ip_address(address) in ADMIN_CABLE
    except ValueError:
        return False


def in_join_network(address: str) -> bool:
    """Whether an address is one a joining node takes on the HaLow side."""
    try:
        return ipaddress.ip_address(address) in join_network()
    except ValueError:
        return False


def on_setup_wifi(address: str) -> bool:
    """Whether a request comes from this node's own setup Wi-Fi (or itself).

    In setup mode the page answers nobody else: a client waiting to join also
    has an address on the HaLow side, where its unprotected "Make this the TAK
    host" button was reachable (audit, 2026-12-14).
    """
    try:
        a = ipaddress.ip_address(address)
    except ValueError:
        return False
    return a.is_loopback or a in ipaddress.IPv4Network(SETUP_LAN)


def setup_mode(
    conf: Path,
    rand: Callable[[int], bytes] = os.urandom,
    sys_net: Path = SYS_NET,
) -> dict[str, str]:
    """Put an unconfigured node into setup mode; return its setup Wi-Fi.

    The node is a host on its own: its uplink port is left out of the bridge
    (an interface name that matches nothing), so nodes in setup mode never meet
    each other's DHCP. Its Wi-Fi is open until the person provisioning it sets
    the password on the setup page (ftx_ap.py; Program Owner, 2026-12-18).
    """
    if any(
        (conf / name).exists()
        for name in (CONFIG_PENDING, CONFIG_FAILED, CONFIG_INSTALLING)
    ):
        raise SetupError("configuration in progress or interrupted")
    if (conf / "deployment.yml").exists() and not (conf / SETUP_MARKER).exists():
        raise SetupError("this node is already set up; nothing was changed")
    wifi = conf / "setup-wifi.txt"
    if (conf / SETUP_MARKER).exists() and wifi.exists():
        # Installing again (bootstrap.sh run twice) keeps the setup Wi-Fi the
        # deployer knows, and its password if one is set.
        kept = dict(
            line.split("=", 1) for line in wifi.read_text().splitlines() if "=" in line
        )
        return {"ssid": kept["SETUP_SSID"]}
    suffix = rand(2).hex().upper()
    # With a suffix: phones take two nodes with one Wi-Fi name for one network.
    ssid = f"{ftx_again.SETUP_WIFI} {suffix}"
    # The suffix is in the name because the mesh addresses come from it
    # (ftx_render.node_mac): nodes with one name cannot join a host together.
    deployment, node, env = host_config(
        f"FTX setup {suffix}", ssid, rand(16).hex(), rand
    )
    # A subnet apart from the deployment's, so a client in setup mode can reach
    # the host at 10.77.0.1 over its uplink port without its own address in the way.
    deployment["lan"] = {"prefix": SETUP_LAN, "authority_address": SETUP_ADDRESS}
    node["address"] = SETUP_ADDRESS
    env = {k: v for k, v in env.items() if k != "WIFI_PSK"}
    conf.mkdir(parents=True, exist_ok=True)
    node["uplink_interface"] = "setupnone0"
    found = ftx_hardware.scan(sys_net)
    plan = ftx_hardware.suggest(found) if found else None
    if plan and plan.phones:
        node["ap_interface"] = plan.phones
    no_wifi = conf / NO_SETUP_WIFI
    if plan and not plan.phones:
        # install.sh says it, with the ways to open the page without the Wi-Fi.
        publish_record(no_wifi, plan.notes[0] + "\n", public=True)
    else:
        no_wifi.unlink(missing_ok=True)
    publish_record(conf / SETUP_MARKER, "")
    publish_record(conf / AP_OPEN, "")
    write_conf(conf, deployment, node, {**env, "SETUP_OPEN_AP": "1"})
    publish_record(wifi, f"SETUP_SSID={ssid}\n")
    return {"ssid": ssid}


#: Tells the setup page whether a password is the Wi-Fi one, until the node is
#: configured (B-35). The page may not read the password itself, and forgets the
#: one it was given when it restarts. Salted and slow to guess from: 2**14, 8, 1
#: are RFC 7914's example for an interactive login.
WIFI_CHECK = "wifi-password.check"


def _wifi_digest(salt: bytes, password: str) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def note_wifi_password(conf: Path, password: str) -> None:
    """As root: leave the page a way to recognize the Wi-Fi password."""
    salt = os.urandom(16)
    text = f"{salt.hex()}:{_wifi_digest(salt, password).hex()}\n"
    publish_record(conf / WIFI_CHECK, text, public=True)


def is_wifi_password(conf: Path, password: str) -> bool:
    """Whether this is the Wi-Fi password set before; False if nothing says so."""
    try:
        salt, digest = (conf / WIFI_CHECK).read_text().strip().split(":")
        kept = bytes.fromhex(digest)
        return bool(kept) and hmac.compare_digest(
            _wifi_digest(bytes.fromhex(salt), password), kept
        )
    except (OSError, ValueError):
        return False


def configure(conf: Path, req: dict[str, Any]) -> None:
    """As root: write the wizard's chosen configuration and leave setup mode.

    A host keeps the Wi-Fi password set when it was provisioned, which the
    unprivileged page cannot read; a client brings the host's.
    """
    secrets_env = dict(req["secrets"])
    if not secrets_env.get("WIFI_PSK"):
        psk = read_env_file(conf / "secrets.env").get("WIFI_PSK")
        if not psk:
            raise SetupError("set the Wi-Fi password first")
        secrets_env = {"WIFI_PSK": psk, **secrets_env}
    write_conf(conf, req["deployment"], req["node"], secrets_env)
    if "team_marker" in req:
        ftx_team.write(conf, req["team_marker"])
    (conf / WIFI_CHECK).unlink(missing_ok=True)
    (conf / AP_OPEN).unlink(missing_ok=True)
    (conf / NO_SETUP_WIFI).unlink(missing_ok=True)
    (conf / SETUP_MARKER).unlink(missing_ok=True)
    sync_directory(conf)


#: The root step that applies the setup page's choice (ftx-maps-apply.service).
CONFIGURE_STEP = "configure"


def configure_failure(stage: str, err: BaseException) -> str:
    """Say where configuring stopped, for the page: no output that may hold secrets.

    From the installer only its own ``die`` lines (``install.sh: ...``), which
    are fixed text; otherwise the stage and the kind of error.
    """
    if isinstance(err, subprocess.CalledProcessError):
        said = [
            line.removeprefix("install.sh: ")
            for line in str(err.stderr or "").splitlines()
            if line.startswith("install.sh: ")
        ]
        return said[-1] if said else f"the installer stopped with code {err.returncode}"
    if isinstance(err, OSError) and err.strerror:
        return f"{stage}: {err.strerror}"
    return f"{stage}: {type(err).__name__}"


def retry_configuration(conf: Path, req: Path) -> int:
    """As root: try the failed configuration again, with the settings it had (BB-12).

    Only a person asks for this, from the page; a failure is never replayed by
    itself. The choice kept in configure.failed goes back to pending and the
    node back to setup mode, then the configuration runs as it did the first
    time. install.sh --configure applies the wizard's files, so a second run
    is the same as the first.
    """
    failed = conf / CONFIG_FAILED
    req.unlink(missing_ok=True)
    try:
        chosen = json.loads(failed.read_text("utf-8"))["chosen"]
    except (OSError, ValueError, KeyError, TypeError):
        print(
            "nothing to try again: the failed settings were not kept", file=sys.stderr
        )
        return 1
    publish_record(conf / CONFIG_PENDING, json.dumps(chosen))
    publish_record(conf / SETUP_MARKER, "")
    failed.unlink()
    sync_directory(conf)
    return apply_configuration(conf, req, chosen)


def apply_configuration(conf: Path, req: Path, chosen: dict[str, Any]) -> int:
    """Recover the root-owned input bundle only while still in setup mode."""
    pending = conf / CONFIG_PENDING
    failed = conf / CONFIG_FAILED
    installing = conf / CONFIG_INSTALLING
    stage = "writing the settings"
    try:
        if not (conf / SETUP_MARKER).exists() or failed.exists() or installing.exists():
            raise SetupError("configuration unavailable")
        if pending.exists():
            chosen = json.loads(pending.read_text())
        else:
            publish_record(pending, json.dumps(chosen))
        # The wizard owns staging. Only the private copy controls recovery.
        req.unlink(missing_ok=True)
        sync_directory(req.parent)
        configure(conf, chosen)
        # Never replay installer side effects automatically. The installer
        # clears this marker after flushing its output and before reboot.
        publish_record(installing, "")
        pending.unlink()
        sync_directory(conf)
        stage = "installing"
        cmd = ["/bin/bash", str(HERE / "install.sh"), "--configure"]
        # Its errors still reach the journal; the page gets only its own lines.
        done = subprocess.run(cmd, stderr=subprocess.PIPE, text=True, check=False)  # noqa: S603 - installed script, fixed arguments
        sys.stderr.write(done.stderr or "")
        if done.returncode:
            raise subprocess.CalledProcessError(
                done.returncode, cmd, stderr=done.stderr
            )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        subprocess.CalledProcessError,
    ) as e:
        if pending.exists() or installing.exists():
            # Kept private: the choice holds the passwords. A person can try
            # again with it from the page (retry_configuration).
            publish_record(failed, json.dumps({"chosen": chosen}))
            report_step(req.parent, CONFIGURE_STEP, configure_failure(stage, e))
            pending.unlink(missing_ok=True)
            installing.unlink(missing_ok=True)
            sync_directory(conf)
        req.unlink(missing_ok=True)
        sync_directory(req.parent)
        print("configuration refused or interrupted; check the node", file=sys.stderr)
        return 1
    report_step(req.parent, CONFIGURE_STEP, None)
    return 0


#: Accounts nginx refuses on the Marti API (8443), one regex a line. A blocked
#: account's certificate kept working there: OpenTAKServer 1.8.4's
#: verify_client_cert (blueprints/marti_api/marti_api.py) checks only the CA
#: signature, and /Marti/api/clientEndPoints checks nothing (lab, 2026-12-14).
#: Written by the root step, read by templates/nginx-ots.conf.
BLOCKED_MAP = "blocked-users.map"
RELOAD_PENDING = BLOCKED_MAP + ".pending"


def blocked_map(names: list[str]) -> str:
    """Return the nginx map lines that refuse these accounts' certificates.

    nginx's $ssl_client_s_dn is the subject "according to RFC 2253" (nginx
    ngx_http_ssl_module), and OpenTAKServer issues CN=<user name> only, so a
    whole common name is matched wherever it sits in the subject.
    """
    lines = ["# Written by ftx_setup.py: accounts blocked in the setup wizard."]
    for name in sorted(set(names)):
        if not USERNAME_PATTERN.fullmatch(name):
            raise SetupError(f"not a user name: {name!r}")
        lines.append(f'"~(^|,)CN={re.escape(name)}(,|$)" 1;')
    return "\n".join(lines) + "\n"


def blocked_names(conf: Path) -> set[str]:
    """Return the accounts the map file refuses now."""
    path = conf / BLOCKED_MAP
    if not path.exists():
        return set()
    found = re.findall(r"CN=((?:\\.|[^(,\\])+)\(,", path.read_text())
    return {n.replace("\\", "") for n in found}


def write_blocked(conf: Path, names: list[str], reload: Callable[[], object]) -> bool:
    """As root: write the map and reload nginx if it changed; return whether."""
    text = blocked_map(names)
    path = conf / BLOCKED_MAP
    marker = conf / RELOAD_PENDING
    if path.exists() and path.read_text() == text and not marker.exists():
        return False
    marker.touch()
    publish_record(path, text, public=True)
    reload()
    marker.unlink()
    sync_directory(conf)
    return True


#: Radio node ids the LoRa gateway drops (backlog B-18), one a line; written
#: by the root step, read by the gateway's --refused-radios.
REFUSED_RADIOS = "refused-radios.txt"
#: While this exists, the gateway sends pins in the iPhone app's form only.
PINS_IPHONE_ONLY = "pins-iphone-only"
#: The gateway's list of TAK users heard on LoRa in the last hour (--heard).
HEARD_FILE = Path("/var/lib/fml-ftx/gw/heard.json")
#: Written by OpenTAKServer's patched EUD handler (ftx_callsign.py).
CALLSIGN_REPORT = Path("/var/lib/fml-ftx/ots-reports/callsign-conflicts.json")
#: How far back the page looks for a clash, as the status page does.
CALLSIGN_WINDOW_S = 3600
#: Present only on the TAK host, which exports the standby's copy.
REPLICA_EXPORT_UNIT = "/etc/systemd/system/ftx-replica-export.service"
#: Seconds by which a phone may differ from the host before the page says so,
#: as ftx_status.py's clock row (BB-26).
CLOCK_DIFFERS_S = 5
#: What ftx_clock.py decided last about the host's clock (Program Owner,
#: 2026-12-18: time from the phones' clocks, no clock modules).
CLOCK_STATE = Path("/run/fml-ftx/clock.json")
#: An administrator's phone further out than this is refused as a typo or a
#: phone with no time at all, not a clock to follow.
CLOCK_LIMIT_S = 10 * 365 * 86400


#: What the host page says while no clock source has been recorded.
CLOCK_NOT_CHECKED = "not checked yet"


def clock_summary(path: Path = CLOCK_STATE) -> str:
    """Say in words where the host's clock came from, for the setup page."""
    try:
        state = json.loads(path.read_text("utf-8"))
        reason = str(state.get("reason") or "")
    except (OSError, ValueError, AttributeError):
        reason = ""
    return reason or CLOCK_NOT_CHECKED


def clock_keeps_itself(path: Path = CLOCK_STATE) -> bool:
    """Whether network time or enough agreeing phones check the host's clock.

    While they do, the setup page offers no button for it (Program Owner,
    2026-12-19: "a backend check rather than a user action").
    """
    try:
        state = json.loads(path.read_text("utf-8"))
        if state.get("network") is True:
            return True
        # Just set from the phones: they are compared again within a minute.
        stepped = state.get("source") == "phones" and state.get("action") == "step"
        return stepped or state.get("phones_offset") is not None
    except (OSError, ValueError, AttributeError):
        return False


#: A Meshtastic node id, as the gateway writes it (test/bench/fml-lora-gw.py).
NODE_ID = re.compile(r"![0-9a-f]{8}")


def refused_radios(conf: Path) -> set[str]:
    """Return the radio node ids the gateway refuses now."""
    path = conf / REFUSED_RADIOS
    if not path.exists():
        return set()
    words = (ln.split("#", 1)[0].strip() for ln in path.read_text().splitlines())
    return {w for w in words if NODE_ID.fullmatch(w)}


def write_refused(conf: Path, nodes: list[str]) -> None:
    """As root: write the refused radios; the gateway re-reads the file."""
    bad = [n for n in nodes if not NODE_ID.fullmatch(n)]
    if bad:
        raise SetupError(f"not a radio node id: {bad[0]!r}")
    path = conf / REFUSED_RADIOS
    text = "# Written by ftx_setup.py: radios refused in the setup wizard.\n" + "".join(
        f"{n}\n" for n in sorted(set(nodes))
    )
    # The standby checks the host's copy every 30 s; rewriting an unchanged
    # file each time would only wear the SD card.
    if path.is_file() and path.read_text() == text:
        return
    publish_record(path, text, public=True)


def write_pins_for(conf: Path, iphone_only: bool) -> None:
    """As root: choose whose pins go out on LoRa; the gateway looks each time."""
    path = conf / PINS_IPHONE_ONLY
    if iphone_only:
        publish_record(path, "Written by ftx_setup.py.\n", public=True)
    else:
        path.unlink(missing_ok=True)


def filling_note(row: dict[str, Any]) -> str:
    """Name someone whose radio fills the LoRa channel, and say what to change.

    The gateway counts each radio's packets over five minutes and marks a sender
    (``fills``) from about a tenth of the channel (lora_load.py, Senders). One
    iPhone sent 21 positions in 4 minutes on the bench, 45 % of the channel
    (2026-12-30).
    """
    fills = row.get("fills")
    if not isinstance(fills, dict):
        return ""
    try:
        packets, positions = int(fills["packets"]), int(fills.get("positions", 0))
        minutes = int(fills["minutes"])
        part = None if fills.get("part") is None else int(fills["part"])
    except (KeyError, TypeError, ValueError):
        return ""
    name = html.escape(str(row.get("callsign") or row.get("node", "A radio")))
    sent = f"{positions} positions" if positions else f"{packets} messages"
    share = "" if part is None else f", about {part} % of it"
    return (
        f"<p class=bad><b>{name}</b> fills the LoRa channel: {sent} in {minutes} "
        f"minute{'s' if minutes != 1 else ''}{share}. Everyone else's positions and "
        f"chat wait behind them. Ask {name} to come back to the Wi-Fi, or to close "
        "iTAK and use the Meshtastic app alone while away. Whether iTAK can send less "
        "often is not known yet. <b>Refuse</b> below stops this MULE relaying them, "
        "not their radio.</p>"
    )


def heard_radios(path: Path = HEARD_FILE) -> list[dict[str, Any]]:
    """Return the TAK users the gateway heard on LoRa, or none if unreadable."""
    try:
        rows = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(rows, list):
        return []
    return [
        r
        for r in rows
        if isinstance(r, dict) and NODE_ID.fullmatch(str(r.get("node", "")))
    ]


#: The LoRa gateway's environment, which has the meshtastic package (install.sh).
GW_PYTHON = "/opt/fml-ftx/gw-venv/bin/python"
#: Written by install.sh --configure from ftx_radio.py url: the channel as the
#: Meshtastic apps' share link. Holds the channel key, so 0640 root:ftx-setup.
CHANNEL_URL_FILE = "meshtastic-url.txt"
#: Where udev lists USB serial devices by a name that survives replugging.
SERIAL_BY_ID = Path("/dev/serial/by-id")


def radio_devices(by_id: Path = SERIAL_BY_ID) -> list[str]:
    """USB serial devices plugged into this node, by their stable name."""
    return sorted(str(p) for p in by_id.iterdir()) if by_id.is_dir() else []


def qr_svg(text: str) -> str | None:
    """Return the text as a QR code in SVG, or None without python3-qrcode."""
    try:
        import qrcode
        import qrcode.image.svg
    except ImportError:
        return None
    # With its own white background: on a dark page a camera sees nothing else.
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathFillImage)
    return img.to_string(encoding="unicode")


def gateway_radio(conf: Path | None) -> str | None:
    """Return the reserved path, empty if unassigned, None if unknown."""
    import yaml

    if conf is None:
        return None
    try:
        node = yaml.safe_load((conf / "node.yml").read_text())
    except (OSError, ValueError, yaml.YAMLError):
        return None
    if not isinstance(node, dict) or node.get("role") not in ("authority", "access"):
        return None
    dev = node.get("lora_device", "")
    return dev if isinstance(dev, str) else None


def reserved_radio(dev: str, gateway: str) -> bool:
    """Protect a gateway named by tty path or a by-id alias."""
    try:
        return bool(gateway) and Path(dev).resolve() == Path(gateway).resolve()
    except (OSError, RuntimeError):
        return True


def run_radio_tool(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """As root: run ftx_radio.py; only the radio's id is read from what it says."""
    return subprocess.run(  # noqa: S603 - fixed program
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        errors="replace",
        check=False,
        timeout=300,
    )


def set_up_radio(
    conf: Path,
    staging: Path,
    dev: str,
    devices: list[str],
    run: Callable[[list[str]], subprocess.CompletedProcess[str]],
) -> str:
    """As root: set up one radio, checked again here; return why not, or nothing."""
    gateway = gateway_radio(conf)
    said, why = "", ""
    if dev not in devices:
        why = "It was unplugged."
    elif gateway is None:
        why = "This MULE does not know which radio is its own."
    elif reserved_radio(dev, gateway):
        why = "That is this MULE's own radio. Leave it connected."
    else:
        cmd = [GW_PYTHON, str(HERE / "ftx_radio.py"), "configure", "--dev", dev]
        # Another firmware stops it once; asked again, it goes on (B-60).
        if not ftx_again.told_firmware(staging, dev):
            cmd.append("--pinned-only")
        try:
            done = run([*cmd, "--conf", str(conf)])
        except subprocess.TimeoutExpired:
            why = f"It did not answer in time. {ftx_again.RETRY}"
        except OSError:
            why = "This MULE's radio program is missing. Check its installation."
        else:
            # Only the radio's id is taken from this: it can hold radio data.
            said = done.stdout or ""
            if done.returncode == ftx_radio.OTHER_FIRMWARE:
                why = ftx_again.other_firmware(said, ftx_radio.FIRMWARE)
            elif done.returncode != 0:
                why = f"It did not take the settings. {ftx_again.RETRY}"
    ftx_again.finish(staging, dev, why, said)
    return why


class NodeRegistry:
    """The host's list of nodes: join requests, approvals and indexes.

    The Program Owner chose on 2026-12-14 that a node joins by approval in the
    wizard. A client asks with a random token and gets a six-digit code that
    only its own screen shows; the administrator approves by typing that code on
    the host's setup page, so a request made by anyone else cannot be the one
    approved (audit, 2026-12-14). Only then does the token fetch the deployment
    and its secrets. Each address keeps one waiting request.
    """

    def __init__(self, path: Path, clock: Callable[[], float] = time.time) -> None:
        """Load the registry kept at path, if any."""
        self.path, self.clock = path, clock
        self.lock = threading.Lock()
        self.data: dict[str, Any] = (
            json.loads(path.read_text()) if path.exists() else {"nodes": {}}
        )

    def _save(self, nodes: dict[str, Any]) -> None:
        """Expose a new approval only after persisting its private record."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        candidate = {**self.data, "nodes": nodes}
        publish_record(self.path, json.dumps(candidate, indent=1))
        self.data = candidate

    def request(self, origin: str = "") -> tuple[str, str]:
        """Record a join request from origin; return its token and its code.

        A newer request from the same address replaces its waiting one, so one
        address cannot fill the list and a node that asks again is not blocked.
        """
        with self.lock:
            nodes = self.data["nodes"].copy()
            for t in [
                t
                for t, n in nodes.items()
                if n["index"] is None and n.get("from") == origin
            ]:
                del nodes[t]
            token = secrets.token_urlsafe(24)
            code = f"{secrets.randbelow(10**JOIN_CODE_DIGITS):0{JOIN_CODE_DIGITS}d}"
            nodes[token] = {
                "code": code,
                "from": origin,
                "asked": self.clock(),
                "index": None,
            }
            self._save(nodes)
            return token, code

    def _discard_invalid_requests(self) -> None:
        """Under the registry lock, retire invalid waiting codes permanently."""
        now = self.clock()
        nodes = self.data["nodes"]
        invalid = [
            token
            for token, node in nodes.items()
            if node["index"] is None and not 0 <= now - node["asked"] < JOIN_REQUEST_S
        ]
        if invalid:
            remaining = nodes.copy()
            for token in invalid:
                del remaining[token]
            self._save(remaining)

    def known(self, token: str) -> bool:
        """Keep approved nodes and requests still inside the approval window."""
        with self.lock:
            self._discard_invalid_requests()
            return token in self.data["nodes"]

    def pending(self) -> list[tuple[str, float]]:
        """List the addresses waiting, newest first, as (address, asked)."""
        with self.lock:
            self._discard_invalid_requests()
            rows = [
                (n.get("from", ""), n["asked"])
                for n in self.data["nodes"].values()
                if n["index"] is None
            ]
        return sorted(rows, key=lambda r: -r[1])

    def approve(self, code: str) -> int:
        """Approve the waiting request whose code was typed; return its index."""
        typed = "".join(ch for ch in code if ch.isdigit())
        with self.lock:
            self._discard_invalid_requests()
            match = [
                token
                for token, n in self.data["nodes"].items()
                if n["index"] is None
                and len(typed) == JOIN_CODE_DIGITS
                and hmac.compare_digest(n["code"], typed)
            ]
            if len(match) != 1:
                raise SetupError(
                    "no MULE waiting shows that number; check it on the new MULE's "
                    "screen, or ask again from that MULE"
                )
            token = match[0]
            nodes = self.data["nodes"].copy()
            used = {n["index"] for n in nodes.values() if n["index"]}
            free = [i for i in range(2, 10) if i not in used]
            if not free:
                raise SetupError("this deployment already has nine nodes")
            nodes[token] = {**nodes[token], "index": free[0], "approved": self.clock()}
            self._save(nodes)
            return free[0]

    def approved(self) -> list[int]:
        """Return the numbers of the approved nodes, lowest first."""
        with self.lock:
            return sorted(
                int(n["index"]) for n in self.data["nodes"].values() if n["index"]
            )

    def remove(self, index: int) -> None:
        """Forget an approved node, so its number goes to the next one (BB-23).

        Its token stops fetching the deployment. What it already holds, the
        mesh and Wi-Fi passwords and for the standby the CA key, it keeps.
        """
        with self.lock:
            nodes = {t: n for t, n in self.data["nodes"].items() if n["index"] != index}
            if len(nodes) == len(self.data["nodes"]):
                raise SetupError(f"mule-{index} is not an approved node")
            self._save(nodes)

    def bundle(
        self, token: str, deployment: dict[str, Any], secrets_env: dict[str, str]
    ) -> dict[str, Any] | None:
        """Return what an approved client receives, or None until approved."""
        node = self.data["nodes"].get(token)
        if node is None or node["index"] is None:
            return None
        from ftx_render import join_secrets

        return {
            "deployment": deployment,
            "node": node_for(int(node["index"]), deployment["lan"]["prefix"]),
            "secrets": join_secrets(node["index"], secrets_env),
        }


# --- the pages ----------------------------------------------------------------

#: B-35: who gets each password, said wherever one is set.
WIFI_FOR = "Everyone in the exercise gets this one."
ADMIN_FOR = "Only for whoever runs the exercise. It controls this MULE."
#: BB-3: what the page says when one password is given for both.
REUSED_NOTE = (
    "use different passwords: everyone in the exercise gets the Wi-Fi one, and "
    "the administrator one controls this MULE"
)

#: The two password boxes of the Wi-Fi password form.
AP_PASSWORD_FIELDS = (
    f"<p class=hint>{WIFI_FOR} It is not the administrator password.</p>"
    f"<label>Wi-Fi password ({MIN_PASSWORD} to {MAX_PASSWORD} characters)"
    "<input name=password type=password autocomplete=new-password required>"
    "</label><label>Same password again<input name=password2 type=password "
    "autocomplete=new-password required></label>"
)

#: The area picker's deepest tiles, which the topographic source still serves.
PICKER_MAX_ZOOM = ftx_pick.TILE_ZOOM


#: The first setup's steps: the Wi-Fi password, host or client, the host's
#: details. A client's join replaces the third.
SETUP_STEPS = 3


def page(
    title: str,
    body: str,
    refresh: bool = False,
    *,
    step: int = 0,
    sub: str = "",
    link: str = "",
) -> bytes:
    """Build a whole HTML page; step, when given, is its place in the first setup."""
    meta = '<meta http-equiv="refresh" content="5">' if refresh else ""
    head = ""
    if step:
        bars = "".join(
            f"<span{' class=on' if n <= step else ''}></span>"
            for n in range(1, SETUP_STEPS + 1)
        )
        head = (
            f"<div class=steps>{bars}</div><p class=k>Step {step} of {SETUP_STEPS}</p>"
        )
    under = f"<p class=sub>{html.escape(sub)}</p>" if sub else ""
    return ftx_look.document(
        title, f"{head}<h1>{html.escape(title)}</h1>{under}{body}", head=meta, link=link
    ).encode()


def card(body: str, warn: bool = False) -> str:
    """One white card on the page."""
    return f'<div class="card{" warn" if warn else ""}">{body}</div>'


def _asked(age_s: float) -> str:
    """Say how long ago a MULE asked to join."""
    minutes = max(0, int(age_s // 60))
    return f"Asked {minutes} min ago" if minutes else "Asked just now"


def problem(note: str) -> str:
    """Say at the top of a page that something went wrong (note is escaped)."""
    if not note:
        return ""
    # The same words are a command's error, in lower case with no full stop.
    whole = note[0].upper() + note[1:] + ("" if note[-1] in ".?!" else ".")
    return f'<p class="note bad" role=alert>{html.escape(whole)}</p>'


def basemap_tile(
    z: int,
    x: int,
    y: int,
    online: Callable[[], bool],
    mb: ModuleType,
    local: Callable[[int, int, int], bytes | None],
) -> bytes | None:
    """Find a tile for the area picker: this node's maps, else the topo source."""
    # The page only asks for tiles inside the world down to its own zoom. Others
    # are refused here: a zoom of 64 overflowed sqlite and failed the request.
    if not (0 <= z <= PICKER_MAX_ZOOM and 0 <= x < 2**z and 0 <= y < 2**z):
        return None
    data = local(z, x, y)
    if data is not None:
        return data
    if not online():
        return None
    template, _ = mb.SOURCES["usgs-topo"]
    try:
        return mb.fetch_http(template.format(z=z, x=x, y=y), timeout=10)
    except (urllib.error.URLError, OSError):
        return None


def local_tile(maps_dir: Path) -> Callable[[int, int, int], bytes | None]:
    """Read a tile from the newest topographic store on this node, if any."""

    def read(z: int, x: int, y: int) -> bytes | None:
        stores = sorted(
            maps_dir.glob("*topo*.mbtiles"), key=lambda p: p.stat().st_mtime
        )
        for store in reversed(stores):
            with sqlite3.connect(f"file:{store}?mode=ro", uri=True) as db:
                row = db.execute(
                    "SELECT tile_data FROM tiles WHERE zoom_level=? AND "
                    "tile_column=? AND tile_row=?",
                    (z, x, (2**z - 1) - y),
                ).fetchone()
            if row:
                return bytes(row[0])
        return None

    return read


class _NoHostRedirect(urllib.request.HTTPRedirectHandler):
    """Keep setup and backup requests on the configured endpoint."""

    def redirect_request(self, *args: object) -> None:
        # urllib.request.HTTPRedirectHandler.redirect_request: "Return
        # a Request or None in response to a redirect." The default
        # handler follows eligible redirects, including for GET requests.
        return None


def host_opener(ctx: ssl.SSLContext) -> urllib.request.OpenerDirector:
    """Use a direct connection without following host redirects."""
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ctx),
        _NoHostRedirect(),
    )


def host_call(
    path: str,
    method: str = "GET",
    base: str = "https://10.77.0.1",
    *,
    token: str | None = None,
) -> tuple[int, Any]:
    """Call the host's node-join API from a client in setup mode.

    The client has no trust anchor for the host's certificate yet, so it is not
    verified. The approval code identifies the request to an administrator.
    It does not authenticate the host. Use only the controlled setup cable.
    """
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    opener = host_opener(ctx)
    req = urllib.request.Request(  # noqa: S310 - the host on the HaLow link
        base + path, data=b"" if method == "POST" else None, method=method
    )
    if token is not None:
        # TBR-SEC-01: keep the grant out of access logs and redirected requests.
        req.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        with opener.open(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as exc:
        if exc.code != 410:
            raise
        exc.close()
        return exc.code, None


def account_note(callsign: str, signed_up: dict[str, bool] | None) -> str:
    """Say when a name heard on LoRa has no account, or a blocked one.

    A hint, not proof: a radio states its own name (Program Owner, 2026-12-22:
    let them in, but flag it).
    """
    if signed_up is None:
        return ""
    active = signed_up.get(ftx_join.callsign_name(callsign))
    if active is None:
        return ", <b>Not signed up</b>"
    return "" if active else ", <b class=bad>account blocked</b>"


class Wizard:
    """The wizard's state, shared by every request."""

    def __init__(
        self,
        gate: Gate,
        mb: ModuleType,
        staging: Path,
        maps_dir: Path,
        admin_password: Callable[[], str],
        api: Callable[[], OtsApi],
        online: Callable[[], bool] = internet_ok,
        request: Callable[[dict[str, Any]], None] | None = None,
        join_throttle: Throttle | None = None,
        conf: Path | None = None,
        host: Callable[..., Any] = host_call,
        radios: Callable[[], list[str]] = radio_devices,
        heard: Callable[[], list[dict[str, Any]]] = heard_radios,
        replica_dir: Path = Path("/var/lib/fml-ftx/replica"),
        sys_net: Path = SYS_NET,
        clock: Callable[[], float] = time.time,
        clock_state: Path = CLOCK_STATE,
        callsign_report: Path = CALLSIGN_REPORT,
        join_poll_s: float = JOIN_POLL_S,
        places: Path = ftx_places.FOLDER,
    ) -> None:
        """Hold everything a request needs."""
        self.places = places
        #: The administrator's own TAK package, beside the wizard's records.
        self.own_package = staging.parent / "own-package"
        self.start_page = ftx_start_page.StartPage(
            places, parse_position, ftx_pick.show
        )
        self.finder = ftx_pick.Finder(parse_position, online)
        self.tiles = ftx_pick.Kept(ftx_pick.KEEP_TILES)
        #: What the Operations page shows, and the places an administrator sets.
        self.summary = ftx_operations.SUMMARY
        self.by_hand = ftx_operations.BY_HAND
        self.events = ftx_operations_log.LOG
        self.lately_online = ftx_pick.recent(online)
        self.places_fetch: ftx_places.Fetch | None = None
        self.clock, self.clock_state = clock, clock_state
        self.callsign_report = callsign_report
        self.conf, self.host, self.radios, self.heard = conf, host, radios, heard
        self.sys_net = sys_net
        self.parts = ftx_parts.Parts(
            staging, lambda: self.sys_net, radios, mesh_channel()
        )
        self.replica_dir = replica_dir
        self.holds = ftx_handover.HOLDS_FILE
        self.handover_state = ftx_handover.STATE_FILE
        self.changes = ftx_handover.Changes()
        #: The review a new Wi-Fi password was shown with, and that password.
        self.reset_shown = ("", "")
        self.registry = NodeRegistry(staging.parent / "nodes.json")
        self.joining: dict[str, Any] | None = None
        #: A join's steps, from its page and from the thread that finishes it
        #: when nobody has the page open (BB-48), one at a time.
        self.join_lock = threading.RLock()
        self.join_poll_s = join_poll_s
        self.join_stop = threading.Event()
        self.join_watch: threading.Thread | None = None
        #: The last join step's page, shown while the node is asking the host.
        self.join_shown: bytes | None = None
        #: What the page shows once the host approved, page open or not.
        self.joined: bytes | None = None
        self.gate, self.mb, self.staging, self.maps_dir = gate, mb, staging, maps_dir
        self.admin_password, self.api, self.online = admin_password, api, online
        self.request = request or request_apply(staging)
        self.join_throttle = join_throttle or Throttle(JOIN_LIMIT, JOIN_WINDOW_S)
        self.pull: Pull | None = None
        self.unfinished = ftx_unfinished.Unfinished(staging.parent)
        #: Held from the running check to the new pull's start, so two taps
        #: on Start cannot both pass the check (finding setup-3).
        self.pull_lock = threading.Lock()
        self.plan: dict[str, Any] | None = None
        self.sharper = ftx_sharper_page.SharperPage(
            staging,
            maps_dir,
            places,
            self.request,
            lambda: request_waiting(staging),
            online,
        )
        self.added: list[str] = []
        self.links = ftx_person.Links()
        self.sign_up = ftx_join.SignUp(staging.parent / "signup.json")
        self.sign_up_throttle = Throttle(ftx_join.ATTEMPTS, ftx_join.WINDOW_S)
        #: One file at a time: OpenTAKServer's authority is one set of files.
        self.making = threading.Lock()
        #: Forms already answered, so a second tap on Join gets the same link.
        self.answered: dict[str, str] = {}
        #: The Wi-Fi password set from this page since it started (BB-3). The
        #: stored one is readable by root only, so after a restart in setup mode
        #: the host form cannot compare.
        self.wifi_password: str | None = None

    # --- setup mode: one page on every node --------------------------------

    def in_setup_mode(self) -> bool:
        """Whether this node has not been set up yet."""
        return bool(self.conf and (self.conf / SETUP_MARKER).exists())

    def ap_open(self) -> bool:
        """Whether this new node's Wi-Fi still has no password."""
        return bool(
            self.conf and self.in_setup_mode() and (self.conf / AP_OPEN).exists()
        )

    def wifi_name(self) -> str:
        """Return the Wi-Fi this node broadcasts."""
        import yaml

        if self.conf is None:
            return ""
        dep = yaml.safe_load((self.conf / "deployment.yml").read_text())
        return str(dep["wifi"]["ssid"])

    def ap_password_page(self, note: str = "") -> bytes:
        """Ask for the one thing an open node accepts: its Wi-Fi password."""
        return page(
            "Set a Wi-Fi password",
            problem(note)
            + card(
                f"<p>Right now <b>{html.escape(self.wifi_name())}</b> has none.</p>"
                f"<form method=post action=ap-password>{AP_PASSWORD_FIELDS}"
                "<button class=primary>Save the password</button></form>"
            )
            + "<p class=hint>Your phone drops off. Join the Wi-Fi again with "
            "the new password to carry on.</p>",
            step=1,
        )

    def set_ap_password(self, form: dict[str, str]) -> bytes:
        """Ask the root step to set or change the Wi-Fi password."""
        try:
            pw = check_password(form.get("password", ""), form.get("password2", ""))
        except PasswordError as e:
            raise SetupError(str(e)) from e
        first = self.in_setup_mode()
        if not first and hmac.compare_digest(
            pw.encode(), self.admin_password().encode()
        ):
            raise SetupError(REUSED_NOTE)
        name = html.escape(self.wifi_name())
        self.request({"ap_password": pw})
        self.wifi_password = pw
        return page(
            "Password saved",
            card(
                f"<p>Join <b>{name}</b> again with the new password, then open "
                '<a href="./">this page</a> again.</p>'
                + (
                    ""
                    if first
                    else "<p>Everyone has to enter the new password. The other "
                    "nodes take it from this host within a few minutes, if "
                    "they can reach it and <b>Local CA trust</b> in the guide was "
                    "done; until then they keep the old one.</p>"
                    "<p>If the old password still works after a minute, nothing "
                    "changed: this page then says why.</p>"
                )
            ),
            step=1 if first else 0,
        )

    def setup_failed_page(
        self, can_retry: bool, note: str = "", *, retrying: bool = False
    ) -> bytes:
        """Say why configuring stopped, and offer to try again (BB-12)."""
        if retrying:
            return page(
                "Trying again",
                card(
                    "<p>This node is setting itself up again with the same "
                    "settings. This page shows how it went.</p>"
                ),
                refresh=True,
            )
        try:
            why = (self.staging / f"failed-{CONFIGURE_STEP}.txt").read_text("utf-8")
        except OSError:
            why = ""
        said = (
            f"It stopped at: {why.strip()}"
            if why.strip()
            else "No reason was recorded."
        )
        body = problem(note) + card(
            f"<h2>Setting up this MULE stopped</h2><p>{html.escape(said)}</p>"
            "<p>The settings you chose are kept. Nothing on the other MULEs "
            "changed.</p>"
            "<details><summary>For whoever looks after the MULE</summary>"
            "<p>The installer's full output is in the MULE's log: "
            "<code>journalctl -u ftx-maps-apply</code></p></details>",
            warn=True,
        )
        if can_retry:
            body += card(
                f'<form method=post action="{SETUP_PREFIX}retry-setup">'
                "<p>Fix the cause first if the reason says what it is, such as a "
                "full or failing memory card.</p>"
                "<button class=primary>Try again with the same settings</button>"
                "</form>"
            )
        else:
            body += card(
                "<p>To try again, join this MULE's setup Wi-Fi and open "
                "this page there.</p>"
            )
        return page("Setup stopped", body)

    def setup_home(self, note: str = "") -> bytes:
        """Choose TAK host or client, or show a client's join in progress."""
        if self.ap_open():
            return self.ap_password_page(note)
        if self.joined:
            return self.joined
        if self.joining:
            return self.setup_client_poll()
        return page(
            "What will this MULE do?",
            problem(note)
            + self.parts.summary()
            + "<a class=choice href=host><b>Start a new exercise</b>"
            "<span>For your first MULE. It becomes the main one.</span></a>"
            "<form method=post action=client><button class=choice>"
            "<b>Join by cable</b><span>For every other MULE. First connect it to the "
            "main MULE with an Ethernet cable.</span></button></form>"
            + (
                "<a class=choice href=radio-join><b>Join by radio</b>"
                "<span>For every other MULE, with no cable. You need the join code "
                "from the main MULE.</span></a>"
                if self.radio_link()
                else ""
            ),
            step=2,
        )

    def parts_page(self, note: str = "") -> bytes:
        """Show this node's radios and ports, and let each job be given to another."""
        if self.ap_open():
            return self.ap_password_page(note)
        return page("This node's parts", self.parts.form(note), step=2)

    def host_form_page(
        self, note: str = "", form: dict[str, str] | None = None
    ) -> bytes:
        """Ask for the TAK host's details, the last step of its first setup.

        ``form`` is what was typed before a refusal: all but the passwords is
        put back (BB-4).
        """
        if self.ap_open():
            return self.ap_password_page(note)
        typed = form or {}
        days = typed.get("cert_days", DEFAULT_CERT_LIFETIME)
        lifetimes = "".join(
            f"<option value={k}{' selected' if k == days else ''}>"
            f"{html.escape(v)}</option>"
            for k, v in CERT_LIFETIMES.items()
        )
        lora = typed.get("lora", DEFAULT_LORA_FREQUENCY)
        frequencies = "".join(
            f"<option value={k}{' selected' if k == lora else ''}>"
            f"{html.escape(v)}</option>"
            for k, v in LORA_FREQUENCIES.items()
        )
        extra = any(typed.get(k) for k in ("halow_channel", "halow_op_class"))
        extra = extra or typed.get("team") == "1"
        label = " checked" if typed.get("marking") else ""
        opened = " open" if extra or label or days != DEFAULT_CERT_LIFETIME else ""

        def put(name: str) -> str:
            return f'name={name} value="{html.escape(typed.get(name, ""))}"'

        return page(
            "Name the exercise",
            problem(note)
            + card(
                "<form method=post action=host>"
                f"<label>Exercise name<input {put('exercise')} required></label>"
                f"<label>Wi-Fi name<input {put('ssid')} required></label>"
                f"<p class=hint>{ADMIN_FOR} It is not the Wi-Fi password.</p>"
                "<label>Administrator password "
                f"({MIN_ADMIN_PASSWORD} or more characters)"
                "<input name=password type=password autocomplete=new-password "
                "required></label>"
                "<label>Same password again<input name=password2 type=password "
                "autocomplete=new-password required></label>"
                "<label>Long-range radio (LoRa) frequency"
                f"<select name=lora>{frequencies}</select></label>"
                "<p class=hint>On the public mesh, other people's Meshtastic radios "
                "nearby can carry your messages further, but cannot read them. "
                "Where it is busy, messages can be slower. Your own frequency "
                "is not shared with it. Every radio must use the one "
                "you pick, and it cannot be changed after setup.</p>"
                f"<details{opened}><summary>More options</summary>"
                "<p class=hint>Most people leave these as they are.</p>"
                "<label class=agree><input type=checkbox "
                f"name=marking value=yes{label}>"
                f"<span>Show {ftx_look.EXERCISE} at the top of every page and in the "
                "exported record. TAK apps do not show it.</span></label>"
                + ftx_team.setup_field(typed)
                + "<label>HaLow channel (empty unless you were given one)"
                f"<input {put('halow_channel')} inputmode=numeric></label>"
                f"<label>HaLow operating class (empty unless you were given "
                f"one)<input {put('halow_op_class')} "
                "inputmode=numeric></label>"
                "<label>How long phones stay signed up"
                f"<select name=cert_days>{lifetimes}</select></label>"
                "<p class=hint>After that, each person signs up again.</p></details>"
                "<button class=primary>Start the exercise</button></form>"
            )
            + '<p><a href="./">Back</a></p>',
            step=3,
        )

    def radio_link(self, halow: bool | None = None) -> dict[str, str] | None:
        """Return the mesh radio a new node joins by, preferring HaLow.

        halow: True only a HaLow radio, False only a Wi-Fi mesh radio. A bearer
        with two candidates is left out, as with_mesh_links leaves it out.
        """
        links = self.parts.links_now()
        for bearer in ("halow", "wifi"):
            if halow is not None and halow != (bearer == "halow"):
                continue
            found = [link for link in links if link["bearer"] == bearer]
            if len(found) == 1:
                return found[0]
        return None

    def radio_join_page(self, note: str = "") -> bytes:
        """Ask for the join code that takes a new node to the host by radio."""
        if self.ap_open():
            return self.ap_password_page(note)
        return page(
            "Type the join code",
            problem(note)
            + card(
                "<p>It is on the main MULE's setup page, under <b>MULEs</b>.</p>"
                "<form method=post action=radio-join>"
                "<label>Join code<input name=code autocomplete=off "
                "autocapitalize=characters spellcheck=false required></label>"
                "<button class=primary>Join by radio</button></form>"
            )
            + "<p class=hint>Next, this MULE shows a six-digit number. You type it "
            "on the main "
            'MULE to let this one in.</p><p><a href="./">Back</a></p>',
            step=3,
        )

    def setup_radio_join(self, form: dict[str, str]) -> bytes:
        """Join the host's mesh with the code typed, then ask to join."""
        code = parse_join_code(form.get("code", ""))
        link = self.radio_link(halow=True if "halow" in code else False)
        if link is None:
            raise SetupError(
                "This node has no single mesh radio of the kind the code is for. "
                "Join by cable instead."
            )
        self.request({"radio_join": {"code": form["code"], **link}})
        self.joining = {"token": None, "code": None, "tries": 0}
        self.join_shown = None
        self.watch_join()
        return self.setup_client_poll()

    def setup_host(self, form: dict[str, str]) -> bytes:
        """Make this node the host of a new deployment."""
        pw = form.get("password", "")
        if pw != form.get("password2", ""):
            raise SetupError("the two passwords do not match")
        if (
            self.wifi_password
            and hmac.compare_digest(pw.encode(), self.wifi_password.encode())
        ) or is_wifi_password(self.conf, pw):
            raise SetupError(REUSED_NOTE)
        deployment, node, env = host_config(
            form.get("exercise", ""),
            form.get("ssid", ""),
            pw,
            halow=(form.get("halow_channel", ""), form.get("halow_op_class", "")),
            cert_days=form.get("cert_days", DEFAULT_CERT_LIFETIME),
            lora=form.get("lora", DEFAULT_LORA_FREQUENCY),
            marking=ftx_look.EXERCISE if form.get("marking") else "",
        )
        node, note = with_mesh_links(
            deployment, self.parts.apply(node), self.parts.links(), self.render()
        )
        team = ftx_team.chosen({"team": form.get("team", "0")})
        # The root step adds the Wi-Fi password this node already has.
        env = {k: v for k, v in env.items() if k != "WIFI_PSK"}
        self.request(
            {
                "configure": {
                    "deployment": deployment,
                    "node": node,
                    "secrets": env,
                    "team_marker": team,
                }
            }
        )
        halow = f"<p class=bad>{html.escape(note)}</p>" if note else ""
        if node.get("mesh_links"):
            names = ", ".join(
                html.escape(link["interface"]) for link in node["mesh_links"]
            )
            halow += f"<p>Mesh configured for {names}. Check status after reboot.</p>"
        return page(
            "Setting up the main MULE",
            card(
                "<p>The MULE is configuring itself and will restart in a few "
                "minutes. Then join this Wi-Fi and open "
                f"<b>https://{ftx_look.WEB}/setup/</b>, "
                "signed in with your administrator password, to pick the area and "
                "approve other MULEs.</p>"
                f"<p>Wi-Fi <b>{html.escape(deployment['wifi']['ssid'])}</b>, with "
                "the Wi-Fi password this MULE already has. You can change it later "
                "on this setup page.</p>" + halow
            ),
        )

    def render(self) -> ModuleType:
        """Return the configuration renderer, which decides what a node may run."""
        return _load("ftx_render", HERE / "ftx_render.py")

    def setup_client_start(self) -> bytes:
        """Reach the host over the uplink and ask to join."""
        _, plan = self.parts.look()
        self.request({"uplink": True, **({"port": plan.cable} if plan.cable else {})})
        self.joining = {"token": None, "code": None, "tries": 0}
        self.join_shown = None
        self.watch_join()
        return self.setup_client_poll()

    def watch_join(self) -> None:
        """Keep asking the host until the join ends, page open or not (BB-48)."""
        if self.join_watch is not None and self.join_watch.is_alive():
            return

        def run() -> None:
            while not self.join_stop.wait(self.join_poll_s):
                with self.join_lock:
                    if self.joining is None:
                        return
                    try:
                        self.setup_client_poll()
                    except Exception as e:  # keep asking; the page can step it too
                        print(f"join step failed: {type(e).__name__}", file=sys.stderr)

        self.join_watch = threading.Thread(target=run, name="join", daemon=True)
        self.join_watch.start()

    def setup_client_poll(self) -> bytes:
        """One step of a client's join: ask, then wait for approval."""
        if not self.join_lock.acquire(blocking=False):
            if self.join_shown:  # the node is asking now: show its last answer
                return self.join_shown
            self.join_lock.acquire()
        try:
            if self.joined:
                return self.joined
            self.join_shown = self._join_step()
            return self.join_shown
        finally:
            self.join_lock.release()

    def _join_step(self) -> bytes:
        j = self.joining or {}
        j["tries"] = j.get("tries", 0) + 1
        try:
            if not j.get("token"):
                status, body = self.host("/setup/node/request", "POST")
                j["token"], j["code"] = body["token"], body["code"]
            status, body = self.host("/setup/node/status", token=j["token"])
        except (OSError, ValueError, KeyError, TypeError):
            try:
                reason = (self.staging / UPLINK_ERROR).read_text("utf-8").strip()
            except OSError:
                reason = ""
            failed = (
                f"The link to the main MULE did not start: {reason}" if reason else ""
            )
            return page(
                "Looking for the main MULE",
                problem(failed)
                + card(
                    "<p>No answer yet. Check the cable or the join code, and that "
                    "the main MULE is set up. This page tries again every 5 "
                    "seconds.</p>"
                ),
                refresh=True,
                step=3,
            )
        if status == 410:
            self.joining = None
            return self.setup_home(
                "This request expired or was replaced. Check the main MULE clock, "
                "then choose Join by cable or by radio for a new code."
            )
        if status == 200 and body:
            body["node"], note = with_mesh_links(
                body["deployment"],
                self.parts.apply(body["node"]),
                self.parts.links(),
                self.render(),
            )
            self.request({"configure": body})
            self.joining = None
            self.joined = page(
                "Joined",
                card(
                    "<p>Approved. This MULE is configuring itself and will restart "
                    "in a few minutes as part of "
                    f"<b>{html.escape(str(body['deployment']['name']))}</b>, Wi-Fi "
                    f"<b>{html.escape(str(body['deployment']['wifi']['ssid']))}</b>."
                    "</p>" + (f"<p class=bad>{html.escape(note)}</p>" if note else "")
                )
                + card(
                    ftx_again.way_back(
                        ftx_look.WEB,
                        str(body["deployment"]["wifi"]["ssid"]),
                    )
                    + "<p>There you can set up another MULE, or radios.</p>"
                ),
                step=3,
            )
            return self.joined
        return page(
            "Waiting for approval",
            card(
                f"<p class=code>{html.escape(str(j['code']))}</p>"
                "<p>Remember this number. Type it on the main MULE's setup page, under "
                "<b>Needs you</b> or <b>Set up another MULE</b>.</p><p>The MULE "
                "finishes the join by itself once it is approved, so this page can "
                "be closed.</p>"
            )
            + card(ftx_again.way_back(ftx_look.WEB)),
            refresh=True,
            step=3,
        )

    # --- on the host: nodes asking to join ----------------------------------

    def node_request(self, origin: str) -> dict[str, str]:
        """Record a client's request to join; return its token and code."""
        token, code = self.registry.request(origin)
        return {"token": token, "code": code}

    def node_status(self, token: str) -> tuple[int, dict[str, Any] | None]:
        """Return 410 for a retired request, 202 while waiting, 200 on approval."""
        import yaml

        if self.conf is None:
            return 404, None
        if not self.registry.known(token):
            return 410, None
        deployment = yaml.safe_load((self.conf / "deployment.yml").read_text())
        env = {}
        for line in (self.conf / JOIN_SECRETS).read_text().splitlines():
            k, _, v = line.partition("=")
            if k:
                env[k.strip()] = v.strip()
        bundle = self.registry.bundle(token, deployment, env)
        return (200, bundle) if bundle else (202, None)

    def replica_file(self, name: str, token: str) -> Path | None:
        """Return a file of the host's standby copy for the standby node (B-26)."""
        if self.conf is None:
            return None
        expected = ""
        for line in (self.conf / JOIN_SECRETS).read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "REPLICA_TOKEN":
                expected = v.strip()
        replica = _load("ftx_replica", HERE / "ftx_replica.py")
        try:
            return replica.serve(name, token, expected, self.replica_dir)
        except PermissionError:
            # BB-38: after a takeover the copy this node pulled as standby is
            # root's, until its own first export replaces it.
            return None

    def _backup_html(self, csrf: str) -> str:
        """Show the B-26 host export record and what the standby says it holds."""
        _, status = self._backup_state()
        return (
            f"<h3>Backup MULE</h3><p>{status}</p>{self._receipt_html()}"
            f"{self._handover_html(csrf)}"
        )

    def _receipt_html(self) -> str:
        """Say whether the standby holds the newest copy, by its own word."""
        has = ftx_handover.standby(self.holds)
        if has.age > ftx_handover.STANDBY_S:
            return (
                "<p><b>No backup MULE is copying this one.</b> None has asked for a "
                "copy in the last 2 minutes.</p>"
            )
        if self._copy_coming() or has.copy != self._newest_copy():
            return "<p>The backup MULE is fetching the newest copy.</p>"
        if has.missing:
            return (
                f"<p>The backup MULE holds the newest copy, but not {has.missing} "
                f"files "
                "that people sent. Files over 50 MB need the Wi-Fi mesh or a cable "
                "between the MULEs.</p>"
            )
        return (
            '<p><span class="dot ok"></span>The backup MULE holds the newest copy '
            f"(it said so {int(has.age)} s ago). The backup MULE can be switched "
            f"off, for "
            "example to swap its battery. Until it is back, nothing takes over from "
            "this MULE.</p>"
        )

    def _copy_coming(self) -> bool:
        """Whether a copy newer than the last one is due or being made."""
        return (
            (self.staging.parent / COPY_DUE).exists()
            or request_waiting(self.staging)
            or (self.replica_dir / COPY_BEING_MADE).exists()
        )

    def _newest_copy(self) -> str | None:
        """Return the SHA-256 of the copy this host last wrote."""
        try:
            record = json.loads((self.replica_dir / MANIFEST_NAME).read_text())
            return str(record["sha256"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def handover_refused(self) -> str:
        """Return why the host cannot be handed over now, or an empty string."""
        if ftx_handover.under_way(self.handover_state):
            return "A handover is under way"
        if request_waiting(self.staging):
            return "A setup action is pending"
        radio = bool(self.conf and gateway_radio(self.conf))
        return ftx_handover.cannot(radio, ftx_handover.standby(self.holds).age)

    def _handover_html(self, csrf: str) -> str:
        """Offer to hand the host over, or say what stands in the way."""
        if ftx_handover.under_way(self.handover_state):
            return (
                "<h3>Handing over</h3><p>The backup MULE is taking over. This page "
                "stops "
                "for about 3 minutes. Then open it again: it comes from the new "
                "main MULE, "
                "and says when this MULE can be switched off.</p>"
            )
        if why := self.handover_refused():
            return (
                "<h3>Hand over to the backup MULE</h3>"
                f"<p class=hint>Not possible now. {html.escape(why)}.</p>"
            )
        return (
            "<h3>Hand over to the backup MULE</h3><p class=hint>To switch this MULE "
            "off, "
            "for example to swap its battery.</p>"
            "<form method=post action=review-handover>"
            f"<input type=hidden name=csrf value={csrf}>"
            "<button>Review handover</button></form>"
        )

    def hand_over(self) -> str:
        """Ask the root step to hand the host over."""
        if why := self.handover_refused():
            raise SetupError(f"Not handed over. {why}.")
        self.request({"handover": True})
        return (
            "Handover requested. This page stops for about 3 minutes. Then open it "
            "again. If this MULE is still the main MULE, it says why."
        )

    def review_reset(self, csrf: str, review: str, note: str = "") -> bytes:
        """Show the new Wi-Fi password before anything changes: later is too late."""
        _, wifi = self.reset_shown
        self.reset_shown = (review, wifi or new_wifi_password())
        return reset_page(csrf, review, self.wifi_name(), self.reset_shown[1], note)

    def start_over(self, form: dict[str, str]) -> bytes:
        """Ask the root step to start again with new secrets (ftx_reset.py)."""
        password, (review, wifi) = form.get("password", ""), self.reset_shown
        if not wifi or review != form.get("review"):
            raise SetupError("Nothing changed. Open the review again")
        if form.get("noted") != "yes":
            raise SetupError("Nothing changed. Write the Wi-Fi password down first")
        if password != form.get("password2", ""):
            raise SetupError("Nothing changed. The two passwords do not match")
        if hmac.compare_digest(password.encode(), self.admin_password().encode()):
            raise SetupError("Nothing changed. The lost mule has that password")
        # Its rules for a password, here where they can still be corrected.
        host_config("check", "check", password)
        self.request({"reset": {"password": password, "wifi": wifi}})
        self.reset_shown = ("", "")
        return page(
            "Starting again",
            card(
                "<p>This mule saves the record first, then restarts with everything "
                "new. Allow 10 minutes.</p><p>Then join <b>"
                f"{html.escape(self.wifi_name())}</b> with the new Wi-Fi password and "
                'open <a href="./">this page</a> again.</p><p>If the old Wi-Fi '
                "password still works after 10 minutes, nothing changed: this page "
                "then says why.</p>"
            ),
        )

    def _backup_state(self) -> tuple[bool, str]:
        """Whether the host's export record is usable, and the sentence for it."""
        replica = _load("ftx_replica", HERE / "ftx_replica.py")
        folder = self.replica_dir
        try:
            record = json.loads((folder / replica.MANIFEST).read_text())
            number, created = replica.snapshot_order(record)
            size = record.get("size")
            digest = record.get("sha256")
            now = self.gate.clock()
            # Read metadata only. The standby verifies the full archive.
            if (
                number != replica.epoch(folder.parent)
                or not math.isfinite(now)
                or created > now
                or type(size) is not int
                or size <= 0
                or (folder / replica.SNAPSHOT).stat().st_size != size
                or not isinstance(digest, str)
                or not re.fullmatch(r"[a-f0-9]{64}", digest)
            ):
                raise ValueError("unusable local export record")
            stamp = datetime.fromtimestamp(created, UTC)
            return True, (f"Last copy made at <b>{stamp:%Y-%m-%d %H:%M:%S UTC}</b>.")
        except (OSError, ValueError, OverflowError, SystemExit):
            # epoch() stops command-line operations on an unreadable counter.
            return False, (
                "<b class=bad>No copy for the backup MULE yet.</b> One is made "
                "every five "
                "minutes. If this stays, check this MULE's clock and free space."
            )

    def join_code(self) -> str | None:
        """Return the code a new node types to join this host by radio, if any."""
        import yaml

        if self.conf is None:
            return None
        try:
            dep = yaml.safe_load((self.conf / "deployment.yml").read_text("utf-8"))
            sae = read_env_file(self.conf / JOIN_SECRETS).get("MESH_SAE", "")
        except (OSError, ValueError, yaml.YAMLError):
            return None
        return join_code(dep if isinstance(dep, dict) else {}, sae)

    def _join_code_html(self) -> str:
        """Show that code on the host page, or how to join without one."""
        if self.conf is None:
            return ""
        code = self.join_code()
        if code is None:
            return (
                "<h3>Join by cable only</h3><p class=hint>This exercise was set up "
                "before join codes. Connect a new MULE to this one with an Ethernet "
                "cable.</p>"
            )
        return (
            f"<h3>Join code</h3><p class=joincode>{html.escape(code)}</p>"
            "<p class=hint>A new MULE needs it to join by radio. Keep it private, like "
            "the Wi-Fi password. You still approve each MULE.</p>"
        )

    def _nodes_html(self, csrf: str) -> str:
        waiting = self.registry.pending()
        if not waiting:
            return ""
        now = self.registry.clock()
        rows = "".join(
            f"<li>{_asked(now - asked)} "
            f"(address {html.escape(origin or 'unknown')})</li>"
            for origin, asked in waiting
        )
        # The codes are not listed: the administrator reads the code from the
        # node being set up, so a request someone else made cannot be picked.
        return (
            f"<h3>MULEs asking to join ({len(waiting)})</h3><ul>{rows}</ul>"
            "<form method=post action=approve>"
            f"<input type=hidden name=csrf value={csrf}>"
            "<label>Number shown on the new MULE"
            "<input name=code inputmode=numeric autocomplete=off required></label>"
            "<button class=primary>Approve</button></form>"
            "<p class=hint>The first MULE you approve becomes the backup: it can take "
            "over, so it gets a copy of everything, passwords included.</p>"
        )

    def approve(self, form: dict[str, str]) -> str:
        """Approve the node whose code the administrator typed."""
        index = self.registry.approve(form.get("code", ""))
        if index == self.render().STANDBY_INDEX:
            # BB-23: it learns the host is gone only over LoRa (ftx_failover.py).
            return (
                f"Approved: mule-{index} joins as the backup MULE and restarts. "
                "It takes over only if it has a LoRa radio: check that one is "
                "plugged in."
            )
        return f"Approved: mule-{index} joins and restarts."

    def remove_node(self, form: dict[str, str]) -> str:
        """Forget an approved node, once the administrator says it is off."""
        if form.get("gone") != "1":
            raise SetupError("tick that the MULE is wiped or switched off first")
        try:
            index = int(form.get("index", ""))
        except ValueError:
            raise SetupError("choose a MULE") from None
        self.registry.remove(index)
        return (
            f"Removed mule-{index}. The next MULE you approve can have its number. "
            "It still holds the passwords it was given."
        )

    def _remove_html(self, csrf: str) -> str:
        """Offer to free a node's number (BB-23), if any node is approved."""
        numbers = self.registry.approved()
        if not numbers:
            return ""
        standby = self.render().STANDBY_INDEX
        options = "".join(
            f"<option value={i}>mule-{i}"
            + (" (backup)" if i == standby else "")
            + "</option>"
            for i in numbers
        )
        return (
            "<details><summary>Remove a MULE</summary>"
            "<form method=post action=remove-node>"
            f"<input type=hidden name=csrf value={csrf}>"
            f"<label>MULE<select name=index>{options}</select></label>"
            "<label><input type=checkbox name=gone value=1 required>"
            "It is wiped or switched off</label>"
            "<p class=hint>Its number goes to the next MULE you approve. Two "
            "MULEs with one number cannot both work. It keeps the passwords it "
            "was given, and a backup MULE keeps everything it copied.</p>"
            "<button>Remove</button></form></details>"
        )

    def _heading(self) -> tuple[str, str]:
        """Return the exercise's name and this node's, for the host page."""
        import yaml

        def read(name: str) -> dict[str, Any]:
            try:
                data = yaml.safe_load((self.conf / name).read_text("utf-8"))
            except (OSError, ValueError, TypeError, yaml.YAMLError):
                return {}
            return data if isinstance(data, dict) else {}

        if self.conf is None:
            return "MULE setup", ""
        exercise = str(read("deployment.yml").get("name") or "") or "MULE setup"
        node = read("node.yml")
        role = "Main MULE" if node.get("role") == "authority" else "MULE"
        return exercise, f"{role}, {node['name']}" if node.get("name") else role

    def home(self, csrf: str, note: str = "") -> bytes:
        """Show the host page: what needs the administrator, then what runs."""
        online = self.online()
        maps = sorted(p.stem for p in self.maps_dir.glob("*.mbtiles"))
        free = shutil.disk_usage(self.maps_dir).free / 1024**3
        backup_ok, _ = self._backup_state()
        clock = clock_summary(self.clock_state)
        clock_set = clock != CLOCK_NOT_CHECKED
        automatic = clock_keeps_itself(self.clock_state)
        clock_form = (
            "<form method=post action=clock "
            'onsubmit="this.phone_ms.value=Date.now()">'
            f"<input type=hidden name=csrf value={csrf}>"
            "<input type=hidden name=phone_ms value=''>"
            "<button>Set the clock from this phone</button></form>"
        )

        # BB-26: compare the host's clock with this phone's, in the phone's
        # browser. Shown only when they differ, as the status page does
        # (ftx_status.CLOCK_DIFFERS_S); a phone with a wrong clock is told to
        # check its own first.
        node_ms = int(self.clock() * 1000)
        clock_check = (
            f"<div class='card warn' id=clockdiff hidden data-node-ms={node_ms}>"
            "<h2>Clock check</h2><p id=clockdifftext></p>"
            "<p class=hint>"
            + (
                "The host checks its clock by itself and corrects it within a few "
                "minutes. If this stays, fix this phone's clock."
                if automatic
                else "If this phone shows the right time, set the host's "
                "clock from it under More. If not, fix the phone's clock first."
            )
            + "</p>"
            "</div><script>(function(){var b=document.getElementById('clockdiff');"
            "var d=Date.now()-Number(b.dataset.nodeMs);"
            f"if(!isFinite(d)||Math.abs(d)<={CLOCK_DIFFERS_S}*1000)return;"
            "var s=Math.round(Math.abs(d)/1000);"
            "document.getElementById('clockdifftext').textContent='This phone is '"
            "+s+' s '+(d>0?'ahead of':'behind')+' the host.';b.hidden=false;"
            "var n=document.getElementById('nothingneeds');if(n)n.hidden=true;})();"
            "</script>"
        )

        needs = [
            f"<h3>Did not work</h3><p class=bad>{html.escape(line)}. Try again.</p>"
            for line in failed_steps(self.staging)
        ]
        phase, why = ftx_handover.state(self.handover_state)
        if phase == "failed":
            needs.append(
                f"<h3>Not handed over</h3><p class=bad>{html.escape(why)}.</p>"
                "<p>This is still the main MULE.</p>"
            )
        needs += [self._parts_html(), self._nodes_html(csrf), self._callsign_html()]
        if not clock_set:
            needs.append(
                "<h3>Clock not set</h3><p>Set it from your phone. The other MULEs "
                f"follow this one.</p>{clock_form}"
            )
        needs = [n for n in needs if n]
        parts = [f"<p class=note>{note}</p>" if note else ""]
        parts.append(
            "<a class=choice href=operations><b>Operations</b><span>Who was heard, "
            "where, emergencies and links between mules</span></a>"
            "<a class=choice href=before><b>Before the exercise</b><span>What you can "
            "turn on, and whether it is on now</span></a>"
        )
        if needs:
            parts.append(
                card(f"<h2>Needs you ({len(needs)})</h2>" + "".join(needs), warn=True)
            )
        else:
            parts.append(
                "<div class=card id=nothingneeds>"
                '<p><span class="dot ok"></span>Nothing needs you.</p></div>'
            )
        if clock_set:
            parts.append(clock_check)

        chips = (
            (True if online else None, "Internet" if online else "No internet"),
            (backup_ok, "Backup made" if backup_ok else "No backup yet"),
            (clock_set, "Clock set" if clock_set else "Clock not set"),
            (None, f"{free:.1f} GB free"),
        )
        parts.append(
            "<h2>Running</h2><div class=chips>"
            + "".join(
                '<div class=chip><span class="dot'
                + ("" if ok is None else " ok" if ok else " bad")
                + f'"></span>{html.escape(text)}</div>'
                for ok, text in chips
            )
            + "</div>"
        )
        if pull := self._pull_html(csrf):
            parts.append(card(pull))
        if sharper := self.sharper.status(csrf):
            parts.append(card(sharper))
        if places := self._places_html(csrf):
            parts.append(card(ftx_before.part("places", places)))
        parts.append(card(self.start_page.summary()))
        package = self._own_package_html(csrf)
        parts.append(card(ftx_before.part("package", package)))
        added = (
            "<p class=hint>Added since the node started: "
            + html.escape(", ".join(self.added))
            + "</p>"
            if self.added
            else ""
        )
        parts.append(
            card(
                "<h2>People</h2>"
                + ftx_before.part("joining", self._sign_up_html(csrf))
                + "<details><summary>Add people</summary>"
                "<form method=post action=users>"
                f"<input type=hidden name=csrf value={csrf}>"
                "<label>One user name per line. Check who each person is first."
                "<textarea name=names rows=4 autocapitalize=none autocorrect=off "
                "spellcheck=false></textarea></label>"
                "<button class=primary>Create the users</button>"
                "<p class=hint>Each password shows once. Give it to its owner "
                "privately.</p></form></details>"
                + added
                + PEOPLE_LINK
                # A page that reloads every 5 s would never get to show them.
                + ("" if self._running() else PEOPLE_JS)
            )
        )
        maps_line = (
            f"{len(maps)} on this MULE: {', '.join(maps)}"
            if maps
            else "No maps on this MULE yet."
        )
        parts.append(
            card(
                "<h2>Maps</h2><p class=sub>"
                + html.escape(maps_line)
                + (
                    "<br>Internet for a map pull: yes"
                    if online
                    else "<br>Internet for a map pull: no. Connect it below"
                )
                + "</p><details><summary>Add a map area</summary>"
                "<p class=hint>Area of operations: a square "
                f"{AOR_SIDE_MILES:g} miles a side. Maps already here stay; the "
                "oldest go only if the card would fill.</p>"
                f"{ftx_pick.show()}"
                "<form method=post action=plan>"
                f"<input type=hidden name=csrf value={csrf}>"
                "<label>Centre: search or tap the map, or type latitude and longitude "
                "(<code>38.03, -98.02</code>) or MGRS"
                "<input name=position required></label>"
                f"<label>Satellite to zoom<input name=imagery_max value="
                f"{IMAGERY_MAX_ZOOM} inputmode=numeric></label>"
                f"<label>Topographic to zoom<input name=topo_max value="
                f"{TOPO_MAX_ZOOM} inputmode=numeric></label>"
                "<button class=primary>Show the area and its size</button></form>"
                "</details>"
            )
        )
        parts.append(
            card(
                "<h2>MULEs</h2>"
                + self._join_code_html()
                + '<a class=go href="add-mule">Set up another MULE</a>'
                + self._backup_html(csrf)
                + self._remove_html(csrf)
            )
        )
        parts.append(card(self._radios_html(csrf)))
        if internet := ftx_wan.card_html(self.conf, csrf):
            parts.append(card(ftx_before.part("internet", internet)))
        parts.append(
            card(
                "<details><summary>More: Wi-Fi password"
                + ("" if not clock_set else ", clock")
                + "</summary><h3>Wi-Fi password</h3>"
                "<p class=hint>Changing it drops everyone off the Wi-Fi until they "
                "enter the new one.</p><form method=post action=ap-password>"
                f"<input type=hidden name=csrf value={csrf}>{AP_PASSWORD_FIELDS}"
                "<button>Change the Wi-Fi password</button></form>"
                + (
                    ""
                    if not clock_set
                    else f"<h3>Clock</h3><p>Now: {html.escape(clock)}.</p>"
                    + (
                        "<p class=hint>It checks and corrects itself.</p>"
                        if automatic
                        else clock_form
                    )
                )
                + "</details>"
            )
        )
        parts.append(
            card(
                "<details><summary>A mule is lost</summary><p class=hint>Whoever has "
                "it can read the passwords and what was said. This gives the mule you "
                "still have new ones, and everyone joins again.</p>"
                "<form method=post action=review-reset>"
                f"<input type=hidden name=csrf value={csrf}>"
                "<button>Review starting again</button></form></details>"
            )
        )
        parts.append(card(OTS_PAGES) + ftx_before.OPEN_JS)
        title, sub = self._heading()
        return page(title, "".join(parts), refresh=self._running(), sub=sub)

    def _running(self) -> bool:
        """Whether a download runs, so the host page reloads itself."""
        return any(
            job and job.state["running"] for job in (self.pull, self.places_fetch)
        )

    def people_page(self, csrf: str) -> bytes:
        """Show the accounts on a page of their own."""
        body = self._accounts_html(csrf) or "<p>No accounts yet.</p>"
        return page("People", card(body), link="<a href=./>Back</a>")

    def _parts_html(self) -> str:
        """Say which part this node was set up with is gone, or nothing."""
        try:
            node = json.loads(((self.conf or Path()) / "node.json").read_text("utf-8"))
        except (OSError, ValueError):
            return ""
        gone = ftx_parts.missing(
            node, network_modules(self.sys_net), bool(self.radios())
        )
        if not gone:
            return ""
        lines = "".join(f"<p class=bad>{html.escape(line)}</p>" for line in gone)
        return f"<h3>A part is missing</h3>{lines}"

    def _radios_html(self, csrf: str) -> str:
        url_file = self.conf / CHANNEL_URL_FILE if self.conf else None
        url = url_file.read_text().strip() if url_file and url_file.exists() else ""
        out = ["<h2>Radios</h2>"]
        if url:
            svg = qr_svg(url)
            out.append(
                "<details><summary>Channel QR code</summary>"
                "<p class=hint>For a phone with its own radio. Scan it in the "
                "Meshtastic app (Settings, Channels, or the QR button), not the "
                "camera, and accept the channel. It holds the channel key: show it "
                "only to people who may join.</p>"
                + (
                    "<div class=channel>"
                    f"{svg.replace('<svg ', '<svg style=width:100%;height:auto ', 1)}"
                    "</div>"
                    if svg
                    else "<p class=bad>The QR code could not be drawn.</p>"
                )
                + "</details>"
            )
        else:
            out.append(
                "<p>No radio channel yet. It is made when an exercise is started "
                "here.</p>"
            )
        out.append(self._heard_html(csrf))
        out.append(self._pins_for_html(csrf))
        if self.conf:
            for name, switch in (
                ("team", ftx_team.card(self.conf, csrf)),
                ("video", ftx_video.card(self.conf, csrf)),
                ("recordings", self._recordings_card(csrf)),
                ("voice", ftx_voice.card(self.conf, csrf)),
                ("tak-map", tak_map_card(self.conf, csrf)),
            ):
                out.append(ftx_before.part(name, switch))
        out.append('<a class=go href="radios">Set up radios by USB</a>')
        return "".join(out)

    def _recordings_card(self, csrf: str) -> str:
        """Return the switch for recordings, where the video program is installed."""
        if not self.conf or not ftx_video.installed():
            return ""
        return ftx_recordings.card(self.conf, csrf, ftx_video.recordings_state())

    def recordings_page(self, csrf: str, note: str = "") -> bytes:
        """Show the recordings on this MULE, to play, download or delete."""
        body = ftx_recordings.page_body(
            ftx_video.recordings_state(), ftx_recordings.took_over(), note
        )
        return page(
            "Recordings",
            body,
            sub="Live camera turns recorded on this MULE",
            link="<a href=./>Back</a>",
        )

    def recording_delete_page(self, csrf: str, name: str) -> bytes:
        """Ask before one recording is deleted."""
        body = ftx_recordings.confirm_body(ftx_video.recordings_state(), name, csrf)
        if body is None:
            return self.recordings_page(
                csrf, "That recording is gone, or is being recorded now."
            )
        return page("Delete a recording", body, link="<a href=recordings>Back</a>")

    def recordings(self, form: dict[str, str]) -> str:
        """Turn recordings on or off by the root step."""
        what = form.get("recordings", "")
        if what not in ("on", "off"):
            return "Recordings were not changed. Use the buttons on this page."
        self.request({"recordings": what == "on"})
        if what == "off":
            return "Recordings are off. A camera being recorded stops within seconds."
        return "Recordings are on, from the next person who starts sharing."

    def tak_map(self, form: dict[str, str]) -> str:
        """Turn the browser map's TAK-style layout on or off by the root step."""
        what = form.get("tak_map", "")
        if what not in ("on", "off"):
            return "The TAK-style map was not changed. Use the buttons on this page."
        self.request({"tak_map": what == "on"})
        return (
            f"The TAK-style map is {what}. People see it when they next open or "
            "reload the map."
        )

    def wait_switch(self, name: str, form: dict[str, str]) -> None:
        """Wait, not long, until the root step wrote the switch just pressed.

        The page shows its card next, and it must not still say the old state
        (BB-192). Root writes within a second or so; after that, show what is there.
        """
        what, conf = form.get(name, ""), self.conf
        if conf is None or what not in ("on", "off", "atak-on", "atak-off"):
            return

        def now() -> bool:
            if name == "voice":
                want = {"on": what != "off", "atak": what == "atak-on"}
                return ftx_voice.setting(conf) == want
            file = {
                "video": ftx_video.FILE,
                "recordings": ftx_recordings.FILE,
                "tak_map": TAK_MAP_FILE,
            }[name]
            try:
                found = json.loads((conf / file).read_text("utf-8"))
            except (OSError, ValueError):
                return False
            return bool(found == {"on": what == "on"})

        until = time.monotonic() + SWITCH_WAIT_S
        while not now() and time.monotonic() < until:
            time.sleep(0.1)

    def radios_part(self, csrf: str) -> str:
        """Return the part of the radios page that changes as radios come and go."""
        gateway = gateway_radio(self.conf)
        theirs = [d for d in self.radios() if not reserved_radio(d, gateway or "")]
        return ftx_again.radios_part(
            self.staging, theirs, gateway, request_waiting(self.staging), csrf
        )

    def operations_part(self, asked: str = "") -> str:
        """Return the part of the Operations page that changes."""
        query = urllib.parse.parse_qs(asked, keep_blank_values=True)
        summary = ftx_operations_page.read(self.summary)
        return ftx_operations_page.part(summary, *ftx_operations_map.asked_view(query))

    def operations_page(self, csrf: str, note: str = "") -> bytes:
        """Show who was heard, where, and which links work (B-116)."""
        summary = ftx_operations_page.read(self.summary)
        return page(
            "Operations",
            ftx_operations_page.CSS
            + note
            + f"<div id=ops>{ftx_operations_page.part(summary)}</div>"
            + "<a class=choice href=operations-log><b>Log</b><span>Emergencies, who "
            "joined or went quiet, mules, pins and messages</span></a>"
            + ftx_operations_page.place_form(summary, csrf)
            + ftx_operations_page.script(),
            link=SETUP_LINK,
        )

    def features(self) -> list[ftx_before.Feature]:
        """Return everything that is off until the administrator turns it on."""
        feature, conf = ftx_before.Feature, self.conf or Path()
        film = ftx_video.installed()
        found = [
            feature(
                "Joining with a code",
                "People add themselves. Turn it off once everyone is in.",
                "joining",
                lambda: self.sign_up.code() is not None,
            ),
            feature(
                "Live video",
                "One person at a time shares their camera, and anyone here can watch."
                if film
                else "Its program is not installed on this MULE.",
                "video",
                lambda: film and ftx_video.is_on(conf),
            ),
            feature(
                "Voice in the browser",
                "Push to talk on the map page. Use your normal radio for what matters.",
                "voice",
                lambda: ftx_voice.is_on(conf),
            ),
            feature(
                "Voice for ATAK",
                "The same voice in ATAK's Vx plugin. Not yet tried with it.",
                "voice",
                lambda: ftx_voice.atak_on(conf),
            ),
            feature(
                "TAK-style map",
                "The browser map looks more like a TAK app.",
                "tak-map",
                lambda: tak_map_on(conf),
            ),
            feature(
                "One marker for a team on LoRa",
                "People with only LoRa see a team, not each person in it.",
                "team",
                lambda: ftx_team.current(conf).on,
            ),
            feature(
                "Your own TAK package",
                "Everyone who joins is offered a package you uploaded.",
                "package",
                lambda: bool(ftx_own_package.about(self.own_package)),
            ),
            feature(
                "Internet for phones",
                "Phones share this MULE's internet. It is slow and uses its data plan.",
                "internet",
                lambda: (conf / ftx_wan.SHARE).exists(),
            ),
        ]
        if film:
            recordings = feature(
                "Recordings",
                "Shared cameras are recorded and kept 30 days. People are told first.",
                "recordings",
                lambda: ftx_recordings.is_on(conf),
            )
            found.insert(2, recordings)
        listed = ftx_places.read_set(self.places) or {}
        if listed.get("layers"):
            notes = feature(
                "Places with notes",
                "In ATAK and WinTAK each place can take a note. Not yet tried there.",
                "places",
                lambda: listed.get("notes") is True,
            )
            found.append(notes)
        return found

    def before_page(self) -> bytes:
        """Show which optional features are on, with a way to each switch."""
        return page(
            "Before the exercise", ftx_before.body(self.features()), link=SETUP_LINK
        )

    def operations_log(self, kind: str = "") -> bytes:
        """Show what happened, newest first (ftx_operations_log.py)."""
        events = ftx_operations_log.read(self.events, kind=kind)
        return page(
            "Log",
            ftx_operations_page.log_body(events, kind),
            link="<a href=operations>Back to Operations</a>",
        )

    def topo_tile(self, z: int, x: int, y: int) -> bytes | None:
        """Return a topo picture for the Operations page, enlarged when close."""
        key = (z, x, y)
        if z <= PICKER_MAX_ZOOM and (kept := self.tiles.get(key)):
            return kept
        local = local_tile(self.maps_dir)

        def stored(z: int, x: int, y: int) -> bytes | None:
            return self.tiles.get((z, x, y)) or local(z, x, y)

        data = ftx_operations_map.tile_at(z, x, y, stored)
        if data is None and z <= PICKER_MAX_ZOOM:  # outside this mule's maps
            data = basemap_tile(z, x, y, self.lately_online, self.mb, local)
            if data is not None:
                self.tiles.put(key, data)
        return data

    def set_place(self, form: dict[str, str], csrf: str) -> bytes:
        """Put a mule on the map by hand, or let its phones place it again."""
        try:
            known = json.loads(self.by_hand.read_text("utf-8"))
        except (OSError, ValueError):
            known = {}
        known = known if isinstance(known, dict) else {}
        try:
            new = ftx_operations_page.placed(form, known, time.time())
        except ValueError as e:
            return self.operations_page(csrf, problem(str(e)))
        tmp = self.by_hand.with_suffix(".new")
        tmp.write_text(json.dumps(new) + "\n", "utf-8")
        tmp.replace(self.by_hand)
        return self.operations_page(
            csrf, "<p class=note role=status>Saved. The map follows in 10 s.</p>"
        )

    def radios_page(self, csrf: str, note: str = "") -> bytes:
        """Show the page that sets up radios one after another."""
        body = ftx_again.radios_page(self.radios_part(csrf), self.told_host())
        return page("Set up radios", problem(note) + body, link=SETUP_LINK)

    def start_radios(self, form: dict[str, str]) -> None:
        """Ask the root step to set up the radios ticked on the page."""
        gateway = gateway_radio(self.conf)
        if gateway is None:
            raise SetupError("This MULE does not know which radio is its own")
        theirs = [d for d in self.radios() if not reserved_radio(d, gateway)]
        chosen = ftx_again.wanted(form, theirs)
        if not chosen:
            raise SetupError("Tick a radio that is plugged in, then press Set up")
        self.request({"radios": chosen})

    def mules_part(self, csrf: str) -> str:
        """Return the part of the add-a-MULE page that changes."""
        return ftx_again.mules_part(len(self.registry.pending()), csrf)

    def mules_page(self, csrf: str, note: str = "") -> bytes:
        """Show how to set up another MULE with this same phone."""
        body = ftx_again.mules_page(
            self.mules_part(csrf), self.join_code(), self.wifi_name(), self.told_host()
        )
        return page("Set up another MULE", note + body, link=SETUP_LINK)

    def told_host(self) -> str:
        """Return the address people are given: the same on every MULE."""
        return ftx_look.WEB

    def _heard_html(self, csrf: str) -> str:
        refused = refused_radios(self.conf) if self.conf else set()
        heard = {r["node"]: r for r in self.heard()}
        signed_up = self._signed_up() if heard else None
        rows = []
        for node in sorted(set(heard) | refused):
            name = str(heard.get(node, {}).get("callsign", "")) or "(not heard lately)"
            newer = heard.get(node, {}).get("newer") is True
            fix = "<br><b class=bad>newer firmware: TAK messages not read</b>"
            off = node in refused
            verb, value = ("Allow", "0") if off else ("Refuse", "1")
            rows.append(
                f"<div class=row><span>{html.escape(name)}<br><span class=sub>"
                f"<code>{html.escape(node)}</code>, "
                f"{'<b class=bad>refused</b>' if off else 'relayed'}"
                f"{account_note(name, signed_up) if node in heard else ''}"
                f"{fix if newer else ''}"
                "</span></span>"
                "<form method=post action=refuse>"
                f"<input type=hidden name=csrf value={csrf}>"
                f"<input type=hidden name=node value={html.escape(node)}>"
                f"<input type=hidden name=refused value={value}>"
                f"<button>{verb}</button></form></div>"
            )
        if not rows:
            return ""
        hogs = "".join(filling_note(r) for r in heard.values())
        late = sum(1 for r in heard.values() if r.get("newer") is True)
        warning = (
            f"<p class=bad>{late} radio(s) heard use a newer TAK format this MULE "
            f"cannot read. Put firmware {ftx_radio.FIRMWARE} on them, or their "
            "positions and messages do not arrive.</p>"
            if late
            else ""
        )
        return (
            f"{hogs}{warning}<details><summary>{len(rows)} heard on LoRa in the last "
            "hour</summary><p class=hint><b>Refuse</b> stops this MULE relaying a "
            "lost radio or a blocked person's. A radio's number can be copied, so "
            "only a new channel key stops someone determined.</p>"
            "<p class=hint><b>Not signed up</b>: no account has this name. It can "
            "be a guest with the channel QR code, or someone who changed their "
            "callsign. Their messages still go through.</p>"
            f"{''.join(rows)}</details>"
        )

    def _signed_up(self) -> dict[str, bool] | None:
        """Return each account and whether it is active, or None if unreadable."""
        try:
            return dict(list_users(self.admin_password(), self.api()))
        except (SetupError, OSError, ValueError):
            return None

    def _pins_for_html(self, csrf: str) -> str:
        if not self.conf:
            return ""
        only = (self.conf / PINS_IPHONE_ONLY).exists()
        now = "iPhones only" if only else "iPhones and Android"
        return (
            f"<details><summary>Pins over LoRa: {now}</summary><p class=hint>"
            "The two kinds of phone need a pin in different forms. Sending one "
            "form carries about twice as many pins. Positions and chat reach "
            "both either way.</p><form method=post action=pins-for>"
            f"<input type=hidden name=csrf value={csrf}>"
            f"<input type=hidden name=iphone value={'0' if only else '1'}>"
            f"<button>Send to {'both' if only else 'iPhones only'}</button>"
            "</form></details>"
        )

    def team_marker(self, form: dict[str, str]) -> str:
        """Ask the root step to show everyone on LoRa, or one marker a team."""
        try:
            setting = ftx_team.chosen(form)
        except ValueError as e:
            return f"Not saved. {e}."
        self.request({"team_marker": setting})
        who = "each node's team as one marker" if setting["on"] else "everyone"
        return f"LoRa shows {who}. It takes effect within a few seconds."

    def pins_for(self, form: dict[str, str]) -> str:
        """Ask the root step to send pins to iPhones only, or to both."""
        only = form.get("iphone") == "1"
        self.request({"pins_iphone_only": only})
        return f"Pins over LoRa go to {'iPhones only' if only else 'both'}."

    def lend(self, form: dict[str, str]) -> str:
        """Ask the root step for internet by Wi-Fi or cable, or to end it."""
        how = form.get("how", "")
        if how not in ("wifi", "cable", "off"):
            return "Nothing was changed. Use the buttons on this page."
        ask = {"how": how}
        if how == "wifi":
            ask |= {k: form.get(k, "") for k in ("ssid", "password")}
            try:
                ftx_lend.check_wifi(ask["ssid"], ask["password"])
            except ftx_lend.LendError as e:
                return f"Not connected: {e}."
        self.request({"lend": ask})
        return {
            "wifi": "Connecting. Open this page again in a minute to see if it worked.",
            "cable": "Plug in the cable now. Open this page again in a minute.",
            "off": "Disconnecting. The link to other MULEs is back in a minute.",
        }[how]

    def share_internet(self, form: dict[str, str]) -> str:
        """Ask the root step to share this exercise's USB internet, or to stop."""
        on = form.get("share") == "1"
        self.request({"share_internet": on})
        return (
            "Phones get internet within 20 seconds where a MULE has it."
            if on
            else "Phones stop getting internet within 20 seconds."
        )

    def video(self, form: dict[str, str]) -> str:
        """Turn live video on or off by the root step, or stop who is sharing."""
        what = form.get("video", "")
        if what == "stop":
            return ftx_video.stop_now()
        if what not in ("on", "off"):
            return "Live video was not changed. Use the buttons on this page."
        self.request({"video": what == "on"})
        return f"Live video is {what}. It takes effect within a few seconds."

    def voice(self, form: dict[str, str]) -> str:
        """Turn push-to-talk voice on or off by the root step."""
        what = form.get("voice", "")
        chosen = {
            "on": ({"on": True, "atak": False}, "Voice is on"),
            "off": ({"on": False, "atak": False}, "Voice is off"),
            "atak-on": ({"on": True, "atak": True}, "ATAK voice is on"),
            "atak-off": ({"on": True, "atak": False}, "ATAK voice is off"),
        }.get(what)
        if chosen is None:
            return "Voice was not changed. Use the buttons on this page."
        self.request({"voice": chosen[0]})
        return f"{chosen[1]}. It takes effect within a few seconds."

    def refuse(self, form: dict[str, str]) -> str:
        """Ask the root step to refuse or allow one radio at the gateway."""
        node = form.get("node", "")
        if not NODE_ID.fullmatch(node):
            raise SetupError("not a radio node id")
        nodes = refused_radios(self.conf) if self.conf else set()
        if form.get("refused") == "1":
            nodes.add(node)
        else:
            nodes.discard(node)
        self.request({"refuse_radios": sorted(nodes)})
        return f"Radio {node} will be {'refused' if node in nodes else 'relayed'}."

    def _sign_up_html(self, csrf: str) -> str:
        return ftx_join.panel(csrf, self.sign_up.code())

    def invite_page(self) -> bytes:
        """Show what a person needs to join, for the administrator only."""
        conf = self.conf or Path()
        try:
            password = read_env(conf / "join-secrets.env", "WIFI_PSK") or None
        except (OSError, SystemExit):
            password = None
        domain = self.service_host().removeprefix("ots.")
        body = ftx_join.invite(
            self.wifi_name(), password, self.sign_up.code(), domain, qr_svg
        )
        return page("Join the exercise", body, link="<a class=noprint href=./>Back</a>")

    def _accounts_html(self, csrf: str) -> str:
        api = self.api()
        try:
            accounts = list_users(self.admin_password(), api)
        except (SetupError, OSError, ValueError):
            return "<p class=bad>The account list could not be read.</p>"
        self.sync_blocked(accounts)
        if not accounts:
            return ""
        state, quiet = self._progress([n for n, active in accounts if active], api)
        rows = []
        for name, active in sorted(
            accounts,
            key=lambda a: (
                ftx_people.ORDER.index(state[a[0]]) if a[0] in state else 9,
                a[0],
            ),
        ):
            verb, value = ("Block", "1") if active else ("Unblock", "0")
            stage = f"<br><span class=sub>{state[name]}</span>" if name in state else ""
            rows.append(
                f"<div class=row><span>{html.escape(name)}"
                f"{'' if active else ', <b class=bad>blocked</b>'}{stage}</span>"
                "<form method=post action=block>"
                f"<input type=hidden name=csrf value={csrf}>"
                f"<input type=hidden name=name value={html.escape(name)}>"
                f"<input type=hidden name=blocked value={value}>"
                f"<button>{verb}</button></form>"
                "<form method=post action=phone-file>"
                f"<input type=hidden name=csrf value={csrf}>"
                f"<input type=hidden name=name value={html.escape(name)}>"
                "<button>Phone file</button></form></div>"
            )
        pending = self.disconnect_pending()
        control = (
            (
                f"<p class=bad>{html.escape(pending)} "
                "<a href=people>Refresh accounts</a></p>"
            )
            if pending
            else (
                "<form method=post action=review-disconnect>"
                f"<input type=hidden name=csrf value={csrf}>"
                "<button>Review disconnection</button></form>"
            )
        )
        blocked = sum(1 for _name, active in accounts if not active)
        count = "".join(
            f", {n} {s}"
            for s in reversed(ftx_people.ORDER)
            if (n := sum(1 for v in state.values() if v == s))
        )
        help_line = (
            f"<p class=bad>{quiet} connected with no position. Have them allow "
            "Location for their TAK app. They may show here as not joined.</p>"
            if quiet
            else ""
        )
        return (
            f"<details id=accounts><summary>{len(accounts)} accounts{count}, {blocked} "
            f"blocked</summary>{help_line}<p class=hint><b>Phone file</b> makes a new "
            "file for someone who is stuck, has a new phone or lost theirs.</p>"
            "<p class=hint>Check the name. Block affects every "
            "device on that account. Existing connections may continue.</p>"
            f"{''.join(rows)}<p class=hint>To end existing TAK connections, review "
            f"the impact on all users first.</p>{control}</details>"
        )

    def _progress(self, names: list[str], api: OtsApi) -> tuple[dict[str, str], int]:
        """How far each person has come; nothing when that cannot be read.

        The list itself must still show: it is where someone is blocked.
        """
        try:
            return ftx_people.read(names, lambda path: ots_get(api, path))
        except (SetupError, OSError, http.client.HTTPException, ValueError, KeyError):
            return {}, 0

    def phone_file(self, form: dict[str, str]) -> bytes:
        """Make one person's connection file and show the link to it (B-36)."""
        name = form.get("name", "")
        api, host = self.api(), self.service_host()
        try:
            active = dict(list_users(self.admin_password(), api))
            if not active.get(name):
                raise SetupError("that account is blocked or does not exist")
            with self.making:
                files = ftx_person.connection_files(api, name, host)
        except (OSError, http.client.HTTPException, ftx_person.PersonError) as e:
            raise SetupError(f"no phone file was made: {e}") from e
        self.copy_due()
        url = f"https://{host}{FILE_PREFIX}{self.links.add(name, files)}"
        return page(
            f"Phone file for {name}",
            card(
                f"<p>Show this only to <b>{html.escape(name)}</b>. Whoever opens it "
                "becomes that person on TAK. It ends in an hour, or 10 minutes "
                "after the download.</p>"
                + (qr_svg(url) or "<p class=bad>The QR code could not be drawn.</p>")
                + f"<p><code>{html.escape(url)}</code></p>"
            )
            + "<p><a href=people>Back</a></p>",
        )

    def join(self, form: dict[str, str]) -> str:
        """Make an account and its file for whoever has the code; return the token."""
        if not self.sign_up.accepts(form.get("code", "")):
            raise SetupError(
                "That exercise code is not right. Check it on the join card, or "
                "ask the administrator."
            )
        if form.get("notice") != "yes":
            raise SetupError("Tick the box about what the exercise records.")
        names = parse_usernames(ftx_join.callsign_name(form.get("callsign", "")))
        if len(names) != 1:
            raise SetupError("Type one callsign.")
        name, once = names[0], form.get("once", "")
        with self.making:
            if once and once in self.answered:
                return self.answered[once]
            token = self._sign_up_person(name)
            if once:
                # Enough for a whole exercise; the oldest go first.
                kept = list(self.answered.items())[-200:]
                self.answered = {**dict(kept), once: token}
        self.added.append(name)
        return token

    def _sign_up_person(self, name: str) -> str:
        """Create one account and link its files, or leave no account behind."""
        busy = "The TAK server did not answer. Wait a minute and try again."
        api = self.api()
        try:
            _, password, outcome = add_users([name], self.admin_password(), api)[0]
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise SetupError(busy) from e
        if outcome == "already exists":
            raise SetupError(
                f"The callsign {name} is taken. Pick another, or ask the administrator "
                "for a new file if it is yours."
            )
        if outcome != "created":
            raise SetupError(busy)
        try:
            files = ftx_person.connection_files(api, name, self.service_host())
        except (
            OSError,
            http.client.HTTPException,
            ValueError,
            KeyError,
            ftx_person.PersonError,
        ) as e:
            # Else the callsign would be taken by an account nobody can use.
            with contextlib.suppress(OSError, http.client.HTTPException, ValueError):
                api.post("/api/user/delete", {"username": name})
            raise SetupError(busy) from e
        self.copy_due()
        return self.links.add(name, files, password)

    def copy_due(self) -> None:
        """Ask for a new standby copy now, for whoever just got an account.

        The next one is up to 5 minutes away, and a host lost before it takes the
        account with it. ftx-join-copy.path waits for this file. Without it the
        person has still joined, so a failure is only written down.
        """
        try:
            (self.staging.parent / COPY_DUE).touch()
        except OSError as e:
            print(f"standby copy not asked for: {e}", file=sys.stderr)

    def service_host(self) -> str:
        """Return the TAK host's name, as a phone is told it."""
        node = json.loads(((self.conf or Path()) / "node.json").read_text("utf-8"))
        return f"ots.{node['domain']}"

    def block(self, form: dict[str, str]) -> str:
        """Block or unblock the named account."""
        name, action = form.get("name", ""), form.get("blocked")
        if action not in ("0", "1"):
            raise SetupError("Select Block or Unblock for a participant.")
        blocked = action == "1"
        try:
            set_blocked(name, blocked, self.admin_password(), self.api())
            accounts = list_users(self.admin_password(), self.api())
        except (OSError, ValueError) as error:
            raise SetupError(
                "Account change unconfirmed. Refresh the account list."
            ) from error
        if (name, not blocked) not in accounts:
            raise SetupError("Account change unconfirmed. Refresh the account list.")
        self.sync_blocked(accounts)
        if blocked:
            radio = " Check Radios too: a radio is not blocked with its owner."
            return f"{name} is blocked in TAK. Check existing connections.{radio}"
        return f"{name} is unblocked in TAK. Verify access on the device."

    def sync_blocked(self, accounts: list[tuple[str, bool]]) -> None:
        """Ask the root step to refuse blocked accounts on 8443 too.

        Run on every account list, so a block made in OpenTAKServer's own page
        reaches nginx the next time this page is opened. The request carries
        the whole list, so it may replace an older blocklist request still
        waiting (a page view just before a Block did, in the lab); any other
        waiting request is left alone and the next page view retries.
        """
        if not self.conf:
            return
        # A partial roster or deleted identity cannot release an issued
        # certificate. Only explicit active rows clear a previous refusal.
        installed = blocked_names(self.conf)
        active_names = {name for name, active in accounts if active}
        inactive = installed.union(name for name, active in accounts if not active)
        waiting = self.staging / "request.json"
        try:
            pending = json.loads(waiting.read_text()) if waiting.exists() else None
        except (OSError, ValueError):
            pending = {}
        if pending is not None:
            if set(pending) != {"blocklist"}:
                return
            inactive.update(pending["blocklist"])
        inactive.difference_update(active_names)
        if pending is None:
            if inactive == installed and not (self.conf / RELOAD_PENDING).exists():
                return
        elif set(pending["blocklist"]) == inactive:
            return
        self.request({"blocklist": sorted(inactive)})

    def disconnect_pending(self) -> str:
        """Explain why it is too early to disconnect all native clients."""
        if self.conf and (self.conf / RELOAD_PENDING).exists():
            return "Certificate blocklist reload unconfirmed. Wait and retry."
        if request_waiting(self.staging):
            return "A setup action is pending. Wait for it to finish."
        return ""

    def _callsign_html(self) -> str:
        """Warn about a callsign two devices use, which OTS drops silently."""
        try:
            entries = json.loads(self.callsign_report.read_text("utf-8"))
        except (OSError, ValueError):
            return ""
        now = self.clock()
        if not isinstance(entries, list):
            return ""
        names = sorted(
            {
                e["callsign"]
                for e in entries
                if isinstance(e, dict)
                and isinstance(e.get("callsign"), str)
                and now - float(e.get("at", 0)) < CALLSIGN_WINDOW_S
            }
        )
        if not names:
            return ""
        return (
            "<h3>Callsign on two phones</h3><p>Callsign used by two devices: "
            + html.escape(", ".join(names))
            + ". TAK shows only the first. Ask the second person to pick another "
            "callsign in their app.</p>"
        )

    def set_clock(self, form: dict[str, str]) -> str:
        """Ask the root step to set the host's clock from this phone's clock."""
        now = self.clock()
        try:
            offset = float(form.get("phone_ms", "")) / 1000 - now
        except ValueError:
            raise SetupError("This phone did not send its time.") from None
        if not math.isfinite(offset) or abs(offset) > CLOCK_LIMIT_S:
            raise SetupError("This phone's time is not usable. Check its clock.")
        if request_waiting(self.staging):
            raise SetupError("A setup action is pending. Retry after it finishes.")
        self.request({"clock_offset": round(offset, 3)})
        return f"Clock change requested ({offset:+.0f} s). Reload to see the result."

    def disconnect(self) -> str:
        """Ask the root step to restart the CoT service, dropping every phone."""
        if pending := self.disconnect_pending():
            raise SetupError(pending)
        self.request({"disconnect": True})
        return "Disconnect requested. Verify service restart and client reconnection."

    def _pull_html(self, csrf: str) -> str:
        kept = self.unfinished.read()
        if not self.pull:
            return self._go_on_html(csrf, kept)
        s = self.pull.state
        pct = 100 * s["done"] / s["total"] if s["total"] else 0
        out = (
            "<h2>Map pull</h2>"
            f"<p>{html.escape(s['map'])}: {s['done']:,} of {s['total']:,} tiles "
            f"({pct:.1f} %), {s['bytes'] / 1024**3:.2f} GB fetched"
        )
        # Tiles here before a power cut are done, but are no sample of size.
        if s["fetched"] >= PROJECTION_SAMPLE_TILES and s["bytes"]:
            est = s["total"] * s["bytes"] / s["fetched"] / 1024**3
            out += f", about {est:.1f} GB in all"
        out += "</p>"
        if s["removed"]:
            out += (
                "<p>Removed to make room: "
                + html.escape(", ".join(s["removed"]))
                + "</p>"
            )
        if s["error"]:
            out += f"<p class=bad>{html.escape(s['error'])}</p>"
        refused = self.staging / "apply-error.txt"
        if refused.exists():
            out += (
                "<p class=bad>Installing the maps was refused: "
                + html.escape(refused.read_text().strip())
                + "</p>"
            )
        elif s["finished"]:
            out += "<p class=ok>Done. The new maps are being installed.</p>"
        if s["running"]:
            out += (
                "<form method=post action=stop>"
                f"<input type=hidden name=csrf value={csrf}>"
                "<button>Stop (finished tiles are kept)</button></form>"
            )
        elif not s["finished"]:
            out += self._go_on_html(csrf, kept, title=False)
        return out

    def _go_on_html(
        self, csrf: str, kept: dict[str, Any] | None, *, title: bool = True
    ) -> str:
        """Offer to go on with a download that is not finished."""
        if kept is None:
            return ""
        what = html.escape(" and ".join(m["title"] for m in kept["maps"]))
        by_itself = not kept["stopped"] and self.unfinished.hope
        return (
            (f"<h2>Map pull</h2><p>Not finished: {what}.</p>" if title else "")
            + "<p>"
            + (
                "It goes on by itself when this MULE has internet."
                if by_itself
                else "It is stopped. What came is kept."
            )
            + "</p><form method=post action=go-on>"
            f"<input type=hidden name=csrf value={csrf}>"
            "<button>Go on with the map pull</button></form>"
        )

    def go_on(self) -> str:
        """Go on with the unfinished download, or say why not."""
        kept = self.unfinished.read()
        if kept is None:
            return "No map pull is waiting."
        here = [(self.maps_dir / f"{m['id']}{STORE_SUFFIX}") for m in kept["maps"]]
        if request_waiting(self.staging) or all(p.exists() for p in here):
            self.unfinished.forget()  # the power went just after it was handed over
            return "The maps are here already."
        note = self.start(kept, kept.get("sharper"))
        if kept.get("sharper") and self.pull and self.pull.maps is kept["maps"]:
            first = next(m["id"] for m in kept["maps"] if "imagery" in m["id"])
            self.sharper.after(first, kept["bbox"], *kept["sharper"], self._downloading)
        return note

    def watch_pull(self, every_s: float = ftx_unfinished.EVERY_S) -> None:
        """Go on with an unfinished download whenever that can help. Never returns."""
        while True:
            try:
                if self.unfinished.read():
                    last = self.pull.state if self.pull else None
                    if self.unfinished.due(last, online=self.online()):
                        print("map pull:", self.go_on(), flush=True)
            except Exception as e:  # the next look may do better
                print(f"map pull: could not go on: {e}", file=sys.stderr, flush=True)
            time.sleep(every_s)

    def _own_package_html(self, csrf: str, note: str = "") -> str:
        """Say what package of the administrator's is offered, and take a new one."""
        told = ftx_own_package.about(self.own_package)
        limit = ftx_own_package.MAX_BYTES
        if told:
            size = told["size"] / 1e6
            now = (
                f"<p>Everyone who joins is offered <b>{html.escape(told['name'])}</b> "
                f"({size:.1f} MB) with the layers. The standby MULE keeps a copy.</p>"
                "<form method=post action=own-package-remove>"
                f"<input type=hidden name=csrf value={csrf}>"
                "<button>Stop offering it</button></form>"
            )
        else:
            now = (
                "<p class=sub>None. People who join get the maps and the places. "
                "You can add a data package of your own for them.</p>"
            )
        return (
            "<h2>Your own TAK package</h2>"
            + note
            + now
            + "<details><summary>Upload a package</summary>"
            "<form method=post action=own-package enctype=multipart/form-data>"
            f"<input type=hidden name=csrf value={csrf}>"
            f"<label>A data package (.zip) made in ATAK or WinTAK, "
            f"{limit // 1_000_000} MB at most"
            "<input type=file name=package accept='.zip,application/zip' required "
            # Said before the upload: nginx refuses a larger one with a page
            # browsers cannot show (ngx_http_core_module, client_max_body_size).
            f'onchange="this.setCustomValidity(this.files[0]&&this.files[0].size>'
            f"{limit}?'This file is larger than {limit // 1_000_000} MB. Make the "
            "package smaller and pick it again.':'')\"></label>"
            "<button class=primary>Upload and offer it</button>"
            "<p class=hint>It replaces the one offered now. It is checked first: a "
            "zip with a TAK manifest and nothing that leaves the package. Phones "
            "import it themselves, in the layers step of joining.</p>"
            "</form></details>"
        )

    def cable_address(self) -> str:
        """Return this node's address on its network port (ftx_render.admin_address)."""
        import yaml

        render = _load("ftx_render", HERE / "ftx_render.py")
        index = 1
        if self.conf is not None:
            try:
                node = yaml.safe_load((self.conf / "node.yml").read_text("utf-8"))
                index = int(node["index"])
            except (OSError, TypeError, KeyError, ValueError, yaml.YAMLError):
                pass  # the first node's, which is the host's at the start
        return f"{render.ADMIN_PREFIX}{index}"

    def save_own_package(self, filename: str, data: bytes) -> str:
        """Check and keep the administrator's package; say what happened."""
        try:
            told = ftx_own_package.save(data, filename, self.own_package)
        except ftx_own_package.PackageError as e:
            raise SetupError(f"Not uploaded. {e}") from None
        return (
            f"{told['name']} is offered to everyone who joins. The standby MULE "
            "gets a copy within a few minutes."
        )

    def _places_html(self, csrf: str = "") -> str:
        """Say what places are here, and how a download now running is going."""
        listed, fetch = ftx_places.read_set(self.places), self.places_fetch
        out = ""
        if fetch and fetch.state["running"]:
            now = html.escape(fetch.state["now"])
            out += f"<p>Getting the places: {now}.</p>"
        elif fetch and fetch.state["error"]:
            out += f"<p class=bad>{html.escape(fetch.state['error'])}</p>"
        elif fetch and (listed or {}).get("asked") != fetch.asked:
            out += "<p>The places are downloaded and being installed.</p>"
        if listed and listed["layers"]:
            area = html.escape(ftx_points.area_label(tuple(listed["area"])))
            rows = "".join(
                f"<li{' class=bad' if e['state'] == ftx_places.FAILED else ''}>"
                f"{html.escape(ftx_points.BY_ID[e['id']].title)}: "
                f"{html.escape(ftx_places.line(e))}"
                + (f" ({html.escape(e['why'])})" if "why" in e else "")
                + "</li>"
                for e in listed["layers"]
            )
            out += (
                f"<details open><summary>On this MULE, round {area}</summary>"
                f"<ul>{rows}</ul></details>"
                "<p class=hint>People take them from this MULE's page, under "
                "Places. To change them, add a map area again.</p>"
            )
            if csrf:
                out += self._places_notes_html(listed, csrf)
        return f"<h2>Places</h2>{out}" if out else ""

    @staticmethod
    def _places_notes_html(listed: dict[str, Any], csrf: str) -> str:
        """Show the switch for places with notes in ATAK and WinTAK (off at first)."""
        on = listed.get("notes") is True
        return (
            "<form method=post action=places-notes>"
            f"<input type=hidden name=csrf value={csrf}>"
            f"<input type=hidden name=set value={'off' if on else 'on'}>"
            "<p>Places with notes in ATAK and WinTAK: "
            f"<b>{'on' if on else 'off'}</b>. "
            + (
                "They take one package for each kind, as iTAK does."
                if on
                else "They take all places in one file, as map layers."
            )
            + "</p><p class=hint>With it on, each place is a point a person can "
            "add a note to. A note stays on their own phone until they send it. "
            "Not yet tried in ATAK or WinTAK.</p>"
            f"<button>{'Turn it off' if on else 'Turn it on'}</button></form>"
        )

    def start_maps(self, form: dict[str, str]) -> str:
        """Start the maps, the places and then the sharper pictures, as ticked."""
        only_places = form.get("only") == "places"
        plan, sharper = self.plan, "sharper" in form and not only_places
        typed, limit = form.get("matter", ""), form.get("sharper_gb", "")
        if sharper:
            ftx_sharper_page.checked(typed, limit)  # refused before any download
        after = [typed, limit] if sharper else None
        notes = [] if only_places else [self.start(sharper=after)]
        notes.append(self.start_places(form))
        if not only_places and plan and self.pull and self.pull.maps is plan["maps"]:
            self.sharper.halt()  # it was for the area before
            if sharper:
                here = next(m["id"] for m in plan["maps"] if "imagery" in m["id"])
                self.sharper.after(here, plan["bbox"], typed, limit, self._downloading)
        # One reason, such as no internet, is said once.
        return " ".join(dict.fromkeys(notes))

    def _downloading(self) -> bool:
        """Whether the maps or the places are still on their way."""
        return any(
            job and job.state["running"] for job in (self.pull, self.places_fetch)
        )

    def _kinds_html(self) -> str:
        """Return the kinds to tick, by tier. Those here now start ticked."""
        listed = ftx_places.read_set(self.places)
        here = {e["id"] for e in listed["layers"]} if listed else set()
        out = ""
        for tier in sorted({x.tier for x in ftx_points.LAYERS}):
            ticks = "".join(
                f"<label class=agree><input type=checkbox name=kind-{x.ident} value=1"
                f"{' checked' if x.ident in here else ''}> {html.escape(x.title)}"
                "</label>"
                for x in ftx_points.LAYERS
                if x.tier == tier
            )
            out += (
                f"<h3>{html.escape(ftx_points.TIERS[tier])}</h3>"
                f"<label class=agree><input type=checkbox name=tier-{tier} value=1> "
                f"<b>All of tier {tier}</b></label>{ticks}"
            )
        return f"<div class=ticks>{out}</div>"

    def make_plan(self, form: dict[str, str], csrf: str) -> bytes:
        """Show the area and tile counts, with a button to start."""
        lat, lon = parse_position(form.get("position", ""))
        bbox = aor_bbox(lat, lon)
        maps = plan_maps(
            self.mb,
            bbox,
            int(form.get("imagery_max", IMAGERY_MAX_ZOOM)),
            int(form.get("topo_max", TOPO_MAX_ZOOM)),
        )
        self.plan = {"bbox": bbox, "maps": maps}
        dropped = ""
        if kept := self.unfinished.same(self.plan):
            self.plan = {"bbox": kept["bbox"], "maps": kept["maps"]}
            maps = kept["maps"]
        elif kept := self.unfinished.read():
            what = " and ".join(m["title"] for m in kept["maps"])
            dropped = (
                f"<p class=bad>Not finished: {html.escape(what)}. Starting this map "
                "pull deletes what came of it.</p>"
            )
        est = self._estimate_html(maps, bbox)
        rows = "".join(
            f"<tr><td>{html.escape(m['title'])}</td><td>{zoom_cell(m)}</td>"
            f"<td>{m['tiles']:,}</td></tr>"
            for m in maps
        )
        w, s, e, n = bbox
        body = (
            card(
                f"<p>Centre {lat:.5f}, {lon:.5f}. Corners {s:.4f}, {w:.4f} to "
                f"{n:.4f}, {e:.4f}.</p>"
                f"<table><tr><th>Map</th><th>Zooms</th><th>Tiles</th></tr>{rows}</table>"
                f"{est}{dropped}"
                f"<p class=hint>The topographic map also covers "
                f"{REGION_SIDE_MILES:g} miles a side round the area to zoom "
                f"{REGION_MAX_ZOOM}, for finding the way to places outside it.</p>"
                "<p class=hint>The maps already here stay in use; the oldest are "
                "removed only if the card would fill. Other nodes download the same "
                "area themselves when they have internet, and otherwise copy it from "
                "this one, over the Wi-Fi mesh or a cable only, never HaLow.</p>"
                "<form method=post action=start>"
                f"<input type=hidden name=csrf value={csrf}>"
                "<h2>Places on the map</h2>"
                f"<p class=hint>Tick the kinds to download for the whole "
                f"{REGION_SIDE_MILES:g} mile square. People show or hide "
                "each kind on its own. On an iPhone each kind is a file to import, so "
                "tick what teams need, not everything. The ticks replace the places "
                "here now; with none ticked, they are removed. These sources learn "
                "roughly where the area is: "
                "USGS, HRSA, USDA, the Army Corps of Engineers, EPA, FEMA, the "
                "Department of Transportation, the Department of Education, "
                "All the Places, Overture Maps and OpenStreetMap's public "
                "servers.</p>"
                f"{self._kinds_html()}{self.sharper.choice()}"
                "<button class=primary>Start the map pull, with these places</button> "
                "<button name=only value=places>Get only the places</button></form>"
            )
            + "<p><a href=./>Back</a></p>"
        )
        return page("Check the area", body)

    def _estimate_html(
        self, maps: list[dict[str, Any]], bbox: tuple[float, float, float, float]
    ) -> str:
        """Size and time from sampled tiles, or why there is none yet."""
        if not self.online():
            return (
                "<p>No internet now, so no size estimate. Connect this MULE under "
                "<b>Internet</b> on the setup page, then come back.</p>"
            )
        e = estimate_pull(self.mb, maps, bbox, self.mb.fetch_http)
        if not e["bytes"]:
            return "<p class=bad>The sample tiles did not download; no estimate.</p>"
        gb, hours = e["bytes"] / 1024**3, e["seconds"] / 3600
        free = shutil.disk_usage(self.maps_dir if self.maps_dir.exists() else "/").free
        older = sum(p.stat().st_size for p in self.maps_dir.glob("*.mbtiles"))
        room = (free + older - DISK_RESERVE_BYTES) / 1024**3
        out = (
            f"<p>Estimate from {int(e['sampled'])} sample tiles over this "
            f"connection: about <b>{gb:.1f} GB</b> and about <b>{hours:.1f} "
            "hours</b>. A sample can be off by half or more either way.</p>"
        )
        if gb > room:
            out += (
                f"<p class=bad>That is more than this card can hold, about "
                f"{room:.1f} GB even with the older maps removed. Lower the zooms."
                "</p>"
            )
        return out

    def start(
        self, plan: dict[str, Any] | None = None, sharper: list[str] | None = None
    ) -> str:
        """Start the planned pull, or say why not; one pull at a time.

        ``plan`` is one kept from before; else the one the page made last.
        """
        with self.pull_lock:
            if self.pull and self.pull.state["running"]:
                return "A pull is already running."
            plan = plan or self.plan
            if not plan:
                return "Pick the area first."
            if not self.online():
                return NO_INTERNET
            self.pull = Pull(
                self.mb,
                self.staging,
                self.maps_dir,
                plan["maps"],
                plan["bbox"],
                self.request,
                handed_over=self.unfinished.forget,
            )
            self.unfinished.save(plan, sharper)
            self.pull.start()
            return "Map pull started."

    def stop_pull(self) -> None:
        """Stop the download until someone asks to go on."""
        if kept := self.unfinished.read():
            self.unfinished.save(kept, kept.get("sharper"), stopped=True)
        if self.pull:
            self.pull.stop()

    def start_places(self, form: dict[str, str]) -> str:
        """Download the ticked kinds for the planned area, or say why not."""
        kinds = [
            x.ident
            for x in ftx_points.LAYERS
            if f"kind-{x.ident}" in form or f"tier-{x.tier}" in form
        ]
        with self.pull_lock:
            if self.places_fetch and self.places_fetch.state["running"]:
                return "Places are already downloading."
            if not self.plan:
                return "Pick the area first."
            if not kinds and not ftx_places.read_set(self.places):
                return "No places ticked."
            if kinds and not self.online():
                return NO_INTERNET
            self.places_fetch = ftx_places.Fetch(
                kinds,
                region_bbox(self.plan["bbox"]),
                self.request,
                lambda: request_waiting(self.staging),
            )
            self.places_fetch.start()
            return "Places are downloading." if kinds else "Places are being removed."

    def users(self, form: dict[str, str]) -> bytes:
        """Create users and show their passwords once."""
        names = parse_usernames(form.get("names", ""))
        try:
            rows = add_users(names, self.admin_password(), self.api())
        except (OSError, http.client.HTTPException) as e:
            raise SetupError("the TAK server did not answer; nobody was added") from e
        self.added += [n for n, _pw, outcome in rows if outcome == "created"]
        self.copy_due()
        trs = "".join(
            f"<tr><td>{html.escape(n)}</td><td><code>{html.escape(pw)}</code></td>"
            f"<td>{html.escape(o)}</td></tr>"
            for n, pw, o in rows
        )
        body = (
            card(
                "<p>Print or note these now: the passwords are not stored and are not "
                "shown again.</p>"
                f"<table><tr><th>User</th><th>Password</th><th></th></tr>{trs}</table>"
                "<p>Next, under People, open the accounts and select <b>Phone "
                "file</b> for each person: iTAK joins with the file, not with the "
                "password.</p>"
            )
            + "<p><a href=./>Back</a></p>"
        )
        return page("New users", body)


def disconnect_page(csrf: str, review: str) -> bytes:
    """Show the scope of a native service restart before requesting it."""
    return page(
        "Disconnect everyone?",
        '<div class="card warn"><p>This restarts the TAK connection service. '
        "<strong>Every connected native TAK client on this host loses its "
        "connection</strong>, including the gateway. Messages sent during the "
        "interruption may be missed.</p>"
        "<p>Check the blocked account first. Warn participants using the "
        "fallback channel. After the restart, verify that the blocked device "
        "cannot reconnect and another participant receives a new message.</p>"
        '<form method=post action=disconnect class="disconnect">'
        f"<input type=hidden name=csrf value={csrf}>"
        f"<input type=hidden name=review value={review}>"
        "<p><button name=decision value=cancel>Cancel</button></p>"
        "<p><button name=decision value=confirm>Disconnect everyone now</button></p>"
        "</form></div>",
    )


def handover_page(csrf: str, review: str) -> bytes:
    """Say what a handover does before asking for it."""
    return page(
        "Hand over to the backup MULE?",
        '<div class="card warn"><p>The backup MULE becomes the main MULE. Everyone '
        "keeps "
        "their account and their app reconnects by itself.</p><ul>"
        "<li><b>TAK stops for about 2 minutes</b>, in about 2 minutes from now.</li>"
        "<li>Messages and points sent in the next 5 minutes may not reach everyone. "
        "Tell people first.</li>"
        "<li>Nobody new can join meanwhile, and nothing can be changed on this "
        "page.</li>"
        "<li><b>Leave this MULE on</b> until this page, opened again, says that the "
        "standby holds the newest copy.</li></ul>"
        "<p>If the backup MULE does not take over, this MULE goes on as the main "
        "MULE and says "
        "why.</p>"
        "<form method=post action=handover>"
        f"<input type=hidden name=csrf value={csrf}>"
        f"<input type=hidden name=review value={review}>"
        "<p><button name=decision value=cancel>Cancel</button></p>"
        "<p><button name=decision value=confirm>Hand over now</button></p>"
        "</form></div>",
    )


def reset_page(csrf: str, review: str, name: str, wifi: str, note: str) -> bytes:
    """Say what starting again does, and show the Wi-Fi password it will use."""
    return page(
        "Start again after a lost mule?",
        (f"<p class=bad>{html.escape(note)}.</p>" if note else "")
        + '<div class="card warn"><p><b>This cannot be undone.</b></p><ul>'
        "<li><b>New:</b> the Wi-Fi password, the key between mules, the radio "
        "channel, the join code, the administrator password and every TAK "
        "account.</li>"
        "<li><b>Deleted here:</b> positions, chat, pins and accounts. A copy is "
        "saved on this mule first.</li>"
        "<li><b>Kept:</b> maps, places, the exercise's name and settings.</li>"
        "<li>TAK stops for up to 10 minutes. Then everyone joins again: phones get a "
        "new file and radios scan the new code.</li></ul>"
        "<p>What is on the lost mule can still be read by whoever has it.</p>"
        "<form method=post action=reset>"
        f"<input type=hidden name=csrf value={csrf}>"
        f"<input type=hidden name=review value={review}>"
        f"<h3>1. Write this down now</h3><p>New password for the Wi-Fi "
        f"<b>{html.escape(name)}</b>:</p><p><code>{wifi}</code></p>"
        "<label><input type=checkbox name=noted value=yes> I wrote it down</label>"
        "<h3>2. Choose a new administrator password</h3>"
        f"<label>New password ({MIN_ADMIN_PASSWORD} or more characters)"
        "<input name=password type=password autocomplete=new-password></label>"
        "<label>The same again<input name=password2 type=password "
        "autocomplete=new-password></label>"
        "<p><button name=decision value=cancel>Cancel</button></p>"
        "<p><button name=decision value=confirm>Start again now</button></p>"
        "</form></div>",
    )


def form_parts(content_type: str, body: bytes) -> dict[str, tuple[str, bytes]]:
    """Return a multipart form's fields: each name's file name and bytes.

    A body that is not multipart/form-data gives nothing. Python's own email
    parser reads it (RFC 7578 forms are MIME multipart), so no package is added.
    """
    import email.parser
    import email.policy

    if not content_type.lower().startswith("multipart/form-data"):
        return {}
    head = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode()
    message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(head + body)
    if not message.is_multipart():
        return {}
    out: dict[str, tuple[str, bytes]] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if isinstance(name, str) and name not in out:
            data = part.get_payload(decode=True)
            out[name] = (
                part.get_filename() or "",
                data if isinstance(data, bytes) else b"",
            )
    return out


def make_handler(wiz: Wizard) -> type:
    """Build the request handler class bound to one Wizard."""

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "ftx-setup"

        def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
            # An open Operations page asks every 10 s: that would fill the log.
            if code == 200 and self.path.startswith(SETUP_PREFIX + "operations"):
                return
            # Older clients put grants in the path. Record the outcome only.
            self.log_message("HTTP %s", code)

        def log_message(self, fmt: str, *args: object) -> None:
            sys.stderr.write("setup: " + fmt % args + "\n")

        def _sid(self) -> str | None:
            for part in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == "ftxsetup":
                    return v
            return None

        def _send(
            self,
            body: bytes,
            status: int = 200,
            cookie: str = "",
            ctype: str = "text/html; charset=utf-8",
            csp: str = PAGE_CSP,
            cache: str = "no-store",
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", cache)
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", csp)
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self.wfile.write(body)

        def _host(self, body: bytes) -> None:
            """Send a page that asks this server for more after it has loaded."""
            self._send(body, csp=PAGE_CSP + CALLS_HOME)

        def _redirect(self, cookie: str = "", *, fragment: str = "") -> None:
            self.send_response(303)
            self.send_header("Location", SETUP_PREFIX + fragment)
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()

        def _client(self) -> str:
            # nginx passes the phone's address; the socket's is always loopback.
            return self.headers.get("X-Real-IP") or self.client_address[0]

        def _login_page(self, note: str = "") -> None:
            msg = problem(note)
            self._send(
                page(
                    "MULE setup",
                    msg
                    + card(
                        "<form method=post action=login><label>The TAK "
                        "administrator's password<input name=password "
                        "type=password autocomplete=current-password required>"
                        "</label><button class=primary>Sign in</button></form>"
                    ),
                ),
                401 if note else 200,
            )

        def _start_points(
            self, csrf: str, query: dict[str, str], note: str = ""
        ) -> None:
            body = wiz.start_page.body(csrf, query, note)
            self._host(page("Starting points", body))

        def _join_closed(self) -> None:
            self._send(
                page(
                    "Joining is off",
                    "<p>Ask the exercise administrator for an account.</p>",
                ),
                410,
            )

        def _join_page(
            self, note: str = "", typed: dict[str, str] | None = None, status: int = 200
        ) -> None:
            """Show the sign-up form, filled in from the code's QR if it was used."""
            typed = typed or {}
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            was = ftx_person.joined_from(self.headers.get("Cookie") or "")
            if wiz.in_setup_mode() or (
                wiz.sign_up.code() is None and (not was or "again" in query)
            ):
                return self._join_closed()
            if was and not typed and "again" not in query:
                # BB-132: a browser that joined sees who and its checks.
                name, token = was
                live = wiz.links.name(token) == name
                body = ftx_person.joined(
                    name,
                    FILE_PREFIX + token if live else None,
                    self.headers.get("User-Agent", ""),
                    wiz.service_host().removeprefix("ots."),
                    own=ftx_own_package.offer(wiz.own_package),
                )
                return self._send(
                    page(f"You joined as {name}", body),
                    csp=PAGE_CSP.replace("script-src", "script-src 'self'")
                    + CALLS_HOME,
                )
            code = typed.get("code") or query.get("code", [""])[0][:20]
            body = ftx_join.form(
                secrets.token_urlsafe(16), typed.get("callsign", ""), code
            )
            # Someone from the card's QR code sees this page first.
            line = (
                "<p class=safety>This is an exercise system. It does <b>not</b> "
                "replace your radio or 911.</p>" + ftx_look.trail("done", "now", "")
            )
            self._send(
                page("Join the exercise", line + problem(note) + card(body)), status
            )

        def _join(self, form: dict[str, str]) -> None:
            """Make the account and go to the person's own link."""
            if wiz.in_setup_mode() or wiz.sign_up.code() is None:
                return self._join_closed()
            if not wiz.sign_up_throttle.allow(self._client()):
                return self._join_page("Too many tries. Wait 10 minutes.", form, 429)
            try:
                token = wiz.join(form)
            except SetupError as e:
                return self._join_page(str(e), form, 400)
            self.log_message("%s joined with the code", wiz.links.name(token))
            self.send_response(303)
            self.send_header("Location", FILE_PREFIX + token)
            self.end_headers()

        def _person_file(self, rest: str) -> None:
            """Answer a person's own link: the steps, or the file for their app."""
            token, _, wanted = rest.partition("/")
            app = wanted.removesuffix(".zip")
            if wanted and (data := wiz.links.take(token, app)) is not None:
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header(
                    "Content-Disposition", f'attachment; filename="tak-{app}.zip"'
                )
                self.end_headers()
                self.wfile.write(data)
                return
            name = None if wanted else wiz.links.name(token)
            if name is None:
                return self._send(
                    page("Link ended", "<p>Ask the administrator for a new one.</p>"),
                    410,
                )
            steps = ftx_person.steps(
                token,
                name,
                self.headers.get("User-Agent", ""),
                wiz.links.note(token),
                wiz.service_host().removeprefix("ots."),
                own=ftx_own_package.offer(wiz.own_package),
            )
            # This page signs the browser in to the map on the same address.
            self._send(
                page(f"Connect as {name}", steps),
                # Remembered, so the join page shows who this browser is (BB-132).
                cookie=ftx_person.joined_cookie(name, token),
                # Its check script is a file of this node's (phone-check.js).
                csp=PAGE_CSP.replace("script-src", "script-src 'self'") + CALLS_HOME,
            )

        def _recording_file(self, name: str, download: bool) -> None:
            """Pass one recorded file on from the video program, as a player asks."""
            reply = ftx_video.open_recording(name, self.headers.get("Range", ""))
            if reply is None:
                return self._send(
                    page(
                        "Recording not found",
                        "<p>It was deleted, or the video program did not answer. "
                        '<a href="recordings">See the recordings</a>.</p>',
                    ),
                    404,
                )
            try:
                self.send_response(reply.status)
                for header in (
                    "Content-Type",
                    "Content-Length",
                    "Content-Range",
                    "Accept-Ranges",
                ):
                    if value := reply.getheader(header):
                        self.send_header(header, value)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                if download:
                    self.send_header(
                        "Content-Disposition",
                        f'attachment; filename="recording-{name}"',
                    )
                self.end_headers()
                while chunk := reply.read(ftx_video.CHUNK):
                    self.wfile.write(chunk)
            except OSError:
                pass  # the player went away
            finally:
                reply.close()
            return None

        def _form(self) -> dict[str, str]:
            # A negative length would read until the client closes, and text
            # would raise before any answer (security review, 2026-12-18).
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            length = max(0, min(length, MAX_FORM_BYTES))
            return {
                k: v[0]
                for k, v in urllib.parse.parse_qs(
                    self.rfile.read(length).decode("utf-8", "replace")
                ).items()
            }

        def _json(self, status: int, body: object) -> None:
            self._send(json.dumps(body).encode(), status, ctype="application/json")

        def _not_setup_wifi(self) -> None:
            self._send(
                page(
                    "Not here",
                    "<p>This node's setup page answers only on its own setup "
                    "Wi-Fi.</p>",
                ),
                403,
            )

        def _configuring(self) -> bool:
            if wiz.conf is None:
                return False
            if (wiz.conf / CONFIG_FAILED).exists():
                self._send(wiz.setup_failed_page(on_setup_wifi(self._client())), 503)
                return True
            if any(
                (wiz.conf / name).exists()
                for name in (CONFIG_PENDING, CONFIG_INSTALLING)
            ):
                message = (
                    "Setup in progress. If interrupted, check the node before use."
                )
            else:
                return False
            self._send(page("Setup unavailable", f"<p>{message}</p>", True), 503)
            return True

        def _own_package_file(self, asked: str) -> None:
            """Hand anyone on the exercise Wi-Fi the administrator's package."""
            path = ftx_own_package.serve(asked, wiz.own_package)
            if path is None:
                return self._send(
                    page(
                        "No such package",
                        "<p>The administrator's package changed or was removed. "
                        "Go back to the join page and open it again.</p>",
                    ),
                    404,
                )
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(path.stat().st_size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            # The name is ours: what the administrator called the file is not sent.
            self.send_header(
                "Content-Disposition", 'attachment; filename="mule-package.zip"'
            )
            self.end_headers()
            with path.open("rb") as f:
                shutil.copyfileobj(f, self.wfile)

        def _own_package_upload(self) -> None:
            """Take the administrator's package from the host page's form."""
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > ftx_own_package.MAX_BYTES + OWN_PACKAGE_SLACK:
                # Not read: say so, and do not wait for the rest of it.
                self.close_connection = True
                limit = ftx_own_package.MAX_BYTES // 1_000_000
                body = page(
                    "Not uploaded",
                    f"<p class=bad>The file is larger than {limit} MB.</p>"
                    "<p>Make the package smaller and upload it again.</p>"
                    f'<p><a href="{SETUP_PREFIX}">Back to setup</a></p>',
                )
                return self._send(body, http.HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            data = self.rfile.read(length)
            with wiz.changes.one() as allowed:
                if not allowed:
                    return self._send(page("Not now", f"<p>{HANDING_OVER}</p>"), 503)
                if self._configuring():
                    return
                csrf = wiz.gate.csrf(self._sid())
                if csrf is None:
                    return self._login_page()
                fields = form_parts(self.headers.get("Content-Type", ""), data)
                given = fields.get("csrf", ("", b""))[1]
                if not hmac.compare_digest(given, csrf.encode()):
                    return self._send(page("Refused", "<p>Form expired.</p>"), 403)
                filename, package = fields.get("package", ("", b""))
                try:
                    note = html.escape(wiz.save_own_package(filename, package))
                except SetupError as e:
                    note = f"<b class=bad>{html.escape(str(e))}</b>"
                    status = 400
                else:
                    self.log_message("own TAK package: %d bytes", len(package))
                    status = 200
                return self._send(
                    wiz.home(csrf, note), status, csp=PAGE_CSP + CALLS_HOME
                )

        def do_GET(self) -> None:
            if self.path.startswith(JOIN_PREFIX):
                return self._join_page()
            if self._configuring():
                return
            if wiz.in_setup_mode():
                if not on_setup_wifi(self._client()):
                    return self._not_setup_wifi()
                last = self.path.rstrip("/").rsplit("/", 1)[-1]
                if last == "host":
                    return self._send(wiz.host_form_page())
                if last == "radio-join":
                    return self._send(wiz.radio_join_page())
                if last == "parts":
                    return self._send(wiz.parts_page())
                return self._send(wiz.setup_home())
            if self.path == SETUP_PREFIX + "node/status":
                values = self.headers.get_all("Authorization", [])
                grant = re.fullmatch(
                    r"(?i:Bearer) ([A-Za-z0-9_-]{16,64})",
                    values[0] if len(values) == 1 else "",
                )
                if not grant:
                    return self._json(403, None)
                status, body = wiz.node_status(grant.group(1))
                return self._json(status, body)
            if self.path == SETUP_PREFIX + "node/ap-password":
                grant = re.fullmatch(
                    r"Bearer ([0-9a-f]{64})", self.headers.get("Authorization") or ""
                )
                pw = serve_password(wiz.conf, grant[1]) if grant and wiz.conf else None
                if pw is None:
                    return self._json(403, None)
                return self._json(200, {"password": pw})
            if self.path == SETUP_PREFIX + "node/internet":
                grant = re.fullmatch(
                    r"Bearer ([0-9a-f]{64})", self.headers.get("Authorization") or ""
                )
                on = ftx_wan.serve(wiz.conf, grant[1]) if grant and wiz.conf else None
                if on is None:
                    return self._json(403, None)
                return self._json(200, {"share": on})
            if self.path.startswith(SETUP_PREFIX + "node/"):
                return self._json(410, None)
            if self.path.startswith(SETUP_PREFIX + "replica/"):
                name = self.path[len(SETUP_PREFIX + "replica/") :]
                path = wiz.replica_file(name, self.headers.get(REPLICA_HEADER, ""))
                if path is None:
                    return self._send(b"", 403, ctype="text/plain")
                if name == MANIFEST_NAME:
                    ftx_handover.note_standby(
                        self.headers.get(ftx_handover.HOLDS_HEADER), path=wiz.holds
                    )
                return self._send(path.read_bytes(), ctype="application/octet-stream")
            if self.path.startswith(FILE_PREFIX):
                return self._person_file(self.path[len(FILE_PREFIX) :])
            if self.path.startswith(ftx_own_package.HREF):
                return self._own_package_file(self.path[len(ftx_own_package.HREF) :])
            csrf = wiz.gate.csrf(self._sid())
            if self.path == SETUP_PREFIX + "people?part":
                if csrf is None:
                    return self._send(b"", 403, ctype="text/plain")
                return self._send(wiz._accounts_html(csrf).encode())
            parts = {
                SETUP_PREFIX + "radios?part": wiz.radios_part,
                SETUP_PREFIX + "add-mule?part": wiz.mules_part,
            }
            if self.path.startswith(SETUP_PREFIX + "operations?part"):
                if csrf is None:
                    return self._send(b"", 403, ctype="text/plain")
                asked = urllib.parse.urlsplit(self.path).query
                return self._send(wiz.operations_part(asked).encode())
            if self.path in parts:
                if csrf is None:
                    return self._send(b"", 403, ctype="text/plain")
                return self._send(parts[self.path](csrf).encode())
            if csrf is None:
                return self._login_page()
            if self.path == SETUP_PREFIX + "people":
                return self._send(wiz.people_page(csrf))
            if self.path == SETUP_PREFIX + "radios":
                return self._host(wiz.radios_page(csrf))
            if self.path == SETUP_PREFIX + "add-mule":
                return self._host(wiz.mules_page(csrf))
            if asked_log := re.fullmatch(
                re.escape(SETUP_PREFIX) + r"operations-log(\?kind=([a-z]*))?", self.path
            ):
                return self._send(wiz.operations_log(asked_log[2] or ""))
            if self.path == SETUP_PREFIX + "before":
                return self._send(wiz.before_page())
            if self.path == SETUP_PREFIX + "operations":
                return self._host(wiz.operations_page(csrf))
            topo = re.fullmatch(
                re.escape(SETUP_PREFIX) + r"operations/topo/(\d{1,2})/(\d+)/(\d+)",
                self.path,
            )
            if topo:
                z, x, y = (int(v) for v in topo.groups())
                data = wiz.topo_tile(z, x, y)
                if data is None:
                    return self._send(b"", 404, ctype="image/png")
                kind = "png" if data[:4] == b"\x89PNG" else "jpeg"
                # The page asks for the same pictures every few seconds.
                keep = "private, max-age=3600"
                return self._send(data, ctype=f"image/{kind}", cache=keep)
            tile = re.fullmatch(
                re.escape(SETUP_PREFIX) + r"basemap/(\d+)/(\d+)/(\d+)", self.path
            )
            if tile:
                z, x, y = (int(v) for v in tile.groups())
                data = wiz.tiles.get((z, x, y)) or basemap_tile(
                    z, x, y, wiz.lately_online, wiz.mb, local_tile(wiz.maps_dir)
                )
                if data is None:
                    return self._send(b"", 404, ctype="image/png")
                wiz.tiles.put((z, x, y), data)
                return self._send(data, ctype="image/jpeg")
            asked = urllib.parse.urlsplit(self.path)
            if asked.path == SETUP_PREFIX + "recordings":
                query = dict(urllib.parse.parse_qsl(asked.query))
                body = (
                    wiz.recording_delete_page(csrf, query["delete"])
                    if "delete" in query
                    else wiz.recordings_page(csrf)
                )
                return self._send(body, csp=PAGE_CSP + RECORDING_CSP)
            if asked.path.startswith(SETUP_PREFIX + "recordings/"):
                name = asked.path.removeprefix(SETUP_PREFIX + "recordings/")
                return self._recording_file(name, "download=1" in asked.query)
            if asked.path == SETUP_PREFIX + "find":
                words = urllib.parse.parse_qs(asked.query).get("q", [""])[0]
                return self._json(200, wiz.finder.find(words))
            if asked.path == SETUP_PREFIX + "start-points":
                query = urllib.parse.parse_qsl(asked.query)
                return self._start_points(csrf, dict(query))
            if self.path == SETUP_PREFIX + "invite":
                return self._send(wiz.invite_page())
            if self.path == SETUP_PREFIX + "ots":
                # Marked as the administrator's, then to OpenTAKServer's own pages.
                self.send_response(303)
                self.send_header("Location", "/dashboard")
                self.send_header("Set-Cookie", OTS_MARK)
                self.end_headers()
                return None
            return self._host(wiz.home(csrf))

        def do_POST(self) -> None:
            if self.path == OWN_PACKAGE_UPLOAD:
                return self._own_package_upload()
            # Read first: a slow phone must not hold up a handover.
            form = self._form()
            if self.path == SETUP_PREFIX + "login":
                return self._post(form)  # to see how a handover stands
            with wiz.changes.one() as allowed:
                if allowed:
                    return self._post(form)
            if self.path == SETUP_PREFIX + "node/request":
                return self._json(503, {"error": HANDING_OVER})
            return self._send(page("Not now", f"<p>{HANDING_OVER}</p>"), 503)

        def _post(self, form: dict[str, str]) -> None:
            action = self.path.rstrip("/").rsplit("/", 1)[-1]
            if (
                action == "retry-setup"
                and wiz.conf is not None
                and (wiz.conf / CONFIG_FAILED).exists()
                and on_setup_wifi(self._client())
            ):
                try:
                    wiz.request({"retry_configure": True})
                except SetupError as e:
                    return self._send(wiz.setup_failed_page(True, str(e)), 409)
                return self._send(wiz.setup_failed_page(False, retrying=True), 202)
            if self._configuring():
                return
            if wiz.in_setup_mode():
                if not on_setup_wifi(self._client()):
                    return self._not_setup_wifi()
                try:
                    if wiz.ap_open():
                        if action == "ap-password":
                            return self._send(wiz.set_ap_password(form))
                        return self._send(wiz.setup_home(), 409)
                    if action == "host":
                        try:
                            return self._send(wiz.setup_host(form))
                        except SetupError as e:
                            # Stay on the host's step: the details were just typed.
                            return self._send(wiz.host_form_page(str(e), form), 400)
                    if action == "client":
                        return self._send(wiz.setup_client_start())
                    if action == "parts":
                        try:
                            wiz.parts.save(form)
                        except ftx_hardware.ChoiceError as e:
                            return self._send(wiz.parts_page(str(e)), 400)
                        return self._send(wiz.setup_home())
                    if action == "radio-join":
                        try:
                            return self._send(wiz.setup_radio_join(form))
                        except SetupError as e:
                            return self._send(wiz.radio_join_page(str(e)), 400)
                except SetupError as e:
                    return self._send(wiz.setup_home(str(e)), 400)
                return self._send(wiz.setup_home())
            if self.path.startswith(JOIN_PREFIX):
                return self._join(form)
            if self.path == SETUP_PREFIX + "node/request":
                origin = self._client()
                if not in_join_network(origin):
                    # Joining nodes ask from the HaLow side (join_network()).
                    return self._json(403, {"error": "not from a joining node"})
                if not wiz.join_throttle.allow("node:" + origin):
                    return self._json(429, {"error": "too many requests"})
                return self._json(200, wiz.node_request(origin))
            action = self.path.rstrip("/").rsplit("/", 1)[-1]
            if action == "login":
                try:
                    sid = wiz.gate.login(form.get("password", ""), self._client())
                except SignInUnavailable:
                    return self._send(
                        page(
                            "Administrator sign-in unavailable",
                            "<p>Wait for the local TAK service to recover before "
                            "trying again. Repeated attempts can lock sign-in.</p>"
                            f'<p><a href="{SETUP_PREFIX}">Return to sign-in</a></p>',
                        ),
                        http.HTTPStatus.SERVICE_UNAVAILABLE,
                    )
                if sid is None:
                    note = (
                        f"Too many attempts. Wait {LOCKOUT_S // 60} minutes, or "
                        "sign in by cable: connect a laptop to this MULE's "
                        "network port and open "
                        f"https://{wiz.cable_address()}/setup/"
                        if wiz.gate.locked(self._client())
                        else "That password is not right."
                    )
                    return self._login_page(note)
                return self._redirect(
                    f"ftxsetup={sid}; Path={SETUP_PREFIX}; HttpOnly; Secure; "
                    "SameSite=Strict"
                )
            csrf = wiz.gate.csrf(self._sid())
            if csrf is None:
                return self._login_page()
            if not hmac.compare_digest(form.get("csrf", "").encode(), csrf.encode()):
                return self._send(page("Refused", "<p>Form expired.</p>"), 403)
            try:
                if action == "plan":
                    return self._send(wiz.make_plan(form, csrf))
                if action == "start":
                    note = wiz.start_maps(form)
                    return self._host(wiz.home(csrf, html.escape(note)))
                if action == "sharper":
                    note = wiz.sharper.from_form(form)
                    return self._host(wiz.home(csrf, html.escape(note)))
                if action == "sharper-stop":
                    wiz.sharper.halt()
                    return self._redirect()
                if action == "go-on":
                    return self._host(wiz.home(csrf, html.escape(wiz.go_on())))
                if action == "stop" and wiz.pull:
                    wiz.stop_pull()
                    return self._redirect()
                if action == "users":
                    return self._send(wiz.users(form))
                if action == "places-notes":
                    wiz.request({"places_notes": form.get("set") == "on"})
                    note = (
                        "Places with notes in ATAK and WinTAK are being turned "
                        + ("on" if form.get("set") == "on" else "off")
                        + ". The other MULEs follow within a few minutes."
                    )
                    return self._host(wiz.home(csrf, note))
                if action == "own-package-remove":
                    ftx_own_package.remove(wiz.own_package)
                    note = "The package is no longer offered."
                    return self._host(wiz.home(csrf, note))
                if action == "operations-place":
                    return self._host(wiz.set_place(form, csrf))
                if action == "signup":
                    if form.get("set") == "on":
                        wiz.sign_up.turn_on()
                    else:
                        wiz.sign_up.turn_off()
                    self.log_message("joining with a code: %s", form.get("set") == "on")
                    return self._redirect()
                if action == "phone-file":
                    return self._send(wiz.phone_file(form))
                if action == "block":
                    return self._host(wiz.home(csrf, html.escape(wiz.block(form))))
                if action == "review-disconnect":
                    if pending := wiz.disconnect_pending():
                        raise SetupError(pending)
                    review = wiz.gate.review_disconnect(self._sid() or "")
                    return self._send(disconnect_page(csrf, review))
                if action == "ap-password":
                    return self._send(wiz.set_ap_password(form))
                if action == "clock":
                    return self._host(wiz.home(csrf, html.escape(wiz.set_clock(form))))
                if action == "review-handover":
                    if why := wiz.handover_refused():
                        raise SetupError(f"Not possible now. {why}.")
                    review = wiz.gate.review_disconnect(self._sid() or "", "handover")
                    return self._send(handover_page(csrf, review))
                if action == "review-reset":
                    review = wiz.gate.review_disconnect(self._sid() or "", "reset")
                    return self._send(wiz.review_reset(csrf, review))
                if action in ("disconnect", "handover", "reset"):
                    review = form.get("review", "")
                    if not wiz.gate.consume_disconnect(
                        self._sid() or "", review
                    ) or not review.startswith(f"{action}."):
                        return self._send(
                            page("Review expired", '<a href="./">Return to setup</a>'),
                            403,
                        )
                    if form.get("decision") != "confirm":
                        return self._redirect()
                    if action == "reset":
                        try:
                            return self._send(wiz.start_over(form))
                        except SetupError as e:
                            # The same Wi-Fi password: it may be on paper already.
                            sid = self._sid() or ""
                            again = wiz.gate.review_disconnect(sid, "reset")
                            return self._send(wiz.review_reset(csrf, again, str(e)))
                    act = wiz.disconnect if action == "disconnect" else wiz.hand_over
                    return self._host(wiz.home(csrf, html.escape(act())))
                if action == "approve":
                    return self._host(wiz.home(csrf, html.escape(wiz.approve(form))))
                if action == "remove-node":
                    note = html.escape(wiz.remove_node(form))
                    return self._host(wiz.home(csrf, note))
                if action == "lend":
                    return self._host(wiz.home(csrf, html.escape(wiz.lend(form))))
                if action == "internet":
                    note = html.escape(wiz.share_internet(form))
                    return self._host(wiz.home(csrf, note))
                if action == "pins-for":
                    return self._host(wiz.home(csrf, html.escape(wiz.pins_for(form))))
                if action == "team-marker":
                    note = html.escape(wiz.team_marker(form))
                    return self._host(wiz.home(csrf, note))
                if action == "video":
                    note = html.escape(wiz.video(form))
                    wiz.wait_switch("video", form)
                    return self._host(wiz.home(csrf, note))
                if action == "voice":
                    note = html.escape(wiz.voice(form))
                    wiz.wait_switch("voice", form)
                    return self._host(wiz.home(csrf, note))
                if action == "recordings":
                    note = html.escape(wiz.recordings(form))
                    wiz.wait_switch("recordings", form)
                    return self._host(wiz.home(csrf, note))
                if action == "tak-map":
                    note = html.escape(wiz.tak_map(form))
                    wiz.wait_switch("tak_map", form)
                    return self._host(wiz.home(csrf, note))
                if action == "recording-delete":
                    name = form.get("id", "")
                    note = (
                        ftx_video.delete_recording(name)
                        if form.get("decision") == "confirm"
                        and ftx_recordings.NAME.fullmatch(name)
                        else "Nothing was deleted."
                    )
                    return self._send(
                        wiz.recordings_page(csrf, note), csp=PAGE_CSP + RECORDING_CSP
                    )
                if action == "start-points":
                    try:
                        note = html.escape(wiz.start_page.act(form))
                    except (SetupError, ValueError) as e:
                        note = f"<b class=bad>{html.escape(str(e))}</b>"
                    note = f"<p class=note>{note}</p>"
                    return self._start_points(csrf, form, note)
                if action == "refuse":
                    return self._host(wiz.home(csrf, html.escape(wiz.refuse(form))))
                if action == "radios":
                    try:
                        wiz.start_radios(form)
                    except SetupError as e:
                        return self._host(wiz.radios_page(csrf, str(e)))
                    # Reloading the page must not set the radios up again.
                    return self._redirect(fragment="radios")
                if action == "add-mule":
                    try:
                        note = f"<p class=note>{html.escape(wiz.approve(form))}</p>"
                    except SetupError as e:
                        note = problem(str(e))
                    return self._host(wiz.mules_page(csrf, note))
            except (SetupError, ValueError) as e:
                return self._host(
                    wiz.home(csrf, f"<b class=bad>{html.escape(str(e))}</b>")
                )
            return self._redirect()

    return Handler


# --- command line -------------------------------------------------------------


def read_env(path: Path, key: str) -> str:
    """One KEY=VALUE from an env file."""
    for line in path.read_text("utf-8").splitlines():
        k, _, v = line.partition("=")
        if k.strip() == key:
            return v.strip()
    raise SystemExit(f"{key} is not in {path}")


def join_by_radio(
    conf: Path,
    ask: dict[str, Any],
    staging: Path,
    sys_net: Path = SYS_NET,
    join: Callable[..., int] | None = None,
    run: Callable[..., Any] = subprocess.run,
) -> int:
    """As root: bring up the mesh radio a node in setup mode joins the host by.

    The page's request is checked again here: the code, and a radio this node
    really has, of the bearer named.
    """
    import yaml

    if not (conf / SETUP_MARKER).exists():
        print("radio join refused: this node is already set up", file=sys.stderr)
        return 1
    try:
        code = parse_join_code(str(ask.get("code", "")))
    except SetupError as e:
        print(f"radio join refused: {e}", file=sys.stderr)
        return 1
    link = {"interface": ask.get("interface"), "bearer": ask.get("bearer")}
    if link not in (detect_mesh_links(sys_net) or []):
        print("radio join refused: no such mesh radio", file=sys.stderr)
        return 1
    render = _load("ftx_render", HERE / "ftx_render.py")
    dep = yaml.safe_load((conf / "deployment.yml").read_text("utf-8"))
    mesh_exists = (sys_net / JOIN_MESH).exists()
    try:
        steps = radio_join_commands(
            link, code, render.load_region(dep["region"]), mesh_exists=mesh_exists
        )
    except (SetupError, render.DeploymentError) as e:
        print(f"radio join refused: {e}", file=sys.stderr)
        return 1
    # This runs in ftx-maps-apply.service, which ends in a second or two, and
    # systemd.kill(5) then kills what it started: KillMode= "Defaults to
    # control-group", "all remaining processes in the control group of this
    # unit will be killed on unit stop". So the supplicant gets a service of
    # its own (BB-72); "-B" returns once the radio is set up, or fails.
    supplicant, *rest = steps
    own = f"--unit={RADIO_JOIN_UNIT}"
    kept = [SYSTEMD_RUN, "--quiet", "--collect", own, "--property=Type=forking"]
    # A code typed again replaces the one before. Nothing to stop is no error.
    run(
        ["/usr/bin/systemctl", "stop", RADIO_JOIN_UNIT],
        capture_output=True,
        check=False,
    )
    return (join or join_uplink)(
        staging,
        mesh_exists=mesh_exists,
        port=link["interface"],
        steps=[[*kept, *supplicant], *rest],
    )


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "command",
        choices=["serve", "apply", "sync", "maps-here", "manifest", "setup-mode"],
    )
    p.add_argument("--conf", type=Path, default=Path("/etc/fml-ftx"))
    p.add_argument("--state", type=Path, default=Path("/var/lib/fml-ftx/setup"))
    p.add_argument("--maps", type=Path, default=Path("/var/lib/fml-ftx/maps"))
    p.add_argument("--places", type=Path, default=ftx_places.FOLDER)
    p.add_argument("--tools", type=Path, default=HERE.parent.parent / "tools")
    p.add_argument("--listen", default="127.0.0.1:8090")
    p.add_argument("--api", default="http://127.0.0.1:8081")
    p.add_argument("--from", dest="source", help="the host, http://<address> (sync)")
    a = p.parse_args(argv)
    staging = a.state / "staging"
    mb = tools_module(a.tools)
    if a.command == "setup-mode":
        wifi = setup_mode(a.conf)
        print(f"setup Wi-Fi {wifi['ssid']}")
        return 0
    if a.command == "maps-here":
        for name in keep_maps_here(a.conf, a.maps):
            print(f"map {name} is not on this node yet; it is copied from the host")
        return 0
    if a.command == "manifest":
        import yaml

        dep = yaml.safe_load((a.conf / "deployment.yml").read_text())
        publish_manifest(a.maps, list(dep.get("maps") or []))
        return 0
    if a.command == "apply":
        req = staging / REQUEST
        if (a.conf / CONFIG_PENDING).exists():
            return apply_configuration(a.conf, req, {})
        body = json.loads(req.read_text())
        if body.get("configure"):
            # Stays in place until its private copy is durable.
            return apply_configuration(a.conf, req, body["configure"])
        if body.get("retry_configure") and (a.conf / CONFIG_FAILED).exists():
            return retry_configuration(a.conf, req)
        req = claim_request(staging)
        body = json.loads(req.read_text())
        if body.get("uplink"):
            req.unlink()
            port = body.get("port", UPLINK_PORT)
            found = ftx_hardware.scan()
            if port != UPLINK_PORT and not (found and port in found.ports):
                print("cable join refused: no such port", file=sys.stderr)
                return 1
            steps = uplink_for_join(mesh_exists=(SYS_NET / JOIN_MESH).exists())
            return join_uplink(
                staging,
                port=port,
                steps=[[port if x == UPLINK_PORT else x for x in cmd] for cmd in steps],
            )
        if body.get("radio_join"):
            req.unlink()
            return join_by_radio(a.conf, body["radio_join"], staging)
        if "ap_password" in body:
            req.unlink()
            try:
                apply_password(a.conf, str(body["ap_password"]), SETUP_MARKER)
            except (PasswordError, OSError, subprocess.CalledProcessError) as e:
                print(f"Wi-Fi password not changed: {e}", file=sys.stderr)
                report_step(staging, "wifi-password", str(e))
                return 1
            if (a.conf / SETUP_MARKER).exists():
                note_wifi_password(a.conf, str(body["ap_password"]))
            report_step(staging, "wifi-password", None)
            print("Wi-Fi password changed")
            if Path(REPLICA_EXPORT_UNIT).exists():
                # The standby's copy of this host holds the password too.
                subprocess.run(
                    [
                        "/usr/bin/systemctl",
                        "start",
                        "--no-block",
                        "ftx-replica-export.service",
                    ],
                    check=False,
                )
            return 0
        if "pins_iphone_only" in body:
            req.unlink()
            write_pins_for(a.conf, body["pins_iphone_only"] is True)
            return 0
        if "lend" in body:
            req.unlink()  # it holds the password of the lender's network
            try:
                ftx_lend.asked(body["lend"])
            except ftx_lend.LendError as e:
                report_step(staging, "internet", str(e))
                return 1
            report_step(staging, "internet", None)
            return 0
        if "share_internet" in body:
            req.unlink()
            ftx_wan.set_share(a.conf, body["share_internet"] is True)
            return 0
        if "team_marker" in body:
            req.unlink()
            try:
                ftx_team.write(a.conf, body["team_marker"])
            except ValueError as e:
                print(f"team marker refused: {e}", file=sys.stderr)
                return 1
            return 0
        if "video" in body:
            req.unlink()
            try:
                ftx_video.write(a.conf, body["video"])
            except ValueError as e:
                print(f"live video refused: {e}", file=sys.stderr)
                return 1
            return 0
        if "voice" in body:
            req.unlink()
            try:
                ftx_voice.write(a.conf, body["voice"])
            except ValueError as e:
                print(f"voice refused: {e}", file=sys.stderr)
                return 1
            return 0
        if "recordings" in body:
            req.unlink()
            try:
                ftx_recordings.write(a.conf, body["recordings"])
            except ValueError as e:
                print(f"recordings refused: {e}", file=sys.stderr)
                return 1
            return 0
        if "tak_map" in body:
            req.unlink()
            try:
                write_tak_map(a.conf, body["tak_map"])
            except ValueError as e:
                print(f"TAK-style map refused: {e}", file=sys.stderr)
                return 1
            return 0
        if "refuse_radios" in body:
            req.unlink()
            write_refused(a.conf, [str(n) for n in body["refuse_radios"]])
            print("refused radios written; the gateway reads them at its next packet")
            return 0
        if "blocklist" in body:
            req.unlink()
            changed = write_blocked(
                a.conf,
                [str(n) for n in body["blocklist"]],
                lambda: subprocess.run(
                    ["/usr/bin/systemctl", "reload", "nginx.service"], check=True
                ),
            )
            print("8443 blocklist", "updated" if changed else "unchanged")
            if changed and Path(REPLICA_EXPORT_UNIT).exists():
                # Give the standby the new block now, not at the next export
                # (Program Owner, 2026-12-18). systemctl(1): "--no-block Do
                # not synchronously wait for the requested operation to
                # finish."
                subprocess.run(
                    [
                        "/usr/bin/systemctl",
                        "start",
                        "--no-block",
                        "ftx-replica-export.service",
                    ],
                    check=False,
                )
            return 0
        if "radios" in body:
            req.unlink()
            asked = [str(d) for d in body["radios"]][: ftx_again.MOST]
            ftx_again.begin(staging, asked)
            for dev in asked:
                set_up_radio(a.conf, staging, dev, radio_devices(), run_radio_tool)
            return 0
        if "clock_offset" in body:
            req.unlink()
            # ftx_clock.py set-offset: the administrator's phone, one source.
            r = subprocess.run(  # noqa: S603 - fixed program
                [
                    sys.executable,
                    str(HERE / "ftx_clock.py"),
                    "set-offset",
                    str(float(body["clock_offset"])),
                ],
                check=False,
            )
            return r.returncode
        if "handover" in body:
            req.unlink()
            # What the last one ended with says nothing about this one.
            ftx_handover.STATE_FILE.unlink(missing_ok=True)
            # Its own unit: it takes minutes, and other requests must not wait.
            r = subprocess.run(
                ["/usr/bin/systemctl", "start", "--no-block", "ftx-handover.service"],
                check=False,
            )
            return r.returncode
        if "reset" in body:
            req.unlink()
            import ftx_reset

            why = ftx_reset.begin_from_page(a.conf, body["reset"])
            report_step(staging, "reset", why)
            return 1 if why else 0
        if "disconnect" in body:
            req.unlink()
            if body["disconnect"] is not True or (a.conf / RELOAD_PENDING).exists():
                print(
                    "Disconnect refused. Check the blocklist and retry.",
                    file=sys.stderr,
                )
                report_step(staging, "disconnect", "the blocklist is still loading")
                return 1
            try:
                subprocess.run(
                    ["/usr/bin/systemctl", "restart", "eud_handler_ssl.service"],
                    check=True,
                )
            except subprocess.CalledProcessError:
                report_step(staging, "disconnect", "the TAK service did not restart")
                raise
            report_step(staging, "disconnect", None)
            print("CoT service restarted. Check client reconnection.")
            return 0
        if "places_notes" in body:
            req.unlink(missing_ok=True)
            try:
                listed = ftx_places.set_notes(body["places_notes"] is True, a.places)
            except (OSError, ValueError) as e:
                print(f"places with notes not changed: {e}", file=sys.stderr)
                report_step(staging, "places_notes", str(e))
                return 1
            report_step(staging, "places_notes", None)
            print("places with notes:", "on" if listed["notes"] else "off")
            return 0
        if "places" in body:
            req.unlink(missing_ok=True)
            # Not apply(): it hashes every map and restarts the map server.
            try:
                listed = ftx_places.install(body["places"], a.places)
            except Exception as e:
                print(f"places not installed: {e}", file=sys.stderr)
                report_step(staging, "places", str(e))
                return 1
            report_step(staging, "places", None)
            print("places now:", ", ".join(e["id"] for e in listed["layers"]) or "none")
            return 0
        render = _load("ftx_render", HERE / "ftx_render.py")
        try:
            installed = apply(
                staging,
                a.maps,
                a.conf,
                mb,
                render,
                restart=lambda: subprocess.run(
                    # restart, not try-restart: Martin is not running on a
                    # node that had no maps (its unit's condition).
                    ["/usr/bin/systemctl", "restart", "ftx-martin.service"],
                    check=False,
                ),
                req_path=req,
            )
        except Exception as e:
            # Kept for a person to read; a later request may already wait.
            if req.exists():
                os.replace(req, staging / "request.failed")
            (staging / "apply-error.txt").write_text(f"{e}\n")
            print(f"apply refused: {e}", file=sys.stderr)
            return 1
        (staging / "apply-error.txt").unlink(missing_ok=True)
        print("maps now:", ", ".join(installed))
        return 0
    if a.command == "sync":
        if not a.source:
            p.error("sync needs --from")
        route = lambda: host_bearer(node_conf=a.conf / "node.json")  # noqa: E731
        sync_places(a.source.rstrip("/"), staging, route, folder=a.places)
        try:
            done = sync(
                a.source.rstrip("/"),
                a.maps,
                staging,
                request_apply(staging),
                online=internet_ok,
                from_source=lambda m, st: pull_from_source(mb, m, st, mb.fetch_http),
                route=route,
            )
        except PathRefused as e:
            # Not a failure: the timer asks again, and the part copied is kept.
            print(e)
            return 0
        print("copied" if done else "current")
        return 0
    # Left by a power cut in the middle of a root step: nothing will finish it.
    (staging / WORKING).unlink(missing_ok=True)
    api = lambda: OtsApi(a.api)  # noqa: E731
    wiz = Wizard(
        Gate(admin_verifier(api)),
        mb,
        staging,
        a.maps,
        admin_password=lambda: read_env(a.conf / "ots-admin.env", "OTS_ADMIN_PASSWORD"),
        api=api,
        conf=a.conf,
        places=a.places,
    )
    if wiz.sharper.resume():
        print("going on with the sharper pictures", flush=True)
    threading.Thread(target=wiz.watch_pull, daemon=True).start()
    host, _, port = a.listen.rpartition(":")
    server = http.server.ThreadingHTTPServer((host, int(port)), make_handler(wiz))
    print(f"setup wizard on {a.listen}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
