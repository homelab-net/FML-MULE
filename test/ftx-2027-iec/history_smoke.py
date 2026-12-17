"""Run only in the dedicated offline history job with synthetic accounts.

Usage: unshare --mount --net --pid --fork --mount-proc --kill-child
/opt/fml-ftx/ots-venv/bin/python test/ftx-2027-iec/history_smoke.py
"""

from __future__ import annotations

import http.cookiejar
import json
import os
import secrets
import ssl
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import offline_smoke
from lab_smoke import ots_bootstrap

ORIGIN = "https://ots.ftx.lan"
SECRETS = Path("/etc/fml-ftx/ots-admin.env")
CHAT = "/api/ftx/browser/"


def request(
    client: ots_bootstrap.Api,
    path: str,
    method: str = "GET",
    payload: dict | None = None,
    expected: int | tuple[int, ...] = 200,
) -> dict:
    """Only log fixed paths and response status, never content or credentials."""
    req = urllib.request.Request(  # noqa: S310
        client.base + path,
        method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={
            "Origin": ORIGIN,
            "Sec-Fetch-Site": "same-origin",
            "Content-Type": "application/json",
        },
    )
    try:
        with client.opener.open(req, timeout=10) as response:
            status, body = response.status, json.load(response)
    except urllib.error.HTTPError as error:
        status, body = error.code, {}
    if status not in ((expected,) if isinstance(expected, int) else expected):
        raise RuntimeError(
            f"{method} {path.split('?')[0]} returned {status}, expected {expected}"
        )
    return body


def history(client: ots_bootstrap.Api) -> dict[str, str]:
    """Check the response projection before comparing the synthetic messages."""
    body = request(client, CHAT + "chat/history")
    rows = body["messages"]
    if not body["bounded"] or len(rows) > 64:
        raise RuntimeError("history window is not bounded")
    if any(set(row) != {"id", "sender", "kind", "text"} for row in rows):
        raise RuntimeError("unexpected history field")
    if len({row["id"] for row in rows}) != len(rows):
        raise RuntimeError("duplicate history row")
    # Each synthetic send carries a unique token. Mapping by text alone
    # would hide a repeated delivery carrying a different database ID.
    if len({row["text"] for row in rows}) != len(rows):
        raise RuntimeError("duplicate synthetic delivery")
    return {row["text"]: row["kind"] for row in rows}


def main() -> int:
    """Check original audience and current account access with the real parser."""
    if os.getpid() != 1:
        raise RuntimeError("requires the isolated lab")
    with tempfile.TemporaryDirectory() as tmp:
        if offline_smoke.main(
            ["--secrets", str(SECRETS), "--out", str(Path(tmp) / "smoke.json")]
        ):
            return 1
    admin = ots_bootstrap.Api("http://127.0.0.1:8081")
    if not admin.login(
        "administrator", ots_bootstrap.read_secret(SECRETS, "OTS_ADMIN_PASSWORD")
    ):
        raise RuntimeError("lab administrator login failed")
    group = "Lab" + secrets.token_hex(4)
    request(admin, "/api/groups", "POST", {"name": group})

    def join(prefix: str) -> tuple[str, ots_bootstrap.Api]:
        name = prefix + secrets.token_hex(4)
        password = secrets.token_urlsafe(18)
        request(
            admin,
            "/api/user/add",
            "POST",
            {
                "username": name,
                "password": password,
                "confirm_password": password,
                "roles": ["user"],
            },
        )
        for direction in ("IN", "OUT"):
            request(
                admin,
                "/api/users/groups",
                "PUT",
                {"username": name, "groups": [group], "direction": direction},
            )
        client = ots_bootstrap.Api(ORIGIN)
        context = ssl.create_default_context(cafile="/var/lib/ots/ca/ca.pem")

        client.opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=context),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )
        if not client.login(name, password):
            raise RuntimeError("synthetic login failed")
        request(client, CHAT + "chat/connect", "POST", {})
        return name, client

    author, sender = join("sender")
    recipient, receiver = join("receiver")
    member, peer = join("peer")
    contacts = request(sender, CHAT + "chat/contacts")["contacts"]
    (target,) = [
        row["uid"] for row in contacts if row["callsign"] == "browser-" + recipient
    ]
    expected = {}
    for kind in ("group", "direct"):
        text = secrets.token_hex(12)
        data = {"text": text}
        if kind == "direct":
            data["recipient_uid"] = target
        request(sender, CHAT + kind + "-chat", "POST", data, 202)
        expected[text] = kind
        deadline = time.monotonic() + 30
        while history(receiver) != expected:
            if time.monotonic() > deadline:
                raise RuntimeError(f"{kind} history did not converge")
            time.sleep(1)
        if history(peer) != {k: v for k, v in expected.items() if v == "group"}:
            raise RuntimeError("peer history audience mismatch")
        print(f"PASS  {kind} history and peer visibility")
        if kind == "group":
            time.sleep(3)
    _, late = join("late")
    if history(late):
        raise RuntimeError("late joiner received prior history")
    # Use the stock administrator API for these synthetic memberships.
    for name, direction in ((member, "OUT"), (author, "IN")):
        query = urllib.parse.urlencode(
            {"username": name, "group_name": group, "direction": direction}
        )
        request(admin, "/api/groups/members?" + query, "DELETE")
        if direction == "OUT":
            request(peer, CHAT + "chat/history", expected=403)
            if history(receiver) != expected:
                raise RuntimeError("unrelated recipient lost history")
        elif history(receiver):
            raise RuntimeError("history remained after sender permission removal")
        print(f"PASS  {direction} membership removal")
    request(admin, "/api/user/deactivate", "POST", {"username": recipient})
    try:
        request(receiver, CHAT + "chat/history", expected=(401, 403))
    finally:
        request(admin, "/api/user/activate", "POST", {"username": recipient})
    offline_smoke.check_isolation({"lo", "br0"})
    print("PASS  late joiner exclusion and account revocation")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
