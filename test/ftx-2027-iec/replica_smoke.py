"""Restore a synthetic OTS snapshot into a new database in the disposable lab.

Usage: offline_smoke.py --workload-dir ... --check-replica (CI lab only).
The source stays live. The disposable runner owns the new database.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import secrets
import select
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "os" / "ftx-2027-iec"))
import ftx_replica as replica  # noqa: E402

PG = ["/usr/sbin/runuser", "-u", "postgres", "--"]


@contextmanager
def publication(folder: Path) -> Iterator[None]:
    """Use only a new export directory in the disposable installed lab."""
    folder.mkdir(mode=0o700)
    try:
        yield
    finally:
        listing = replica.ftx_uploads.LIST
        for name in (replica.MANIFEST, replica.SNAPSHOT, listing):
            for suffix in ("", ".new"):
                (folder / (name + suffix)).unlink(missing_ok=True)
        # The export also keeps a copy of each upload beside the snapshot.
        uploads = folder / replica.ftx_uploads.FOLDER
        if uploads.exists():
            shutil.rmtree(uploads)
        folder.rmdir()


def require_transfer(copy: Path, expected: dict) -> None:
    """Require receipt of this export, even if an older copy is intact."""
    if (
        json.loads((copy / replica.MANIFEST).read_text()) != expected
        or replica.sha256(copy / replica.SNAPSHOT) != expected["sha256"]
    ):
        raise RuntimeError("standby did not receive the expected export")


def check_replica_denial(client: http.client.HTTPConnection) -> None:
    """Require explicit, empty denials for both published files."""
    for name in (replica.MANIFEST, replica.SNAPSHOT):
        for headers in ({}, {replica.TOKEN_HEADER: secrets.token_hex(32)}):
            client.request("GET", "/setup/replica/" + name, headers=headers)
            response = client.getresponse()
            if (
                response.status != 403
                or response.getheader("Cache-Control") != "no-store"
                or response.read() != b""
            ):
                raise RuntimeError("standby route did not confirm private refusal")


def check_export_view(client: http.client.HTTPSConnection, manifest: dict) -> None:
    """Verify the installed wizard before and after a real administrator login."""
    stamp = (
        datetime.fromtimestamp(manifest["created"], UTC)
        .strftime("%Y-%m-%d %H:%M:%S UTC")
        .encode()
    )
    client.request("GET", "/setup/")
    response = client.getresponse()
    public = response.read()
    if response.status != 200 or stamp in public or b"Standby backup" in public:
        raise RuntimeError("unexpected public setup page")
    password = replica.read_env(replica.CONF / "ots-admin.env")["OTS_ADMIN_PASSWORD"]
    client.request(
        "POST",
        "/setup/login",
        urllib.parse.urlencode({"password": password}),
        {"Content-Type": "application/x-www-form-urlencoded"},
    )
    response = client.getresponse()
    response.read()
    cookie = (response.getheader("Set-Cookie") or "").split(";")[0]
    if response.status != 303 or not cookie:
        raise RuntimeError("setup administrator login failed")
    client.request("GET", "/setup/", headers={"Cookie": cookie})
    response = client.getresponse()
    private = response.read()
    if (
        response.status != 200
        or response.getheader("Cache-Control") != "no-store"
        or stamp not in private
        or b"No backup MULE is copying this one" not in private
        or manifest["sha256"].encode() in private
    ):
        raise RuntimeError("unexpected administrator export view")
    print("PASS  setup shows the host export only after administrator login")


def transfer(copy: Path, conf: Path) -> dict:
    """Exercise the installed setup route and the standby's normal pull."""
    manifest = replica.export()
    context = replica.host_context()
    client = http.client.HTTPSConnection(
        "ots.ftx.lan", context=context, timeout=replica.FETCH_TIMEOUT_S
    )
    try:
        check_replica_denial(client)
        check_export_view(client, manifest)
    finally:
        client.close()
    # The staged leaf names the DNS service only. Reach the same lab
    # listener by address with a dummy grant. A 403 is already too late.
    address = socket.gethostbyname("ots.ftx.lan")
    try:
        replica.pull(
            f"https://{address}/setup/replica/", secrets.token_hex(32), copy, conf=conf
        )
    except urllib.error.URLError as error:
        if not isinstance(error.reason, ssl.SSLCertVerificationError):
            raise
    else:
        raise RuntimeError("standby accepted an address outside the certificate")
    print("PASS  standby rejected the unnamed address during TLS")
    token = replica.read_env(replica.CONF / "secrets.env")["REPLICA_TOKEN"]
    result = replica.pull("https://ots.ftx.lan/setup/replica/", token, copy, conf=conf)
    if not result.startswith("pulled "):
        raise RuntimeError("standby did not fetch a new archive")
    require_transfer(copy, manifest)
    print("PASS  backup declined invalid grants and reached the standby")
    return manifest


