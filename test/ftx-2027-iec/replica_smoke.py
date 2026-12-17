"""Restore a synthetic OTS snapshot into a new database in the disposable lab.

Usage: offline_smoke.py --workload-dir ... --check-replica (CI lab only).
The source stays live. The disposable runner owns the new database.
"""

from __future__ import annotations

import http.client
import os
import re
import secrets
import select
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "os" / "ftx-2027-iec"))
import ftx_replica as replica  # noqa: E402

PG = ["/usr/sbin/runuser", "-u", "postgres", "--"]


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
    denied: tuple[str, str, ssl.SSLContext],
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
            name, password, context = denied
            if not smoke.login_denied(client(context), name, password):
                raise RuntimeError("restored API did not confirm pre-export block")
            print("PASS  restored API denied an account blocked before export")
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


def check_restore() -> None:
    """Verify archive, SQL and TLS continuity without promotion."""
    if os.getpid() != 1:
        raise RuntimeError("requires the isolated workload runner")
    context = replica.host_context()
    context.check_hostname = True
    client = http.client.HTTPSConnection(
        "ots.ftx.lan", context=context, timeout=replica.FETCH_TIMEOUT_S
    )
    try:
        check_join_poll(client)
    finally:
        client.close()
    print("PASS  node poll distinguishes missing and retired grants through nginx")
    target = "ftx_restore_" + secrets.token_hex(8)

    def run(cmd: list[str], check: bool) -> None:
        if cmd[0] == "/usr/bin/chown":
            return  # defer ownership until after file comparison
        command = restore_command(cmd, target)
        if command is not None:
            replica._run(command, check)

    with tempfile.TemporaryDirectory() as directory:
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
            context.check_hostname = True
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

        before, after = participant(), participant()
        deactivate(before[0], before[1])
        expected = account_rows("ots")
        manifest = replica.export(copy)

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
        replica.restore(copy, ots, conf, state, run=run)
        if not expected or account_rows(target) != expected:
            raise RuntimeError("restored account rows differ")
        for relative in ("ca.pem", "ftx-browser/server.pem", "ftx-browser/server.key"):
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
        deactivate(after[0], after[1])
        check_web(ots, target, after, before)
