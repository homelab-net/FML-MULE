"""Publish a small FTX state record across abrupt shutdowns (O-11)."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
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
