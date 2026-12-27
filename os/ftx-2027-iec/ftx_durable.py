"""Publish a small FTX state record across abrupt shutdowns (O-11)."""

from __future__ import annotations

import os
import stat
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def directory_lock(folder: Path) -> Iterator[None]:
    """Serialize local state changes across processes."""
    import fcntl

    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def sync_directory(directory: Path) -> None:
    """Persist name changes on the node's Linux filesystem."""
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish_record(path: Path, text: str, *, public: bool = False) -> None:
    """Sync the record and its name. Keep private records owner-only."""
    publish_bytes(path, text.encode("utf-8"), public=public)


def publish_bytes(path: Path, data: bytes, *, public: bool = False) -> None:
    """Publish a file that is not text, as publish_record does."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            if public:
                os.fchmod(stream.fileno(), 0o644)
            os.fsync(stream.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    sync_directory(path.parent)


def publish_tree(source: Path, target: Path, private: Callable[[str], bool]) -> int:
    """Move every file under ``source`` to its place under ``target``; return how many.

    A power cut leaves each file whole, old or new. Written one after the other
    without this, a cut left dozens of a node's files empty, the units that repair a cut
    role change among them (2026-12-27, a virtual node). All are written and flushed
    beside their places before the first is renamed. ``private`` says which are for
    root alone. A file that is already as it should be is not written again.
    """
    ready: list[tuple[Path, Path]] = []
    for made in sorted(p for p in source.rglob("*") if p.is_file()):
        name = made.relative_to(source).as_posix()
        place, mode = target / name, 0o600 if private(name) else 0o644
        data = made.read_bytes()
        if _is_already(place, data, mode):
            continue
        place.parent.mkdir(parents=True, exist_ok=True)
        # A leading dot, for a cut that leaves it there. dnsmasq(8), --conf-dir:
        # "Files whose names end in ~ or start with . or start and end with # are
        # skipped". systemd and chrony read only their own suffixes.
        new = place.with_name(f".{place.name}.ftx-new")
        new.unlink(missing_ok=True)
        fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            os.fchmod(stream.fileno(), mode)
        ready.append((new, place))
    for new, _ in ready:
        with new.open("rb") as stream:
            os.fsync(stream.fileno())
    for new, place in ready:
        os.replace(new, place)
    for folder in sorted({place.parent for _, place in ready}):
        sync_directory(folder)
    return len(ready)


def _is_already(place: Path, data: bytes, mode: int) -> bool:
    try:
        now = place.lstat()
        return (
            stat.S_ISREG(now.st_mode)
            and stat.S_IMODE(now.st_mode) == mode
            and (now.st_uid, now.st_gid) == (os.geteuid(), os.getegid())
            and place.read_bytes() == data
        )
    except OSError:
        return False