def restore_command(cmd: list[str], target: str) -> list[str] | None:
    """Permit only creation and population of a fresh lab target."""
    if not target.startswith("ftx_restore_") or cmd[: len(PG)] != PG:
        raise ValueError("unexpected restore target or command")
    args = cmd[len(PG) :]
    if args == ["dropdb", "--if-exists", "ots"]:
        return None
    if args == ["createdb", "-O", "ots", "ots"]:
        return [*PG, *args[:-1], target]
    if args[0] not in ("psql", "pg_restore") or args.count("-d") != 1:
        raise ValueError("unexpected database utility")
    index = args.index("-d") + 1
    if args[index] != "ots":
        raise ValueError("unexpected source database")
    args[index] = target
    return [*PG, *args]


def account_rows(database: str) -> bytes:
    """Compare synthetic rows only in memory. Never emit database contents."""
    return subprocess.run(  # noqa: S603
        [*PG, "psql", "-XAt", "-d", database, "-c", 'SELECT * FROM "user" ORDER BY id'],
        check=True,
        capture_output=True,
    ).stdout


def target_uri(source: str, target: str) -> str:
    """Redirect the installer's loopback URL to the disposable copy only."""
    parsed = urllib.parse.urlsplit(source)
    if (
        not re.fullmatch(r"ftx_restore_[a-z0-9]+", target)
        or parsed.hostname != "127.0.0.1"
        or parsed.scheme != "postgresql+psycopg"
        or parsed.path != "/ots"
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("invalid lab database mapping")
    return parsed._replace(path="/" + target).geturl()


def check_web(
    ots: Path,
    target: str,
    allowed: tuple[str, str, ssl.SSLContext],
    *denied: tuple[str, str, ssl.SSLContext],
) -> None:
    """Authenticate with the original certificate and account on a second API."""
    import lab_smoke as smoke
    import ots_bootstrap as boot

    cfg_path = ots / "config.yml"
    cfg = yaml.safe_load(cfg_path.read_text())
    uri = target_uri(replica.local_db_uri(), target)
    cfg["SQLALCHEMY_DATABASE_URI"] = uri
    for key, value in cfg.items():
        if isinstance(value, str) and value.startswith(str(replica.OTS_HOME) + "/"):
            cfg[key] = str(ots) + value[len(str(replica.OTS_HOME)) :]
    cfg["OTS_DATA_FOLDER"] = str(ots)
    cfg_path.write_text(yaml.safe_dump(cfg))
    shutil.copyfile(HERE / "restored_web.py", ots / "restored_web.py")
    # Only the copy is accessible to the ots account, never the sibling archive.
    shutil.chown(ots.parent, group="ots")
    ots.parent.chmod(0o710)
    replica._run(["/usr/bin/chown", "-R", "ots:ots", str(ots)])
    env = {
        **os.environ,
        **replica.read_env(replica.CONF / "ots.env"),
        "OTS_DATA_FOLDER": str(ots),
        "SQLALCHEMY_DATABASE_URI": uri,
        "HOME": str(ots),
    }
    reader, writer = os.pipe()
    with (
        os.fdopen(reader) as ready,
        os.fdopen(writer, "w") as signal,
        subprocess.Popen(  # noqa: S603
            [sys.executable, "restored_web.py", str(writer)],
            user="ots",
            group="ots",
            extra_groups=[],
            cwd=ots,
            env=env,
            pass_fds=(writer,),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as child,
    ):
        signal.close()
        try:
            if not select.select([ready], [], [], 60)[0]:
                raise RuntimeError("standby API startup timed out")
            port = ready.readline().strip()
            if not port.isdecimal():
                reason = (
                    port if re.fullmatch(r"[A-Za-z]+Error", port) else "no ready signal"
                )
                raise RuntimeError(f"standby API failed to start ({reason})")

            def client(context: ssl.SSLContext) -> boot.Api:
                api = boot.Api(f"https://ots.ftx.lan:{port}")
                api.opener = urllib.request.build_opener(
                    urllib.request.ProxyHandler({}),
                    urllib.request.HTTPSHandler(context=context),
                )
                return api

            name, password, context = allowed
            if not client(context).login(name, password):
                raise RuntimeError("restored API rejected pre-export credentials")
            print("PASS  former host trust verified the restored browser endpoint")
            print("PASS  restored OTS API accepted pre-export account and client TLS")
            for name, password, context in denied:
                if not smoke.login_denied(client(context), name, password):
                    raise RuntimeError("restored API did not confirm account block")
            print(f"PASS  restored API denied {len(denied)} blocked account(s)")
        finally:
            child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()


def check_join_poll(client: http.client.HTTPConnection) -> None:
    """Check the proxy forwards the header without issuing a real grant."""
    marker = secrets.token_urlsafe(24)
    for headers, expected in (({}, 403), ({"Authorization": f"Bearer {marker}"}, 410)):
        client.request("GET", "/setup/node/status", headers=headers)
        response = client.getresponse()
        if (
            response.status != expected
            or response.getheader("Cache-Control") != "no-store"
            or response.read() != b"null"
        ):
            raise RuntimeError(f"unexpected node poll outcome (HTTP {response.status})")


def promote_refreshed(
    copy: Path, conf: Path, state: Path, number: int, restore: Callable[[], dict]
) -> None:
    """Run promotion only against the private copy and redirected SQL runner."""
    from unittest.mock import patch

    from ftx_failover import standby_node
    from ftx_render import STANDBY_INDEX

    installed = replica.CONF
    if any(
        path.resolve().is_relative_to(root.resolve())
        for root in (installed, replica.STATE, replica.OTS_HOME)
        for path in (copy, conf, state)
    ):
        raise RuntimeError("promotion trial requires a disposable destination")
    host = yaml.safe_load((installed / "node.yml").read_text())
    deployment = yaml.safe_load((installed / "deployment.yml").read_text())
    standby = standby_node(host, deployment, STANDBY_INDEX)
    (conf / "node.yml").write_text(yaml.safe_dump(standby))

    def configure() -> None:
        # The disposable node returns to the installed lab host's role.
        # Never invoke the node installer or reboot the runner.
        shutil.copyfile(installed / "node.json", conf / "node.json")
        replica.check_role(conf, state, installed=True)
        try:
            replica.check_role(conf, state)
        except SystemExit as exc:
            if "reboot" not in str(exc):
                raise
        else:
            raise RuntimeError("host admitted on the installation boot")

    new = replica.promote(copy, conf, state, configure, restore, expected_epoch=number)
    if new != number + 1 or not (conf / replica.ROLE_PENDING).is_file():
        raise RuntimeError("missing takeover number or startup hold")
    # Only the boot identity is simulated. Read the real isolated br0 via ip.
    with patch.object(replica, "_boot_id", return_value="simulated-next-boot"):
        replica.check_role(conf, state)
    if (conf / replica.ROLE_PENDING).exists():
        raise RuntimeError("startup hold did not clear")
    print("PASS  refreshed promotion held until simulated reboot and live bridge check")


def check_restore() -> None:
    """Verify archive, SQL and TLS continuity through disposable promotion."""
    if os.getpid() != 1:
        raise RuntimeError("requires the isolated workload runner")
    context = replica.host_context()
    client = http.client.HTTPSConnection(
        "ots.ftx.lan", context=context, timeout=replica.FETCH_TIMEOUT_S
    )
    try:
        check_join_poll(client)
    finally:
        client.close()
    print("PASS  node poll distinguishes missing and retired grants through nginx")

    def run(target: str, cmd: list[str], check: bool) -> None:
        if cmd[0] == "/usr/bin/chown":
            return  # defer ownership until after file comparison
        command = restore_command(cmd, target)
        if command is not None:
            replica._run(command, check)

    with publication(replica.REPLICA), tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        copy, conf, state, ots = (root / n for n in ("copy", "conf", "state", "ots"))
        for path in (conf, state, ots):
            path.mkdir(mode=0o700)
        shutil.copyfile(replica.CONF / "ots.env", conf / "ots.env")
        import lab_smoke as smoke

        admin = smoke.ots_bootstrap.Api("http://127.0.0.1:8081")
        if not admin.login(
            "administrator",
            replica.read_env(replica.CONF / "ots-admin.env")["OTS_ADMIN_PASSWORD"],
        ):
            raise RuntimeError("synthetic account setup failed")

        def participant() -> tuple[str, str, ssl.SSLContext]:
            name, password = "restore" + secrets.token_hex(5), secrets.token_urlsafe(16)
            status, _ = admin.post(
                "/api/user/add",
                {
                    "username": name,
                    "password": password,
                    "confirm_password": password,
                    "roles": ["user"],
                },
            )
            if status != 200:
                raise RuntimeError("synthetic participant creation failed")
            cert, key, status = smoke.enroll("ots.ftx.lan", name, password, conf)
            if status != 200:
                raise RuntimeError("pre-export enrollment failed")
            # Use the installed authority's retained CA as it would after
            # stepping down. This lab endpoint also has the browser DNS name.
            context = replica.host_context()
            context.load_cert_chain(cert, key)
            if not smoke.ots_bootstrap.Api(admin.base).login(name, password):
                raise RuntimeError("synthetic login before deactivation failed")
            return name, password, context

        def deactivate(name: str, password: str) -> None:
            status, result = admin.post("/api/user/deactivate", {"username": name})
            if status != 200 or result.get("success") is not True:
                raise RuntimeError(f"source deactivation failed (HTTP {status})")
            if not smoke.login_denied(
                smoke.ots_bootstrap.Api(admin.base), name, password
            ):
                raise RuntimeError("source did not confirm deactivation")

        before, after, retained = participant(), participant(), participant()
        deactivate(before[0], before[1])
        expected = account_rows("ots")
        manifest = transfer(copy, conf)

        def reject_command(_cmd: list[str], _check: bool) -> None:
            raise RuntimeError("stale restore reached a database or file command")

        later = root / "later-state"
        replica.write_epoch(manifest["epoch"] + 1, later)
        try:
            replica.restore(copy, ots, conf, later, run=reject_command)
        except SystemExit as error:
            if "predates the local takeover" not in str(error):
                raise
        else:
            raise RuntimeError("prior authority archive accepted")
        print("PASS  prior authority archive refused before database changes")

        def restore_copy(
            ots: Path, expected: bytes, *, promote_epoch: int | None = None
        ) -> str:
            target = "ftx_restore_" + secrets.token_hex(8)

            def restore() -> dict:
                return replica.restore(
                    copy,
                    ots,
                    conf,
                    state,
                    run=lambda cmd, check: run(target, cmd, check),
                )

            if promote_epoch is None:
                restore()
            else:
                promote_refreshed(copy, conf, state, promote_epoch, restore)
            if not expected or account_rows(target) != expected:
                raise RuntimeError("restored account rows differ")
            for relative in (
                "ca.pem",
                "ftx-browser/server.pem",
                "ftx-browser/server.key",
            ):
                restored = ots / "ca" / relative
                if (
                    restored.read_bytes()
                    != (replica.OTS_HOME / "ca" / relative).read_bytes()
                ):
                    raise RuntimeError("restored TLS material differs")
            if (ots / "ca/ftx-browser/server.key").stat().st_mode & 0o077:
                raise RuntimeError("restored key is not private")
            if (conf / "ots-admin.env").read_bytes() != (
                replica.CONF / "ots-admin.env"
            ).read_bytes():
                raise RuntimeError("restored administrator file differs")
            print("PASS  restored account rows, TLS material and administrator file")
            return target

        target = restore_copy(ots, expected)
        deactivate(after[0], after[1])
        check_web(ots, target, after, before)
        print("OBSERVED  first copy still accepts the later blocked account")
        # Same authority and retained standby directory, new source export.
        expected = account_rows("ots")
        refreshed = transfer(copy, conf)
        if (
            refreshed["epoch"] != manifest["epoch"]
            or refreshed["created"] <= manifest["created"]
        ):
            raise RuntimeError("expected a later export from the same authority")
        fresh = root / "refreshed"
        fresh.mkdir(mode=0o700)
        check_web(
            fresh,
            restore_copy(fresh, expected, promote_epoch=refreshed["epoch"]),
            retained,
            before,
            after,
        )
        print(
            "PASS  refreshed copy denies both blocks and permits the unaffected account"
        )
