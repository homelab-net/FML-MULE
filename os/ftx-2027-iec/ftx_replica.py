#!/usr/bin/env python3
"""Keep a warm standby copy of the TAK host, and promote it (FTX backlog B-26).

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). The Program Owner chose on
2026-12-15 that another node takes over when the TAK host is gone, with the
same certificates, so no phone re-enrolls (VERIFICATION-AND-BACKLOG.md B-26).
This is the standby half: a copy of everything a replacement host must restore
before it may serve, which FML-ADR-071 names as the SQL backend plus the
out-of-SQL durable set (config.yml, the ca/ directory, uploads/), and the
node's own files that make it the host. Deciding when to promote is separate.

  export    on the host, as root (ftx-replica-export.timer): write
            /var/lib/fml-ftx/replica/snapshot.tar and snapshot.json, readable
            by the setup wizard, which serves them to the standby.
  pull      on the standby, as root (ftx-replica-pull.timer): fetch the newest
            snapshot from https://ots.<domain>/setup/replica/, checked against
            the host's CA, service name and the snapshot's own SHA-256.
  recover   before starting the standby gateway: reconcile the local
            archive and radio refusals without contacting the host.
  promote   on the standby, as root: restore the newest snapshot over this
            node's TAK server, make this node the host at the host's address,
            and run install.sh --configure, which restarts it.

The snapshot holds the CA's private key and the administrator's password: it
is written 0640 root:ftx-setup on the host and 0600 root on the standby, and
travels only over TLS to a node that presents the deployment's replica token.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import http
import io
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, BinaryIO

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ftx_handover
import ftx_own_package
import ftx_uploads
from ftx_durable import directory_lock, publish_record, sync_directory

CONF = Path("/etc/fml-ftx")
STATE = Path("/var/lib/fml-ftx")
OTS_HOME = Path("/var/lib/ots")
REPLICA = STATE / "replica"
SNAPSHOT, MANIFEST = "snapshot.tar", "snapshot.json"
PENDING = SNAPSHOT + ".pending"
INTERRUPTED = "transfer.pending"
#: The header the standby presents; its value is REPLICA_TOKEN from the
#: host's secrets. New wizard joins issue it only to the standby.
TOKEN_HEADER = "X-FTX-Replica"  # noqa: S105 (a header name, not a secret)
#: FML-ADR-071's out-of-SQL durable set, under OpenTAKServer's data folder. The
#: snapshot holds the first two; uploads travel one by one (ftx_uploads.py).
SNAPSHOT_PATHS = ("config.yml", "ca")
OTS_PATHS = (*SNAPSHOT_PATHS, ftx_uploads.FOLDER)
#: The host's own files a replacement host needs, under /etc/fml-ftx.
RADIO_LIST = "refused-radios.txt"  # B-18, written by ftx_setup.write_refused
CONF_FILES = (
    RADIO_LIST,
    "secrets.env",
    "ots-admin.env",
    "deployment.yml",
    "blocked-users.map",
    "pins-iphone-only",
    "team-marker.json",
    "video.json",
    "voice.json",
    # Whether recordings are on. The recordings themselves stay where they were made.
    "recordings.json",
    # Whether the browser map is TAK-style (B-111, ftx_browser_position.TAK_MAP_FILE).
    "tak-map.json",
    "meshtastic-url.txt",
)
#: The setup wizard's node list and exercise code, and where each node was last
#: shown on the map, under /var/lib/fml-ftx.
#: The administrator's own TAK package, under state (ftx_own_package.FOLDER).
OWN_PACKAGE = "setup/own-package"
STATE_FILES = (
    "setup/nodes.json",
    "setup/signup.json",
    "gw/places.json",
    "start/points.json",
)
#: Takeovers so far in this deployment, in /var/lib/fml-ftx; a promotion writes
#: one more. The higher number wins when two hosts meet again (the Program
#: Owner's choice, 2026-12-15; FML-ADR-049: one authority).
EPOCH = "epoch"
FETCH_TIMEOUT_S = 120
POSTGIS = "CREATE EXTENSION IF NOT EXISTS postgis;"
# FTX job 153961879120: COPY of custom coordinate systems is part of the
# database dump even when there are no custom rows. PostGIS owns the table.
ALLOW_SRS_COPY = "GRANT INSERT ON public.spatial_ref_sys TO ots"
END_SRS_COPY = "REVOKE INSERT ON public.spatial_ref_sys FROM ots"
#: Fails unless the restore brought the accounts back: OpenTAKServer 1.8.4
#: keeps them in the "user" table (Flask-Security's model).
RESTORE_CHECK = 'SELECT 1/(SELECT count(*) FROM "user")::int;'


#: The 8443 blocklist the setup wizard's root step writes (ftx_setup.BLOCKED_MAP).
BLOCKED_MAP = "blocked-users.map"
#: Hex digits kept of its SHA-256: the same rule as the LoRa gateway's
#: blocked_digest, whose heartbeat carries it (BLOCKED_DIGEST_HEX there).
BLOCKED_DIGEST_HEX = 12


def blocked_digest(conf: Path = CONF) -> str:
    """Return the short digest of this host's blocklist; a missing one is empty."""
    path = conf / BLOCKED_MAP
    data = path.read_bytes() if path.exists() else b""
    return hashlib.sha256(data).hexdigest()[:BLOCKED_DIGEST_HEX]


