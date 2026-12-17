"""Publish a small FTX state record across abrupt shutdowns (O-11)."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path


def sync_directory(directory: Path) -> None:
    """Persist name changes on the node's Linux filesystem."""
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def publish_record(path: Path, text: str, *, public: bool = False) -> None:
    """Sync the record and its name. Keep private records owner-only."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(text.encode("utf-8"))
            stream.flush()
            if public:
                os.fchmod(stream.fileno(), 0o644)
            os.fsync(stream.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    sync_directory(path.parent)
