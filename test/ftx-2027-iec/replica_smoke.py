"""Restore a synthetic OTS snapshot into a new database in the disposable lab.

Usage: offline_smoke.py --workload-dir ... --check-replica (CI lab only).
The source stays live. The disposable runner owns the new database.
"""

from __future__ import annotations

import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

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


def check_restore() -> None:
    """Verify archive, SQL and TLS continuity without promotion."""
    if os.getpid() != 1:
        raise RuntimeError("requires the isolated workload runner")
    target = "ftx_restore_" + secrets.token_hex(8)

    def run(cmd: list[str], check: bool) -> None:
        if cmd[0] == "/usr/bin/chown":
            return  # disposable tree is root-only and never starts a service
        command = restore_command(cmd, target)
        if command is not None:
            result = subprocess.run(command, check=check, capture_output=True)  # noqa: S603
            if result.returncode:
                raise RuntimeError("database restore reported errors")

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        copy, conf, state, ots = (root / n for n in ("copy", "conf", "state", "ots"))
        for path in (conf, state, ots):
            path.mkdir()
        shutil.copyfile(replica.CONF / "ots.env", conf / "ots.env")
        expected = account_rows("ots")
        replica.export(copy)
        replica.restore(copy, ots, conf, state, run=run)
        if not expected or account_rows(target) != expected:
            raise RuntimeError("restored account rows differ")
        for name in ("ca.pem", "ftx-browser/server.pem", "ftx-browser/server.key"):
            restored = ots / "ca" / name
            if restored.read_bytes() != (replica.OTS_HOME / "ca" / name).read_bytes():
                raise RuntimeError("restored TLS material differs")
        if (ots / "ca/ftx-browser/server.key").stat().st_mode & 0o077:
            raise RuntimeError("restored key is not private")
        if (conf / "ots-admin.env").read_bytes() != (
            replica.CONF / "ots-admin.env"
        ).read_bytes():
            raise RuntimeError("restored administrator file differs")
        print("PASS  restored account rows, TLS material and administrator file")
