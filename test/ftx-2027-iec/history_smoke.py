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
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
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
            if (
                path == CHAT + "access"
                and response.headers.get("Cache-Control") != "no-store"
            ):
                raise RuntimeError("access response permits caching")
            status, body = response.status, json.load(response)
    except urllib.error.HTTPError as error:
        status, body = error.code, {}
    if status not in ((expected,) if isinstance(expected, int) else expected):
        raise RuntimeError(
            f"{method} {path.split('?')[0]} returned {status}, expected {expected}"
        )
    return body


#: Longer than this whole check takes.
RECENT_S = 900


def history(client: ots_bootstrap.Api) -> dict[str, str]:
    """Check the response projection before comparing the synthetic messages."""
    body = request(client, CHAT + "chat/history")
    rows = body["messages"]
    if not body["bounded"] or len(rows) > 64:
        raise RuntimeError("history window is not bounded")
    fields = {"id", "sender", "kind", "text", "time", "mine"}
    if any(set(row) != fields for row in rows):
        raise RuntimeError("unexpected history field")
    # The browser map shows when each message was sent; these were just sent.
    now = datetime.now(UTC)
    for row in rows:
        sent = datetime.fromisoformat(row["time"])
        if sent.tzinfo is None or abs((now - sent).total_seconds()) > RECENT_S:
            raise RuntimeError("a history message has the wrong time")
    # The map marks a person's own messages.
    if any(type(row["mine"]) is not bool for row in rows):
        raise RuntimeError("a history message does not say whose it is")
    if len({row["id"] for row in rows}) != len(rows):
        raise RuntimeError("duplicate history row")
    # Each synthetic send carries a unique token. Mapping by text alone
    # would hide a repeated delivery carrying a different database ID.
    if len({row["text"] for row in rows}) != len(rows):
        raise RuntimeError("duplicate synthetic delivery")
    return {row["text"]: row["kind"] for row in rows}


def expect_event(lines: Iterator[bytes], expected: str) -> dict:
    """Reject disconnect, malformed frames, renewal and unexpected delivery."""
    event = None
    data = None
    deadline = time.monotonic() + 25  # browser_group_stream renewal interval
    for raw in lines:
        if time.monotonic() >= deadline:
            raise RuntimeError("stream event timed out")
        line = raw.rstrip(b"\r\n")
        if line.startswith(b"event: ") and event is None:
            event = line[7:]
        elif line.startswith(b"data: ") and data is None:
            data = line[6:]
        elif not line and event and data is not None:
            if event == expected.encode():
                return json.loads(data)
            if event != b"heartbeat":
                raise RuntimeError("unexpected stream event")
            event = data = None
        else:
            raise RuntimeError("malformed stream event")
    raise RuntimeError("stream ended before expected event")


@contextmanager
def stream(client: ots_bootstrap.Api) -> Iterator[Iterator[bytes]]:
    """Open the existing authenticated HTTPS event stream before a change."""
    req = urllib.request.Request(  # noqa: S310
        client.base + CHAT + "group-chat/stream",
        headers={
            "Origin": ORIGIN,
            "Accept": "text/event-stream",
            "Sec-Fetch-Site": "same-origin",
        },
    )
    with client.opener.open(req, timeout=10) as response:
        lines = iter(response)
        expect_event(lines, "ready")
        yield lines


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
    # Test the public listener too. A local bootstrap login alone does
    # not exercise reverse proxy startup.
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
        if prefix == "sender" and client.login(
            ots_bootstrap.DEFAULT_USER, ots_bootstrap.DEFAULT_PASSWORD
        ):
            raise RuntimeError("published default accepted on HTTPS after startup")
        if not client.login(name, password):
            raise RuntimeError("synthetic login failed")
        request(client, CHAT + "chat/connect", "POST", {})
        return name, client

    request(admin, CHAT + "access", expected=403)
    author, sender = join("sender")
    recipient, receiver = join("receiver")
    member, peer = join("peer")
    # The TAK-style map's switch is off in the lab, and access always says so (B-111).
    if request(receiver, CHAT + "access") != {
        "actions": ["check-in", "send", "receive", "history"],
        "tak_map": False,
    }:
        raise RuntimeError("unexpected access projection")
    contacts = request(sender, CHAT + "chat/contacts")["contacts"]
    (target,) = [
        row["uid"] for row in contacts if row["callsign"] == recipient + " (web)"
    ]
    expected = {}
    everyone: dict[str, str] = {}  # the chat of people in no group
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
        # Both sends share CHAT_INTERVAL, including the later stream control.
        time.sleep(3)
    _, late = join("late")
    if history(late):
        raise RuntimeError("late joiner received prior history")
    # Use the stock administrator API for these synthetic memberships.
    for name, direction in ((member, "OUT"), (author, "IN")):
        query = urllib.parse.urlencode(
            {"username": name, "group_name": group, "direction": direction}
        )
        if direction == "OUT":
            with stream(peer) as live:
                probe = secrets.token_hex(12)
                request(sender, CHAT + "group-chat", "POST", {"text": probe}, 202)
                if expect_event(live, "chat").get("text") != probe:
                    raise RuntimeError("authorized stream missed synthetic chat")
                expected[probe] = "group"
                deadline = time.monotonic() + 30
                while history(receiver) != expected:
                    if time.monotonic() > deadline:
                        raise RuntimeError(
                            "authorized control history did not converge"
                        )
                    time.sleep(1)
                request(admin, "/api/groups/members?" + query, "DELETE")
                expect_event(live, "revoked")
                if next(live, None) is not None:
                    raise RuntimeError("stream continued after OUT removal")
                print("PASS  established browser stream revoked on OUT removal")
            # Now in no group to hear, so with everyone else who is in none (B-67):
            # offline_smoke's phones are, and one of them wrote to All Chat Rooms.
            everyone = history(peer)
            if everyone.keys() & expected.keys():
                raise RuntimeError("group history survived group removal")
            if history(receiver) != expected:
                raise RuntimeError("unrelated recipient lost history")
        else:
            request(admin, "/api/groups/members?" + query, "DELETE")
            if history(receiver):
                raise RuntimeError("history remained after sender permission removal")
            # In no group to send to, a message reaches the people in no group.
            time.sleep(3)
            probe = secrets.token_hex(12)
            request(sender, CHAT + "group-chat", "POST", {"text": probe}, 202)
            deadline = time.monotonic() + 30
            while history(peer) != {**everyone, probe: "group"}:
                if time.monotonic() > deadline:
                    raise RuntimeError("people in no group did not share chat")
                time.sleep(1)
            if history(receiver):
                raise RuntimeError("chat between people in no group reached a group")
        print(f"PASS  {direction} membership removal")
    with stream(receiver) as live:
        request(admin, "/api/user/deactivate", "POST", {"username": recipient})
        try:
            request(receiver, CHAT + "access", expected=(401, 403))
            request(receiver, CHAT + "chat/history", expected=(401, 403))
            expect_event(live, "revoked")
            if next(live, None) is not None:
                raise RuntimeError("stream continued after account deactivation")
            print("PASS  established browser stream revoked on deactivation")
        finally:
            request(admin, "/api/user/activate", "POST", {"username": recipient})
    offline_smoke.check_isolation({"lo", "br0"})
    print("PASS  late joiner exclusion and account revocation")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