def snapshot_blocked(replica: Path = REPLICA) -> str | None:
    """Return the blocklist digest the retained copy was made with, or None."""
    try:
        value = json.loads((replica / MANIFEST).read_text()).get("blocked")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) else None


def sha256(path: Path) -> str:
    """Return a file's SHA-256 in hex."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_env(path: Path) -> dict[str, str]:
    """Read KEY=value lines; a missing file is empty."""
    env: dict[str, str] = {}
    try:
        lines = path.read_text("utf-8").splitlines()
    except FileNotFoundError:
        return env
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and key.strip() and not key.startswith("#"):
            env[key.strip()] = value.strip()
    return env


def epoch(state: Path = STATE) -> int:
    """Return this deployment's takeover count as this node knows it."""
    try:
        raw = (state / EPOCH).read_text().strip()
    except FileNotFoundError:
        return 0
    if not raw.isascii() or not raw.isdecimal():
        raise SystemExit("unreadable takeover number; check local state")
    return int(raw)


def snapshot_order(manifest: dict[str, Any]) -> tuple[int, int]:
    """Compare export times only within a single takeover epoch."""
    if not isinstance(manifest, dict):
        raise ValueError("invalid manifest")
    number, created = manifest.get("epoch"), manifest.get("created")
    if type(number) is not int or type(created) is not int or min(number, created) < 0:
        raise ValueError("invalid snapshot order")
    return number, created


def snapshot_epoch(replica: Path) -> int | None:
    """Read the takeover number using the same validation as restore."""
    try:
        return snapshot_order(json.loads((replica / MANIFEST).read_text()))[0]
    except (OSError, ValueError):
        return None


def write_epoch(value: int, state: Path = STATE) -> None:
    """Record the takeover number, readable by the LoRa gateway, which sends it."""
    if not state.exists():
        state.mkdir(parents=True, exist_ok=True)
        sync_directory(state.parent)
    publish_record(state / EPOCH, f"{value}\n", public=True)


# --- on the host --------------------------------------------------------------


def _next_created(previous: Path, number: int, now: int) -> int:
    """Return an export time later than the last one, whatever the clock does.

    A host without a battery clock can start hours behind. Its new copies then
    looked older than the one the standby held, and were refused.
    """
    try:
        last_number, created = snapshot_order(json.loads(previous.read_text()))
    except (OSError, ValueError):
        return now
    return max(now, created + 1) if last_number == number else now


def export(
    out: Path = REPLICA,
    ots_home: Path = OTS_HOME,
    conf: Path = CONF,
    state: Path = STATE,
    dump: Callable[[], bytes] | None = None,
    now: Callable[[], float] = time.time,
    timezone: Callable[[], str] | None = None,
) -> dict[str, Any]:
    """Write a new snapshot and its manifest into ``out``; return the manifest.

    ``dump`` returns the database in pg_dump's custom format; by default it
    runs pg_dump as the postgres user. The tar is written beside the old one
    and renamed over it, so a standby never fetches half a snapshot.
    """
    if dump is None:
        dump, timezone = pg_dump, timezone or pg_timezone
    # Read first: a host that steps down meanwhile takes the newer host's number,
    # and its older records must not carry that.
    number = epoch(state)
    out.mkdir(parents=True, exist_ok=True)
    out.chmod(0o750)  # the snapshot holds the CA key: root and the wizard only
    _share_with_wizard(out, 0o750)
    tmp = out / (SNAPSHOT + ".new")
    with tarfile.open(tmp, "w") as tar:
        data = dump()
        info = tarfile.TarInfo("ots.dump")
        info.size, info.mtime = len(data), int(now())
        tar.addfile(info, io.BytesIO(data))
        for name in SNAPSHOT_PATHS:
            if (ots_home / name).exists():
                tar.add(ots_home / name, arcname=f"ots/{name}")
        for name in CONF_FILES:
            if (conf / name).exists():
                tar.add(conf / name, arcname=f"conf/{name}")
        for name in STATE_FILES:
            # The gateway's own user can write in gw/: never follow a link there.
            if (state / name).is_file() and not (state / name).is_symlink():
                tar.add(state / name, arcname=f"state/{name}")
    ftx_uploads.export(
        ots_home,
        out,
        _share_with_wizard,
        lambda p: _share_with_wizard(p, 0o750),
        # The administrator's own package travels with the uploads.
        ftx_own_package.for_standby(state / OWN_PACKAGE),
    )
    manifest = {
        "created": _next_created(out / MANIFEST, number, int(now())),
        "sha256": sha256(tmp),
        "size": tmp.stat().st_size,
        "epoch": number,
        # The standby compares this with the host's heartbeat at takeover.
        "blocked": blocked_digest(conf),
        # pg_dump leaves this out, and the stored times mean nothing without it.
        "timezone": timezone() if timezone else "",
    }
    os.replace(tmp, out / SNAPSHOT)
    mtmp = out / (MANIFEST + ".new")
    mtmp.write_text(json.dumps(manifest) + "\n")
    os.replace(mtmp, out / MANIFEST)
    for f in (out / SNAPSHOT, out / MANIFEST):
        _share_with_wizard(f)
    return manifest


#: A time zone's name, as in "America/Denver", "Etc/GMT+7" or "UTC".
TIMEZONE = re.compile(r"[A-Za-z][A-Za-z0-9_+/-]{0,63}")


