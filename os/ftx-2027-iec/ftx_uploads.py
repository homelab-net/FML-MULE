"""Copy the files phones upload from the TAK host to its standby, one by one.

They were part of the standby's snapshot (ftx_replica.py). One large photo or
data package then held back the accounts and points made after it, and past
50 MB the whole copy would have stopped over HaLow (Program Owner, 2026-12-22:
"limit file transfers over 50 Mb to 2.4 or wired Ethernet"). Now the host lists
them by SHA-256, and the standby takes those it lacks after the snapshot is
safely stored, each only over a path that may carry its size.

The host keeps a copy of each file under its SHA-256, readable by the setup
wizard, which serves it: the TAK server's own folder is closed to the wizard.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

#: The folder under OpenTAKServer's data folder, and beside the snapshot.
FOLDER = "uploads"
#: The list of them, beside the snapshot's own manifest.
LIST = "uploads.json"
#: Files larger than this never cross HaLow. At its 1 Mbit/s, 50 MB is about
#: seven minutes.
HALOW_MAX_BYTES = 50_000_000
#: No new file is started after this long, so that the next run, which fetches
#: newer accounts and points first, is not held up by a queue of files.
RUN_S = 60.0
#: A copied file is read again and checked after this long.
CHECK_EVERY_S = 6 * 3600.0
#: Bytes copied between looks at the path: it can move to HaLow part way.
ROUTE_CHECK_BYTES = 16 << 20
NAME = re.compile(FOLDER + r"/([0-9a-f]{64})")
Route = Callable[[], str | None]


def too_large_for(size: int, bearer: str | None) -> bool:
    """Whether a file of this size must wait for the Wi-Fi mesh or a cable.

    An unknown route does not hold it back: without its copy the standby
    cannot take over with everything.
    """
    return bearer == "halow" and size > HALOW_MAX_BYTES


def _entries(path: Path) -> list[dict[str, Any]]:
    """Read a list, keeping only entries that name one plain file inside it."""
    try:
        listed = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return []
    return [e for e in listed if _sound(e)] if isinstance(listed, list) else []


def _sound(entry: object) -> bool:
    """Whether an entry is a relative path below the folder, a hash and a size."""
    if not isinstance(entry, dict):
        return False
    path, digest, size = (entry.get(k) for k in ("path", "sha256", "size"))
    return (
        isinstance(path, str)
        and bool(path)
        and not PurePosixPath(path).is_absolute()
        and not {"..", "."} & set(path.split("/"))
        and isinstance(digest, str)
        and NAME.fullmatch(f"{FOLDER}/{digest}") is not None
        and type(size) is int
        and size >= 0
    )


def _digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _publish(path: Path, text: str, share: Callable[[Path], None]) -> None:
    new = path.with_name(path.name + ".new")
    new.write_text(text, "utf-8")
    share(new)
    os.replace(new, path)


def _drop_unlisted(folder: Path, listed: list[dict[str, Any]]) -> None:
    keep = {e["sha256"] for e in listed}
    for path in folder.iterdir():
        if path.name not in keep:
            path.unlink()


def export(
    ots_home: Path,
    out: Path,
    share: Callable[[Path], None],
    share_folder: Callable[[Path], None],
    extra: Iterable[tuple[str, Path]] = (),
) -> list[dict[str, Any]]:
    """List the host's uploads and keep a copy of each for the wizard to serve.

    A file whose size and time have not changed is not read again. Links are
    not followed, as in the snapshot's archive. ``extra`` adds other files the
    standby copies the same way, each under the path given, such as the
    administrator's own package (ftx_own_package.for_standby).
    """
    source, folder = ots_home / FOLDER, out / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    share_folder(folder)
    known = {
        (e["path"], e["size"], e.get("mtime_ns")): e["sha256"]
        for e in _entries(out / LIST)
    }
    found = [
        (path.relative_to(source).as_posix(), path)
        for path in (sorted(source.rglob("*")) if source.is_dir() else [])
    ]
    listed = []
    for name, path in [*found, *extra]:
        if path.is_symlink() or not path.is_file():
            continue
        stat = path.stat()
        digest = known.get((name, stat.st_size, stat.st_mtime_ns))
        if digest is None or not (folder / digest).is_file():
            new = folder / "copying"
            shutil.copyfile(path, new)
            digest = _digest(new)
            share(new)
            os.replace(new, folder / digest)
        size = (folder / digest).stat().st_size
        listed.append(
            {"path": name, "sha256": digest, "size": size, "mtime_ns": stat.st_mtime_ns}
        )
    # The list first: a standby reading it never asks for a file that is gone.
    _publish(out / LIST, json.dumps(listed) + "\n", share)
    _drop_unlisted(folder, listed)
    return listed


def _whole(target: Path, entry: dict[str, Any]) -> bool:
    """Whether the copy is there and undamaged; its time is when it was checked."""
    if not target.is_file() or target.stat().st_size != entry["size"]:
        return False
    if abs(time.time() - target.stat().st_mtime) < CHECK_EVERY_S:
        return True
    if _digest(target) != entry["sha256"]:
        return False
    os.utime(target)
    return True


def pull(
    listing: bytes,
    out: Path,
    stream: Callable[[str], BinaryIO],
    route: Route,
    now: Callable[[], float] = time.monotonic,
    lock: Callable[[], AbstractContextManager[object]] = nullcontext,
) -> str:
    """Take the listed files this standby lacks; return what is left, or "".

    One file that fails is left for the next run and the others still go.
    ``lock`` keeps a takeover from reading the list while it or its files change;
    it is not held while a file is fetched.
    """
    folder, got = out / FOLDER, out / LIST
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with lock():
        _publish(got, listing.decode("utf-8"), lambda p: p.chmod(0o600))
        listed = _entries(got)
    started = now()
    waiting = failed = later = 0
    for entry in sorted(listed, key=lambda e: e["size"]):
        target = folder / entry["sha256"]
        if _whole(target, entry):
            continue
        if now() - started > RUN_S:
            later += 1
        elif too_large_for(entry["size"], route()):
            waiting += 1
        else:
            try:
                done = _fetch(entry, target, stream, route)
            except (OSError, ValueError) as e:
                print(f"an upload was not copied: {e}")
                failed += 1
                continue
            waiting += not done
    with lock():
        _drop_unlisted(folder, listed)
    counts = ((waiting, "over 50 MB wait for the Wi-Fi mesh or a cable"),)
    counts += ((failed, "failed and will be tried again"), (later, "are next"))
    return "; ".join(f"{n} uploads {why}" for n, why in counts if n)


def left(out: Path) -> int:
    """Return how many listed files this standby lacks, by name and size."""
    missing = 0
    for entry in _entries(out / LIST):
        try:
            size = (out / FOLDER / entry["sha256"]).stat().st_size
        except OSError:
            size = -1
        missing += size != entry["size"]
    return missing


def _fetch(
    entry: dict[str, Any], target: Path, stream: Callable[[str], BinaryIO], route: Route
) -> bool:
    """Copy one file; False if its path turned to HaLow and it is too large."""
    pending, digest, size = target.with_name("copying"), hashlib.sha256(), 0
    try:
        with stream(f"{FOLDER}/{entry['sha256']}") as src, pending.open("wb") as dst:
            since = 0
            while block := src.read(1 << 20):
                size, since = size + len(block), since + len(block)
                if size > entry["size"]:
                    raise ValueError("it is larger than its listed size")
                digest.update(block)
                dst.write(block)
                if since >= ROUTE_CHECK_BYTES:
                    since = 0
                    if too_large_for(entry["size"], route()):
                        return False
            dst.flush()
            os.fsync(dst.fileno())
        if digest.hexdigest() != entry["sha256"]:
            raise ValueError("it does not match its SHA-256")
        os.replace(pending, target)
        return True
    finally:
        pending.unlink(missing_ok=True)


def restore(replica: Path, target: Path, skip: str = "") -> int | None:
    """Build the host's uploads folder in target from what was copied.

    Returns how many listed files are missing or damaged, or None if this copy
    has no list: it came from a host whose snapshot still holds the uploads.
    Paths that start with ``skip`` are another folder's (taken()).
    """
    if not (replica / LIST).exists():
        return None
    missing = 0
    target.mkdir(parents=True, exist_ok=True)
    for entry in _entries(replica / LIST):
        if skip and entry["path"].startswith(skip):
            continue
        source = replica / FOLDER / entry["sha256"]
        if not source.is_file() or _digest(source) != entry["sha256"]:
            missing += 1
            continue
        path = target / entry["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, path)
    return missing


def taken(replica: Path, prefix: str) -> dict[str, Path]:
    """Return the standby's whole copies of the listed files under ``prefix``.

    Keyed by the path the host listed. A missing or damaged copy is left out.
    """
    out = {}
    for entry in _entries(replica / LIST):
        source = replica / FOLDER / entry["sha256"]
        if (
            entry["path"].startswith(prefix)
            and source.is_file()
            and _digest(source) == entry["sha256"]
        ):
            out[entry["path"]] = source
    return out
