"""One person's TAK connection file, and the link that hands it over (B-36).

iTAK does not join with a name and password here (BB-54), so each person gets a
file with the server's address, its certificate authority and their own identity.
OpenTAKServer makes the file but then lists it for everyone who is signed in, and
it holds the person's private key (BB-55). So only the setup page makes one, takes
it and deletes the listing at once; nginx refuses the same request from anyone else.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any, Protocol

#: The app and the end of OpenTAKServer's file name for it (1.8.4, generate_zip).
APPS = {"iphone": "_CONFIG_iTAK.zip", "android": "_CONFIG.zip"}
LINK_S = 60 * 60
#: Left after the first download, for a phone that has to fetch it again.
AFTER_DOWNLOAD_S = 10 * 60
#: Making a key takes a Pi a few seconds.
MAKE_TIMEOUT_S = 60


class Session(Protocol):
    """ftx_setup.OtsApi, signed in as the administrator."""

    base: str
    opener: urllib.request.OpenerDirector


class PersonError(RuntimeError):
    """The file could not be made or taken back from the listing."""


def call(
    api: Session, path: str, host: str, method: str = "GET", body: dict | None = None
) -> bytes:
    """One request in the administrator's session, under the service's name.

    OpenTAKServer writes the name it was asked by into the file as the server's
    address; asked on loopback without it, the phone would get 127.0.0.1.
    """
    request = urllib.request.Request(  # noqa: S310 (loopback http)
        api.base + path,
        None if body is None else json.dumps(body).encode(),
        {"Content-Type": "application/json", "Host": host},
        method=method,
    )
    try:
        with api.opener.open(request, timeout=MAKE_TIMEOUT_S) as r:
            data: bytes = r.read()
    except urllib.error.HTTPError as e:
        raise PersonError(f"the TAK server answered HTTP {e.code}") from e
    return data


def connection_files(api: Session, name: str, host: str) -> dict[str, bytes]:
    """Make this person's files, and leave none behind."""
    wanted = {f"{name}{end}": app for app, end in APPS.items()}

    def listed() -> list[dict[str, Any]]:
        page = json.loads(call(api, "/api/data_packages?per_page=1000", host))
        return [p for p in page["results"] if p["filename"] in wanted]

    files: dict[str, bytes] = {}
    try:
        call(api, "/api/certificate", host, "POST", {"username": name})
        for item in listed():
            path = "/api/data_packages/download?hash=" + item["hash"]
            files[wanted[item["filename"]]] = call(api, path, host)
    finally:
        for item in listed():
            call(api, "/api/data_packages?hash=" + item["hash"], host, "DELETE")
    if set(files) != set(APPS):
        raise PersonError("the TAK server did not make the file")
    return files


class Links:
    """Links that each hand over one person's files for a short time."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        """Hold nothing yet. A restart of the setup page ends every link."""
        self.clock = clock
        self._held: dict[str, tuple[str, dict[str, bytes], float]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _key(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def add(self, name: str, files: dict[str, bytes]) -> str:
        """Return a new link's token; the person's earlier link stops working."""
        token, now = secrets.token_urlsafe(24), self.clock()
        with self._lock:
            kept = {k: v for k, v in self._held.items() if v[0] != name and v[2] > now}
            self._held = {**kept, self._key(token): (name, files, now + LINK_S)}
        return token

    def name(self, token: str) -> str | None:
        """Whose link this is, or None once it has ended."""
        with self._lock:
            held = self._held.get(self._key(token))
        return held[0] if held and held[2] > self.clock() else None

    def take(self, token: str, app: str) -> bytes | None:
        """Return the file for this app, and shorten what is left of the link."""
        now = self.clock()
        with self._lock:
            held = self._held.get(self._key(token))
            if held is None or held[2] <= now or app not in held[1]:
                return None
            ends = min(held[2], now + AFTER_DOWNLOAD_S)
            self._held = {**self._held, self._key(token): (held[0], held[1], ends)}
        return held[1][app]


STEPS = """<h2>iPhone</h2><ol>
<li><a class=button href="{token}/iphone.zip">Download the iPhone file</a></li>
<li>Open iTAK. Go to Settings, Network, Servers, the plus sign, then <b>Upload
Server Package</b>, and pick the file from Downloads.</li></ol>
<h2>Android</h2><ol>
<li><a class=button href="{token}/android.zip">Download the Android file</a></li>
<li>Open ATAK. Go to Import Manager, Local SD, and pick the file from
Downloads.</li></ol>
<p class=hint>The file is your identity on TAK. Do not send it to anyone, and delete
it once your app is connected.</p>"""
