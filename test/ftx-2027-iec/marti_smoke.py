"""Use synthetic clients in the disposable WAN-denied workload runner only."""

from __future__ import annotations

import http.client
import os
import secrets
import subprocess
import tempfile
import time
from pathlib import Path

import lab_smoke as smoke

CONF = Path("/etc/fml-ftx")


def status(host: str, pair: tuple[Path, Path]) -> int:
    """Make a fresh mutual TLS request and discard the private roster."""
    context = smoke.server_context()
    context.load_cert_chain(*pair)
    conn = http.client.HTTPSConnection(host, 8443, context=context, timeout=10)
    try:
        conn.request("GET", "/Marti/api/clientEndPoints")
        with conn.getresponse() as response:
            return response.status
    finally:
        conn.close()


def reload_proxy() -> None:
    """Request a reload of the lab's private proxy."""
    subprocess.run(["/usr/sbin/nginx", "-s", "reload"], check=True)


def verify_marti(host: str, admin_file: Path) -> None:
    """Check refusal of the original certificate and continued peer access."""
    if os.getpid() != 1:
        raise RuntimeError("requires disposable workload namespace")
    import ftx_setup as setup

    admin = smoke.ots_bootstrap.Api("http://127.0.0.1:8081")
    password = smoke.ots_bootstrap.read_secret(admin_file, "OTS_ADMIN_PASSWORD")
    setup.admin_login(password, admin)
    suffix = secrets.token_hex(4)
    name = "removed" + suffix
    previous = sorted(setup.blocked_names(CONF))
    with tempfile.TemporaryDirectory() as tmp:
        clients = smoke.enroll_clients(
            admin, host, ("removed", "control"), suffix, Path(tmp), smoke.Results()
        )
        if len(clients) != 2 or any(
            status(host, pair) != 200 for pair in clients.values()
        ):
            raise RuntimeError("Marti positive controls failed")
        setup.set_blocked(name, True, password, smoke.ots_bootstrap.Api(admin.base))
        try:
            setup.write_blocked(CONF, [*previous, name], reload_proxy)
            deadline = time.monotonic() + 10
            while status(host, clients["removed"]) != 403:
                if time.monotonic() > deadline:
                    raise RuntimeError("Marti did not deny the blocked certificate")
                time.sleep(0.25)
            if status(host, clients["control"]) != 200:
                raise RuntimeError("unrelated Marti client lost access")
            print("PASS  Marti denies blocked certificate and accepts control")
        finally:
            setup.write_blocked(CONF, previous, reload_proxy)
            setup.set_blocked(
                name, False, password, smoke.ots_bootstrap.Api(admin.base)
            )
