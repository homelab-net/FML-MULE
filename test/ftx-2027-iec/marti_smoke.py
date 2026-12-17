"""Use synthetic clients in the disposable WAN-denied workload runner only."""

from __future__ import annotations

import http.client
import os
import secrets
import signal
import subprocess
import tempfile
from contextlib import ExitStack
from pathlib import Path
from time import monotonic, sleep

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


def verify_expiry(cert: Path) -> None:
    """Exercise the issued leaf's time boundary without changing the node clock."""
    from cryptography import x509

    leaf = x509.load_pem_x509_certificate(cert.read_bytes())
    # FML-ADR-042. openssl-verification-options(1) -attime: "Perform
    # validation checks using time specified by timestamp and not current
    # system time." Omission checks the runner clock, our positive control.
    # Same manual, -trusted: "only certificates specified using the
    # -trusted option are trust anchors." Without it the default trust
    # store would replace the disposable exercise CA.
    cmd = ["/usr/bin/openssl", "verify", "-trusted", str(smoke.CA)]
    current = subprocess.run([*cmd, str(cert)], capture_output=True, check=False)  # noqa: S603
    if current.returncode != 0:
        raise RuntimeError("current certificate validation failed")
    after = str(int(leaf.not_valid_after_utc.timestamp()) + 1)
    expired = subprocess.run(  # noqa: S603
        [*cmd, "-attime", after, str(cert)], capture_output=True, text=True, check=False
    )
    # OpenSSL apps/verify.c reports depth 0 for the end entity.
    # The issuer can expire at the same time. Its failure alone is insufficient.
    if (
        not expired.returncode
        or "error 10 at 0 depth lookup: certificate has expired"
        not in expired.stderr.splitlines()
    ):
        raise RuntimeError("missing client certificate expiry rejection")


def require_denial(host: str, pairs: list[tuple[Path, Path]]) -> None:
    """Wait for one complete round of fresh refusals after the proxy reload."""
    if not pairs:
        raise RuntimeError("no certificates to check")
    deadline = monotonic() + 10
    while not all(status(host, pair) == 403 for pair in pairs):
        if monotonic() > deadline:
            raise RuntimeError("Marti did not deny every blocked certificate")
        sleep(0.25)