def pg_timezone() -> str:
    """Return the time zone that the times in the ots database are kept in.

    PostgreSQL's own unless the database has one set (BB-106). Empty if it does
    not say: a copy without it is still worth having.
    """
    sql = "SHOW timezone"
    try:
        r = subprocess.run(  # noqa: S603 - fixed program and arguments
            ["/usr/sbin/runuser", "-u", "postgres", "--", "psql", "-XAtc", sql, "ots"],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def pg_dump() -> bytes:
    """Return the ots database in pg_dump's custom format."""
    r = subprocess.run(
        ["/usr/sbin/runuser", "-u", "postgres", "--", "pg_dump", "-Fc", "-d", "ots"],
        capture_output=True,
        check=True,
        timeout=600,
    )
    return r.stdout


def _share_with_wizard(path: Path, mode: int = 0o640) -> None:
    """Make a snapshot file root:ftx-setup, where that group exists."""
    path.chmod(mode)
    try:
        shutil.chown(path, "root", "ftx-setup")
    except (LookupError, PermissionError):
        pass  # a laboratory run as an ordinary user


def serve(name: str, token: str, expected: str, replica: Path = REPLICA) -> Path | None:
    """Return the file the standby asked for, or None if it may not have it.

    The setup wizard calls this for /setup/replica/<name>; the comparison is
    constant-time, and a deployment without a token serves nothing.
    """
    known = name in (SNAPSHOT, MANIFEST, ftx_uploads.LIST)
    if not (known or ftx_uploads.NAME.fullmatch(name)) or not expected:
        return None
    if not hmac.compare_digest(token.encode(), expected.encode()):
        return None
    path = replica / name
    return path if path.is_file() else None


# --- on the standby -----------------------------------------------------------


def host_context(conf: Path = CONF) -> ssl.SSLContext:
    """Return a TLS context that trusts only the host's own CA.

    The CA certificate arrives with the deployment's secrets when the node is
    approved (HOST_CA_PEM_B64). An authority also records its own CA at
    installation for its later turn as standby. Neither uses first contact.
    """
    pem = base64.b64decode(read_env(conf / "secrets.env").get("HOST_CA_PEM_B64", ""))
    if not pem:
        raise SystemExit("no HOST_CA_PEM_B64 in secrets.env: rejoin from the host")
    ctx = ssl.create_default_context(cadata=pem.decode("ascii"))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    # B-26 uses the HTTPS service, not the native TAK listener.
    # Python ssl.SSLContext.hostname_checks_common_name defaults to true:
    # "falls back to verify the cert's subject common name" without a SAN.
    # Require the service SAN issued by ftx-browser-tls.sh instead.
    ctx.hostname_checks_common_name = False
    return ctx


def _finish_transfer(folder: Path) -> None:
    """Under the standby lock, finish only a manifest-committed replacement."""
    pending = folder / PENDING
    if not pending.exists():
        return
    if pending.is_symlink() or not pending.is_file():
        raise ValueError("unexpected standby staging file")
    have = folder / MANIFEST
    if have.exists():
        stored = json.loads(have.read_text())
        snapshot_order(stored)
        if stored.get("sha256") == sha256(pending):
            os.replace(pending, folder / SNAPSHOT)
            sync_directory(folder)
            return
    # The old manifest remains authoritative until publication. Restore
    # independently verifies the selected archive before touching SQL.
    pending.unlink()
    sync_directory(folder)


@contextmanager
def _replica_lock(folder: Path) -> Iterator[None]:
    """Serialize publication with promotion, never with a network fetch."""
    with directory_lock(folder):
        _finish_transfer(folder)
        yield


def _radio_list(tar: tarfile.TarFile) -> list[str] | None:
    """Read only the wizard's regular file. Older copies can omit it."""
    try:
        member = tar.getmember(f"conf/{RADIO_LIST}")
    except KeyError:
        return None
    if not member.isfile():
        raise ValueError("invalid radio refusal file")
    stream = tar.extractfile(member)
    if stream is None:
        raise ValueError("missing radio refusal data")
    with stream:
        lines = stream.read().decode("utf-8").splitlines()
    names = [line.partition("#")[0].strip() for line in lines]
    from ftx_setup import NODE_ID

    if any(name and not NODE_ID.fullmatch(name) for name in names):
        raise ValueError("invalid radio refusal entry")
    return [name for name in names if name]


def recover_gateway(replica: Path, conf: Path) -> None:
    """Reconcile local fallback policy before the standby opens the radio."""
    marker = replica / INTERRUPTED
    if not marker.exists():
        return
    with _replica_lock(replica):
        if not marker.exists():
            return
        path = replica / SNAPSHOT
        have = replica / MANIFEST
        if not have.is_file() or not path.is_file() or path.is_symlink():
            raise ValueError("incomplete standby copy")
        manifest = json.loads(have.read_text())
        if snapshot_order(manifest)[0] < epoch(replica.parent):
            raise ValueError("standby copy predates local takeover")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != manifest.get(
                "sha256"
            ):
                raise ValueError("damaged standby archive")
            stream.seek(0)
            with tarfile.open(fileobj=stream) as tar:
                radios = _radio_list(tar)
        if radios is not None:
            from ftx_setup import write_refused

            write_refused(conf, radios)
        marker.unlink()
        sync_directory(replica)


def _asker(base_url: str, token: str, out: Path = REPLICA) -> Callable[[str], BinaryIO]:
    """Return a function that opens one of the host's copy files by name.

    Asking for the manifest also says which copy this node holds in ``out``.
    """
    from ftx_setup import host_opener

    if not base_url.startswith("https://"):
        raise ValueError("standby transfer requires HTTPS")
    opener = host_opener(host_context())

    def ask(name: str) -> BinaryIO:
        req = urllib.request.Request(base_url + name)  # noqa: S310 (https, fixed base)
        req.add_unredirected_header(TOKEN_HEADER, token)
        if name == MANIFEST:
            held = ftx_handover.held(out / MANIFEST, out / SNAPSHOT)
            req.add_unredirected_header(ftx_handover.HOLDS_HEADER, held)
        return opener.open(req, timeout=FETCH_TIMEOUT_S)

    return ask


def pull_uploads(
    base_url: str,
    token: str,
    route: Callable[[], str | None],
    out: Path = REPLICA,
    ask: Callable[[str], BinaryIO] | None = None,
) -> str:
    """Fetch the uploaded files this standby lacks; return what is left, or "".

    Runs after pull(), so accounts and points are never behind a file, and a
    failure here never fails that copy. A host of an older version answers 403
    for the list and still has the uploads in its snapshot.
    """
    ask = ask or _asker(base_url, token)
    try:
        with ask(ftx_uploads.LIST) as r:
            listing = r.read()
        return ftx_uploads.pull(
            listing, out, ask, route, lock=lambda: _replica_lock(out)
        )
    except urllib.error.HTTPError as e:
        return "" if e.code == http.HTTPStatus.FORBIDDEN else f"not copied: {e}"
    except (OSError, ValueError) as e:
        return f"not copied: {e}"


def pull(
    base_url: str,
    token: str,
    out: Path = REPLICA,
    fetch: Callable[[str], bytes] | None = None,
    *,
    conf: Path | None = None,
    route: Callable[[], str | None] = lambda: None,
) -> str:
    """Fetch the host's newest snapshot into ``out``; return what happened.

    ``fetch`` takes a path below base_url and returns its body; by default it
    uses HTTPS with the host's CA and the replica token. A snapshot whose
    SHA-256 does not match its manifest is refused and the old one kept.
    The installed standby supplies conf to update its fallback gateway.
    An archive-only caller leaves the running gateway alone.
    A copy too large for HaLow waits, the old one kept, while route() says that
    is the way to the host (ftx_uploads.too_large_for).
    """
    if fetch is None:
        ask = _asker(base_url, token, out)

        def fetch(name: str) -> bytes:
            with ask(name) as r:
                return r.read()

    have = out / MANIFEST
    archive = out / SNAPSHOT
    try:
        manifest = json.loads(fetch(MANIFEST))
        incoming = snapshot_order(manifest)
        previous_text = have.read_text() if have.exists() else None
        stored = None
        if previous_text is not None:
            stored = json.loads(previous_text)
            previous = snapshot_order(stored)
            if incoming < previous:
                return "refused: snapshot predates the retained copy"
            if incoming == previous and stored.get("sha256") != manifest.get("sha256"):
                return "refused: conflicting snapshots with the same export time"
    except ValueError:
        return "refused: invalid incoming or retained snapshot metadata"
    digest = manifest.get("sha256")
    retained = stored == manifest and archive.is_file() and sha256(archive) == digest
    size = manifest.get("size")
    if not retained and isinstance(size, int):
        if ftx_uploads.too_large_for(size, route()):
            return (
                f"refused: {size // 1_000_000} MB is too large for HaLow; "
                "it waits for the Wi-Fi mesh or a cable"
            )
    data = None if retained else fetch(SNAPSHOT)
    if data is not None and hashlib.sha256(data).hexdigest() != digest:
        return "refused: the snapshot does not match its manifest"
    if not out.exists():
        out.mkdir(parents=True, exist_ok=True)
        sync_directory(out.parent)
    out.chmod(0o700)
    with _replica_lock(out):
        if conf is not None and incoming[0] < epoch(out.parent):
            return "refused: snapshot predates this node's takeover"
        if (have.read_text() if have.exists() else None) != previous_text:
            return "refused: retained copy changed during pull"
        radios = None
        if conf is not None:
            # B-18: validate before replacing the retained copy. Recheck the
            # retained file on the same handle used for reading its list.
            try:
                with archive.open("rb") if data is None else io.BytesIO(data) as source:
                    if data is None:
                        if hashlib.file_digest(source, "sha256").hexdigest() != digest:
                            return "refused: retained archive changed during pull"
                        source.seek(0)
                    with tarfile.open(fileobj=source) as tar:
                        radios = _radio_list(tar)
            except (ValueError, tarfile.TarError):
                return "refused: invalid radio refusal data"
        if data is not None:
            # Keep the last archive until the replacement bytes and the
            # manifest naming their digest are durable. The directory lock
            # excludes both promotion and a second publisher.
            if conf is not None:
                # Only installed transfers change the fallback gateway.
                publish_record(out / INTERRUPTED, "")
            pending = out / PENDING
            fd = os.open(pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            sync_directory(out)
            publish_record(have, json.dumps(manifest) + "\n")
            os.replace(pending, archive)
            sync_directory(out)
        # Retry publication on an unchanged pull after an interrupted write.
        if conf is not None and radios is not None:
            from ftx_setup import write_refused

            write_refused(conf, radios)
        if conf is not None and (out / INTERRUPTED).exists():
            (out / INTERRUPTED).unlink()
            sync_directory(out)
    if data is None:
        return "unchanged"
    return f"pulled {manifest.get('size', len(data))} bytes"


def local_db_uri(conf: Path = CONF) -> str:
    """Return this node's own database address, from its ots.env."""
    uri = read_env(conf / "ots.env").get("SQLALCHEMY_DATABASE_URI", "")
    if not uri:
        raise SystemExit("no SQLALCHEMY_DATABASE_URI in ots.env")
    return uri


def _sync_restored(path: Path) -> None:
    """Flush a restored tree from leaves up before publishing the host role."""
    # FML-ADR-071, O-11: syncing the epoch alone left an empty upload.
    # Link names belong to their directories. Never traverse their targets.
    if path.is_symlink():
        return
    if path.is_dir():
        for child in path.iterdir():
            _sync_restored(child)
        sync_directory(path)
        return
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def restore(
    replica: Path = REPLICA,
    ots_home: Path = OTS_HOME,
    conf: Path = CONF,
    state: Path = STATE,
    run: Callable[[list[str], bool], None] | None = None,
) -> dict[str, Any]:
    """Restore the newest snapshot over this node's TAK server; return its manifest.

    The database goes back with pg_restore; the durable set replaces this
    node's own. config.yml keeps the host's settings, its CA password among
    them (the copied CA key is encrypted with it), except for this node's own
    database address and the exercise restriction on public registration.
    """
    import yaml

    if run is None:
        run = _run
    try:
        manifest = json.loads((replica / MANIFEST).read_text())
        number, _ = snapshot_order(manifest)
    except ValueError as error:
        raise SystemExit("invalid snapshot metadata; not restoring") from error
    if number < epoch(state):
        raise SystemExit("snapshot predates the local takeover number; not restoring")
    db_uri = local_db_uri(conf)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        # A concurrent pull can replace the path. Extract the descriptor
        # that was verified, never a second lookup of the same filename.
        with (replica / SNAPSHOT).open("rb") as archive:
            if hashlib.file_digest(archive, "sha256").hexdigest() != manifest.get(
                "sha256"
            ):
                raise SystemExit(
                    "the snapshot does not match its manifest; not restoring"
                )
            archive.seek(0)
            with tarfile.open(fileobj=archive) as tar:
                radios = _radio_list(tar)
                tar.extractall(tmp, filter="data")
            if not os.path.samestat(
                os.fstat(archive.fileno()), (replica / SNAPSHOT).stat()
            ):
                raise SystemExit("snapshot changed during unpack; retry restore")
        missing = ftx_uploads.restore(
            replica, tmp / "ots" / ftx_uploads.FOLDER, ftx_own_package.PREFIX
        )
        if missing:
            print(f"{missing} uploaded files had not reached this node")
        dump = tmp / "ots.dump"
        dump.chmod(0o600)
        # A fresh database owned by ots, then the host's objects created as ots
        # (--role), so OpenTAKServer owns what it writes. The standby's TAK
        # server is not running, so nothing holds the old database open.
        pg = ["/usr/sbin/runuser", "-u", "postgres", "--"]
        run([*pg, "dropdb", "--if-exists", "ots"], True)
        run([*pg, "createdb", "-O", "ots", "ots"], True)
        zone = manifest.get("timezone")
        if isinstance(zone, str) and TIMEZONE.fullmatch(zone):
            # The host's times, read as the host read them (BB-106). Without it a
            # takeover would show them hours off, but it goes on.
            sql = f"ALTER DATABASE ots SET timezone TO '{zone}'"
            run([*pg, "psql", "-q", "-d", "ots", "-c", sql], False)
        run([*pg, "psql", "-q", "-d", "ots", "-c", POSTGIS], True)
        # The destination already owns its PostGIS extension metadata.
        # Fail on any error restoring the application objects.
        run(
            [*pg, "pg_restore", "--no-owner", "--role=ots", "-d", "ots", str(dump)],
            True,
        )
        run([*pg, "psql", "-q", "-d", "ots", "-c", RESTORE_CHECK], True)
        restored: list[Path] = []
        for name in OTS_PATHS:
            src, dst = tmp / "ots" / name, ots_home / name
            if not src.exists():
                continue
            if dst.is_dir():
                shutil.rmtree(dst)
            elif dst.exists():
                dst.unlink()
            shutil.move(str(src), str(dst))
            restored.append(dst)
        cfg_path = ots_home / "config.yml"
        if cfg_path.exists():
            cfg = yaml.safe_load(cfg_path.read_text("utf-8")) or {}
            cfg["SQLALCHEMY_DATABASE_URI"] = db_uri
            # OTS 1.8.4 app.py: 'if app.config.get("OTS_ENABLE_EMAIL"):' sets
            # '"SECURITY_REGISTERABLE": True,'. Default False. Without this
            # override an older host could restore public signup on takeover.
            cfg["OTS_ENABLE_EMAIL"] = False
            cfg_path.write_text(yaml.safe_dump(cfg), "utf-8")
        run(["/usr/bin/chown", "-R", "ots:ots", str(ots_home)], True)
        if radios is not None:
            from ftx_setup import write_refused

            write_refused(conf, radios)
        for name in CONF_FILES:
            if name == RADIO_LIST:
                continue
            src = tmp / "conf" / name
            if src.exists():
                shutil.copyfile(src, conf / name)
                restored.append(conf / name)
        for name in STATE_FILES:
            src = tmp / "state" / name
            if src.exists():
                (state / name).parent.mkdir(parents=True, exist_ok=True)
                new = (state / name).with_name(f".{Path(name).name}.restored")
                new.unlink(missing_ok=True)
                shutil.copyfile(src, new)
                new.replace(state / name)  # replaces a link, never follows it
                restored.append(state / name)
        # Offered again by this node's setup page, now the host's (ftx_own_package).
        if ftx_own_package.restore(
            ftx_uploads.taken(replica, ftx_own_package.PREFIX), state / OWN_PACKAGE
        ):
            restored.append(state / OWN_PACKAGE / ftx_own_package.ABOUT)
    for name in ("secrets.env", "ots-admin.env"):
        if (conf / name).exists():
            (conf / name).chmod(0o600)
    for path in restored:
        _sync_restored(path)
    # The registry lives one directory below state. Persist its entry
    # before the enclosing directory, including a newly created setup/.
    for parent in {path.parent for path in restored}:
        sync_directory(parent)
    sync_directory(state)
    return manifest


def restore_entries(toc: bytes) -> bytes:
    """Keep all archive items except the preinstalled PostGIS comment."""
    return b"".join(
        line
        for line in toc.splitlines(keepends=True)
        if line.split()[1:] != [b"0", b"0", b"COMMENT", b"-", b"EXTENSION", b"postgis"]
    )


def _run(cmd: list[str], check: bool = True) -> None:
    if cmd[4:5] == ["pg_restore"]:
        # pg_restore --help: --list "print summarized TOC of the archive";
        # --use-list "use table of contents from this file for
        # selecting/ordering output". Otherwise every archive item is
        # attempted, including COMMENT ON EXTENSION owned by postgres.
        dump = Path(cmd[-1])
        # pg_restore --help: "If no input file name is supplied, then
        # standard input is used." Open as root before runuser so postgres
        # needs no access to the archive tree or private keys.
        with dump.open("rb") as stream, tempfile.NamedTemporaryFile() as toc:
            listing = subprocess.run(  # noqa: S603
                [*cmd[:5], "--list"],
                stdin=stream,
                check=True,
                stdout=subprocess.PIPE,
                timeout=900,
            )
            toc.write(restore_entries(listing.stdout))
            toc.flush()
            shutil.chown(toc.name, group="postgres")
            os.chmod(toc.name, 0o640)
            stream.seek(0)
            # pg_restore --help: "output file name (- for stdout)". A direct
            # -d restore uses its own connection. Finish generating the script
            # privately before opening the transaction so a failed producer
            # cannot commit a partial import. Keep the lab's mapped target.
            target = cmd.index("-d")
            with tempfile.TemporaryFile() as script:
                subprocess.run(  # noqa: S603
                    [*cmd[:target], "--use-list", toc.name, "-f", "-"],
                    stdin=stream,
                    stdout=script,
                    check=True,
                    timeout=900,
                )
                script.seek(0)
                # psql --help: "execute as a single transaction (if non-interactive)".
                # Otherwise a crash leaves the separately committed grant.
                # psql ON_ERROR_STOP: "By default, command processing continues
                # after an error." Roll back instead. pg_restore --role emits
                # SET ROLE, so return to the grantor before revocation.
                subprocess.run(  # noqa: S603
                    [
                        *cmd[:4],
                        "psql",
                        "-Xq",
                        "-d",
                        cmd[target + 1],
                        "--single-transaction",
                        "-v",
                        "ON_ERROR_STOP=1",
                        "-c",
                        ALLOW_SRS_COPY,
                        "-f",
                        "-",
                        "-c",
                        "RESET ROLE",
                        "-c",
                        END_SRS_COPY,
                    ],
                    stdin=script,
                    check=True,
                    timeout=900,
                )
        return
    subprocess.run(cmd, check=check, timeout=900)  # noqa: S603 (fixed argv)


def host_node(own: dict[str, Any], deployment: dict[str, Any]) -> dict[str, Any]:
    """Return this node's file as the host: the host's index and address.

    Phones reach the host by name, and every node resolves the name to the
    host's address (lan.authority_address), so taking that address is what
    lets them reconnect with nothing changed. The node keeps its own name and
    interfaces.
    """
    node = dict(own)
    node.update(role="authority", index=1)
    node["address"] = deployment["lan"]["authority_address"]
    node.pop("authority", None)
    return node


ROLE_PENDING = "role.pending"


#: What the standby's last fetch of the host's copy came to.
PULL_RESULT = "replica-pull.json"
#: In the hold while a standby restores the host's copy, before its role changes.
RESTORING = "restoring"
#: In the hold of a standby that takes over: the start that began it, and the
#: takeover number it had before.
TAKING_OVER = "taking_over"
#: In the hold of a host that steps down: the start that began it, and the
#: takeover number it goes on with.
STEPPING_DOWN = "stepping_down"


def begin_role(conf: Path, hold: dict[str, Any] | None = None) -> None:
    """Hold host startup and further promotion before mutating either role."""
    with directory_lock(conf):
        if (conf / ROLE_PENDING).exists():
            raise SystemExit("standby or host role change unresolved")
        publish_record(conf / ROLE_PENDING, json.dumps(hold or {}) + "\n")


def reopen_role(conf: Path, hold: dict[str, Any] | None = None) -> None:
    """Turn the hold of a takeover that never served into a new role change."""
    with directory_lock(conf):
        if not (conf / ROLE_PENDING).exists():
            raise SystemExit("no role change to give up")
        publish_record(conf / ROLE_PENDING, json.dumps(hold or {}) + "\n")


def step_down_hold(number: int) -> dict[str, Any]:
    """Return the hold of a host that goes back to being the standby.

    It names the start that began it, so that a later one can tell that the
    power failed in between and finish the work (BB-70).
    """
    return {STEPPING_DOWN: {"boot": _boot_id(), "epoch": number}}


def takeover_hold(number: int) -> dict[str, Any]:
    """Return the hold of a standby that begins a takeover from host ``number``."""
    return {RESTORING: True, TAKING_OVER: {"boot": _boot_id(), "epoch": number}}


def cut_role_change(conf: Path) -> int | None:
    """Return the number to go back to standby with, after a power cut.

    A step-down is finished. A takeover is given up: the power can have been off for
    hours, with the old host back and serving, and this node's higher number would
    push it out with all that people sent since. As the standby it waits the full
    silence again and then takes over.

    None when an earlier start left nothing unfinished, or when the installer had
    finished: then check_role closes it. Also None while node.yml still names the
    standby: then release_failed_restore only drops the hold.
    """
    import yaml

    try:
        marker = json.loads((conf / ROLE_PENDING).read_text())
        if TAKING_OVER in marker:
            node = yaml.safe_load((conf / "node.yml").read_text())
            if node["role"] != "authority":
                return None
        began = marker.get(STEPPING_DOWN) or marker[TAKING_OVER]
        boot, number = began["boot"], began["epoch"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    now = _boot_id()
    if "installed_boot" in marker or not boot or not now or boot == now:
        return None
    return number if type(number) is int else None


def _release_restore(conf: Path) -> bool:
    """Under the standby lock: drop the hold of a restore that did not finish.

    Restoring starts from an empty database each time, so it can be repeated.
    Once node.yml names the new role the hold stays for a person to resolve.
    """
    marker = conf / ROLE_PENDING
    with directory_lock(conf):
        try:
            if json.loads(marker.read_text()).get(RESTORING) is not True:
                return False
        except (OSError, ValueError, AttributeError):
            return False
        _standby_node(conf)
        marker.unlink()
        sync_directory(conf)
    return True


def release_failed_restore(replica: Path, conf: Path) -> bool:
    """Let a takeover that a power cut stopped during its restore run again."""
    if not replica.exists():
        return False
    with _replica_lock(replica):  # a running takeover holds this
        return _release_restore(conf)


def stage_role(conf: Path, state: Path, node: dict[str, Any], number: int) -> None:
    """Keep the hold until both writes and subsequent installation succeed."""
    import yaml

    # A gateway swap can finish while the database is being restored.
    # Keep its selection, even when the earlier role snapshot had no radio.
    path = conf / "node.yml"
    with directory_lock(conf):
        current = yaml.safe_load(path.read_text())
        if "lora_device" in current:
            node = {**node, "lora_device": current["lora_device"]}
        publish_record(path, yaml.safe_dump(node, sort_keys=False), public=True)
    write_epoch(number, state)
    target = {"role": node["role"], "epoch": number, "address": node["address"]}
    with suppress(OSError, ValueError, KeyError, TypeError):
        # Until the installer has finished, a power cut must still be seen (BB-70).
        held = json.loads((conf / ROLE_PENDING).read_text())
        target |= {k: held[k] for k in (STEPPING_DOWN, TAKING_OVER) if k in held}
    publish_record(conf / ROLE_PENDING, json.dumps(target) + "\n")


def _bridge_addresses() -> set[str] | None:
    # iproute2 ip(8), -j: "Output results in JavaScript Object Notation (JSON)."
    # The default text is unsuitable for checking the live br0 address.
    try:
        raw = subprocess.check_output(
            ["/usr/sbin/ip", "-j", "address", "show", "dev", "br0"]
        )
        (link,) = json.loads(raw)
        return {
            item["local"]
            for item in link["addr_info"]
            if item["family"] == "inet" and "UP" in link["flags"]
        }
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError):
        return None


def _boot_id() -> str | None:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text().strip() or None
    except (OSError, ValueError):
        return None


def check_role(conf: Path, state: Path, *, installed: bool = False) -> None:
    """Serialize startup checks so a late reader cannot clear a newer hold."""
    with directory_lock(conf):
        _check_role(conf, state, installed)


def _check_role(conf: Path, state: Path, installed: bool) -> None:
    """Release a completed install only after a matching boot (O-11, O-22)."""
    import yaml
    from ftx_render import STANDBY_INDEX

    marker = conf / ROLE_PENDING
    try:
        target = json.loads(marker.read_text())
    except FileNotFoundError:
        return
    node = yaml.safe_load((conf / "node.yml").read_text())
    role = node["role"]
    address = node["address"]
    number = target.get("epoch")
    if (
        role not in ("authority", "access")
        or type(node.get("index")) is not int
        or node["index"] != (1 if role == "authority" else STANDBY_INDEX)
        or target.get("role") != role
        or target.get("address") != address
        or type(number) is not int
        or not (state / EPOCH).is_file()
        or number != epoch(state)
    ):
        raise SystemExit("role change incomplete or inconsistent")
    rendered = json.loads((conf / "node.json").read_text())
    deployment = yaml.safe_load((conf / "deployment.yml").read_text())
    authority = deployment["lan"]["authority_address"]
    if (
        rendered.get("node") != node["name"]
        or rendered.get("role") != role
        or rendered.get("address") != address
        or rendered.get("authority") != authority
        or (address == authority) != (role == "authority")
    ):
        raise SystemExit("installed role does not match the transition")
    boot = _boot_id()
    if not boot:
        raise SystemExit("unknown boot")
    if installed:
        target["installed_boot"] = boot
        publish_record(marker, json.dumps(target) + "\n")
        return
    if (
        type(target.get("installed_boot")) is not str
        or not target["installed_boot"]
        or target["installed_boot"] == boot
    ):
        raise SystemExit("role change awaits completed installation and reboot")
    if _bridge_addresses() != {address}:
        raise SystemExit("running bridge does not match the installed role")
    marker.unlink(missing_ok=True)
    sync_directory(conf)


def _standby_node(conf: Path) -> dict[str, Any]:
    """Only the designated access node can take over (FML-ADR-049)."""
    import yaml
    from ftx_render import STANDBY_INDEX

    node = yaml.safe_load((conf / "node.yml").read_text())
    if (
        not isinstance(node, dict)
        or node.get("role") != "access"
        or type(node.get("index")) is not int
        or node["index"] != STANDBY_INDEX
    ):
        raise SystemExit("not the configured standby")
    return node


def promote(
    replica: Path = REPLICA,
    conf: Path = CONF,
    state: Path = STATE,
    configure: Callable[[], None] | None = None,
    restore_fn: Callable[[], dict[str, Any]] | None = None,
    *,
    expected_epoch: int | None = None,
) -> int:
    """Make this standby the host; return the new epoch.

    Restores the newest snapshot, writes this node's file as the host, records
    an epoch one above the snapshot's, then runs install.sh --configure, which
    re-renders the node as the host and restarts it.
    """
    import yaml

    with _replica_lock(replica):
        # A pull or another promotion can finish while this caller waits.
        # Check both manual and timer requests before touching the database.
        own = _standby_node(conf)
        if (replica / INTERRUPTED).exists():
            raise SystemExit("standby transfer interrupted; verify the copy first")
        if expected_epoch is not None and snapshot_epoch(replica) != expected_epoch:
            raise SystemExit("snapshot takeover number changed; retry failover check")
        before = max(snapshot_epoch(replica) or 0, epoch(state))
        begin_role(conf, takeover_hold(before))
        try:
            manifest = (
                restore_fn()
                if restore_fn
                else restore(replica=replica, conf=conf, state=state)
            )
        except (Exception, SystemExit):
            _release_restore(conf)
            raise
        deployment = yaml.safe_load((conf / "deployment.yml").read_text())
        new = max(int(manifest.get("epoch", 0)), epoch(state)) + 1
        stage_role(conf, state, host_node(own, deployment), new)
    if configure is None:

        def configure() -> None:
            _run(["/opt/fml-ftx/repo/os/ftx-2027-iec/install.sh", "--configure"])

    configure()
    return new


def main(argv: list[str] | None = None) -> int:
    """Export, pull, recover the gateway or promote."""
    import yaml

    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument(
        "action",
        choices=[
            "export",
            "pull",
            "recover",
            "promote",
            "check-role",
            "installed-role",
        ],
    )
    p.add_argument(
        "--lab",
        action="store_true",
        help="promote: configure with install.sh --lab (no network change, no restart)",
    )
    a = p.parse_args(argv)
    if a.action in {"check-role", "installed-role"}:
        check_role(CONF, STATE, installed=a.action == "installed-role")
    elif a.action == "export":
        m = export()
        print(json.dumps({"ev": "replica exported", **m}))
    elif a.action == "recover":
        if not (REPLICA / INTERRUPTED).exists():
            return 0
        _standby_node(CONF)
        recover_gateway(REPLICA, CONF)
    elif a.action == "pull":
        node = yaml.safe_load((CONF / "node.yml").read_text())
        if node.get("role") == "authority":
            return 0  # this node is the host
        domain = yaml.safe_load((CONF / "deployment.yml").read_text())["domain"]
        token = read_env(CONF / "secrets.env").get("REPLICA_TOKEN", "")
        if not token:
            raise SystemExit("no REPLICA_TOKEN in secrets.env: rejoin from the host")
        from ftx_setup import host_bearer

        url = f"https://ots.{domain}/setup/replica/"
        got = pull(url, token, conf=CONF, route=host_bearer)
        print(json.dumps({"ev": "replica pull", "result": got}))
        refused = got.startswith("refused")
        note = "" if refused else pull_uploads(url, token, host_bearer)
        if got.startswith("pulled"):
            # Say at once that all is here: a handover waits for this, and the next
            # question is up to 30 s away.
            with suppress(OSError), _asker(url, token)(MANIFEST) as r:
                r.read()
        if note:
            print(json.dumps({"ev": "replica uploads", "result": note}))
        # The status page shows this: a standby that keeps an old copy would
        # otherwise say nothing until it takes over with it.
        publish_record(
            STATE / PULL_RESULT,
            json.dumps({"refused": refused, "result": got}) + "\n",
            public=True,
        )
        return int(refused)
    else:
        cmd = ["/opt/fml-ftx/repo/os/ftx-2027-iec/install.sh", "--configure"]
        new = promote(configure=lambda: _run([*cmd, "--lab"] if a.lab else cmd))
        print(json.dumps({"ev": "promoted", "epoch": new}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
