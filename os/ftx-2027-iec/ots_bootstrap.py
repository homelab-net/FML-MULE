#!/usr/bin/env python3
"""Replace OpenTAKServer's published default administrator password, once.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). OpenTAKServer 1.8.4
creates the account ``administrator`` with the password ``password`` on its
first start (opentakserver/app.py, "Creating administrator account. The
password is 'password'"). A node on an exercise access point shall not run with
a published credential, so this logs in with it and changes it to the value in
secrets.env, through OpenTAKServer's own Flask-Security change endpoint
(SECURITY_URL_PREFIX "/api" plus SECURITY_CHANGE_URL "/password/change", both in
defaultconfig.py).

It is idempotent: if the default password no longer works, it checks that the
configured one does and exits 0; if neither works it fails, because an
administrator nobody can log in as is a node nobody can run.

It also creates any ``--create-user`` account that does not exist yet, with a
random password nobody keeps: the LoRa gateway's, which authenticates by its
certificate alone, and OpenTAKServer accepts a certificate only for an existing
user whose name is its common name (eud_handler EudHandler.py handle_auth).

Usage: ots_bootstrap.py --secrets /etc/fml-ftx/ots-admin.env
                        [--create-user NAME ...] [--api URL]
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import secrets
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_USER = "administrator"
DEFAULT_PASSWORD = "password"  # noqa: S105 (upstream's published default)


class Api:
    """A cookie-holding JSON client for the OpenTAKServer web API."""

    def __init__(self, base: str) -> None:
        """Remember the base URL; nothing connects yet."""
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def post(self, path: str, body: dict[str, str]) -> tuple[int, dict]:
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

    def login(self, user: str, password: str) -> bool:
        """Return whether the credentials are accepted."""
        status, _ = self.post("/api/login", {"username": user, "password": password})
        return status == 200


def wait_up(api: Api, seconds: float) -> None:
    """Wait for the API to answer at all."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            api.post("/api/login", {})
            return
        except OSError:
            time.sleep(2)
    raise SystemExit(f"OpenTAKServer API at {api.base} did not answer in {seconds}s")


def read_secret(path: Path, key: str) -> str:
    """Read one KEY=VALUE from secrets.env."""
    for line in path.read_text("utf-8").splitlines():
        k, _, v = line.partition("=")
        if k.strip() == key:
            return v.strip()
    raise SystemExit(f"{key} is not in {path}")


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--secrets", required=True, type=Path)
    p.add_argument("--api", default="http://127.0.0.1:8081")
    p.add_argument("--wait", type=float, default=180)
    p.add_argument("--create-user", action="append", default=[])
    p.add_argument(
        "--previous",
        type=Path,
        help="an earlier ots-admin.env whose password to change from, if present",
    )
    a = p.parse_args(argv)
    new = read_secret(a.secrets, "OTS_ADMIN_PASSWORD")
    if new == DEFAULT_PASSWORD:
        print("refusing the published default administrator password", file=sys.stderr)
        return 1
    api = Api(a.api)
    wait_up(api, a.wait)
    current = DEFAULT_PASSWORD
    if a.previous and a.previous.exists() and not api.login(DEFAULT_USER, current):
        # Setup mode ran OpenTAKServer with a random password; the wizard's
        # host page chose the real one (os/ftx-2027-iec/ftx_setup.py).
        current = read_secret(a.previous, "OTS_ADMIN_PASSWORD")
    if current != new and api.login(DEFAULT_USER, current):
        status, body = api.post(
            "/api/password/change",
            {
                "password": current,
                "new_password": new,
                "new_password_confirm": new,
            },
        )
        if status != 200:
            print(f"password change refused: HTTP {status} {body}", file=sys.stderr)
            return 1
        print("administrator password replaced")
    if not Api(a.api).login(DEFAULT_USER, new):
        print("the configured administrator password does not work", file=sys.stderr)
        return 1
    if Api(a.api).login(DEFAULT_USER, DEFAULT_PASSWORD):
        print("published administrator password still accepted", file=sys.stderr)
        return 1
    print("administrator password verified; published default refused")
    admin = Api(a.api)
    admin.login(DEFAULT_USER, new)
    for name in a.create_user:
        pw = secrets.token_urlsafe(24)
        status, body = admin.post(
            "/api/user/add",
            {
                "username": name,
                "password": pw,
                "confirm_password": pw,
                "roles": ["user"],
            },
        )
        if status == 200:
            print(f"created user {name}")
        elif "exist" in json.dumps(body).lower():
            print(f"user {name} already exists")
        else:
            print(
                f"could not create user {name}: HTTP {status} {body}", file=sys.stderr
            )
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