def start_listener() -> subprocess.Popen:
    """Run the installed service command as ots in the private workload lab."""
    from ftx_replica import read_env
    from offline_smoke import check_isolation

    if os.getpid() != 1:
        raise RuntimeError("requires disposable workload namespace")
    check_isolation({"lo", "br0"})
    # EudServer inherits ForkingTCPServer. Put the listener and its
    # connection workers in their own session for the cutoff check.
    child = subprocess.Popen(
        ["/opt/fml-ftx/ots-venv/bin/eud_handler", "--ssl"],
        cwd="/var/lib/ots",
        env={**os.environ, **read_env(CONF / "ots.env"), "HOME": "/var/lib/ots"},
        user="ots",
        group="ots",
        extra_groups=[],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    # Reuse lab-up.sh's service startup allowance and listener check.
    for _ in range(60):
        if child.poll() is not None:
            raise RuntimeError("native lab listener exited during startup")
        if subprocess.check_output(["ss", "-Hntl", "sport = :8089"]):  # noqa: S607
            return child
        sleep(2)
    raise RuntimeError("native lab listener did not start")


def stop_listener(child: subprocess.Popen) -> None:
    """Stop only our own isolated, still-running listener group."""
    if (
        os.getpid() != 1
        or child.poll() is not None
        or os.getpgid(child.pid) != child.pid
    ):
        raise RuntimeError("invalid lab listener group")
    os.killpg(child.pid, signal.SIGTERM)
    child.wait(timeout=10)


def require_native_refusal(host: str, pair: tuple[Path, Path]) -> None:
    """OTS 1.8.4 closes after mutual TLS for an inactive account."""
    with smoke.cot_connect(host, *pair) as stream:
        # A failed handshake, silence or timeout cannot prove account denial.
        if stream.recv(1) != b"":
            raise RuntimeError("blocked native stream returned application data")


def require_cutoff(old: smoke.EventReader, control: smoke.EventReader) -> None:
    """Both participants lose an established connection on a global restart."""
    for reader in (old, control):
        reader.read(8)
        if not reader.closed:
            raise RuntimeError("established native stream survived listener shutdown")


def verify_marti(host: str, admin_file: Path, listener: subprocess.Popen) -> None:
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
    from wan_data_flow import check_delivery

    with tempfile.TemporaryDirectory() as tmp, ExitStack() as streams:
        root = Path(tmp)
        clients = smoke.enroll_clients(
            admin, host, ("control",), suffix, root, smoke.Results()
        )
        if "control" not in clients or status(host, clients["control"]) != 200:
            raise RuntimeError("Marti control enrollment failed")
        _, secret, outcome = setup.add_users(
            [name], password, smoke.ots_bootstrap.Api(admin.base)
        )[0]
        if outcome != "created":
            raise RuntimeError("synthetic account creation failed")
        pairs = []
        for device in ("first", "second"):
            directory = root / device
            directory.mkdir()
            cert, key, code = smoke.enroll(host, name, secret, directory)
            if code != 200 or status(host, (cert, key)) != 200:
                raise RuntimeError("Marti device enrollment failed")
            verify_expiry(cert)
            pairs.append((cert, key))
        if pairs[0][0].read_bytes() == pairs[1][0].read_bytes():
            raise RuntimeError("second enrollment reused the original certificate")
        old = status(host, pairs[0])
        if old not in (200, 403):
            raise RuntimeError("inconclusive re-enrollment result")
        print(f"OBSERVED  original Marti status after second enrollment: {old}")
        print(
            "PASS  both current chains verified and both expired leaves refused offline"
        )
        control = streams.enter_context(smoke.cot_connect(host, *clients["control"]))
        original = streams.enter_context(smoke.cot_connect(host, *pairs[-1]))
        allowed = smoke.EventReader(control)
        blocked = smoke.EventReader(original)
        uid, label = "control-" + suffix, "CONTROL-" + suffix
        control.sendall(smoke.sa(uid, label, 0, 0))
        original.sendall(smoke.sa("old-" + suffix, "OLD-" + suffix, 0, 0))
        sleep(3)
        before = smoke.Results()
        check_delivery(control, blocked, uid, label, before, "before account block")
        if not before.ok or blocked.closed:
            raise RuntimeError("missing established native positive control")
        setup.set_blocked(name, True, password, smoke.ots_bootstrap.Api(admin.base))
        try:
            setup.write_blocked(CONF, [*previous, name], reload_proxy)
            require_denial(host, pairs)
            for pair in pairs:
                require_native_refusal(host, pair)
            print("PASS  both new native connections closed after account block")
            replacement = smoke.enroll_clients(
                admin, host, ("replacement",), suffix, root, smoke.Results()
            )
            if (
                "replacement" not in replacement
                or status(host, replacement["replacement"]) != 200
            ):
                raise RuntimeError(
                    "separate replacement account could not access Marti"
                )
            if any(status(host, pair) != 403 for pair in pairs):
                raise RuntimeError("replacement did not preserve prior refusals")
            if status(host, clients["control"]) != 200:
                raise RuntimeError("unrelated Marti client lost access")
            print(
                "PASS  Marti rejects both old certs and accepts replacement and control"
            )
            with smoke.cot_connect(host, *replacement["replacement"]) as new:
                new_uid, new_label = "new-" + suffix, "NEW-" + suffix
                new.sendall(smoke.sa(new_uid, new_label, 0, 0))
                sleep(3)
                live = smoke.Results()
                chat = check_delivery(
                    new, allowed, new_uid, new_label, live, "during account block"
                )
                if not live.ok or allowed.closed:
                    raise RuntimeError("control lost access before restart")
                marker = chat.rsplit(".", 1)[-1]
                received = bool(smoke.matching_chat(blocked.read(8), marker))
                print(
                    f"OBSERVED  existing blocked stream received chat: {received}, "
                    f"closed before restart: {blocked.closed}"
                )
            stop_listener(listener)
            require_cutoff(blocked, allowed)
            print("PASS  established native streams closed at cutoff")
            restarted = start_listener()
            try:
                for pair in pairs:
                    require_native_refusal(host, pair)
                with (
                    smoke.cot_connect(host, *clients["control"]) as peer,
                    smoke.cot_connect(host, *replacement["replacement"]) as new,
                ):
                    peer.sendall(smoke.sa(uid, label, 0, 0))
                    new.sendall(smoke.sa(new_uid, new_label, 0, 0))
                    sleep(3)
                    after = smoke.Results()
                    check_delivery(
                        peer,
                        smoke.EventReader(new),
                        uid,
                        label,
                        after,
                        "after listener restart",
                    )
                    if not after.ok:
                        raise RuntimeError(
                            "missing fresh native delivery after restart"
                        )
                    print("PASS  old clients denied and authorized clients reconnected")
            finally:
                stop_listener(restarted)
        finally:
            setup.write_blocked(CONF, previous, reload_proxy)
            setup.set_blocked(
                name, False, password, smoke.ots_bootstrap.Api(admin.base)
            )
