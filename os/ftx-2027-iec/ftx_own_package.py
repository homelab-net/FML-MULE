"""The administrator's own TAK data package, offered to everyone who joins.

The Program Owner, 2026-12-30: the administrator uploads a data package on the
setup page, at setup or later. It is checked here (a zip, a TAK manifest, no
name that leaves the package, 50 MB at most), kept on the host, copied to the
standby with the phones' uploads (ftx_uploads.py), and offered in the layers
step of joining: offer() is the hook the join page lists.

One package at a time: a new one replaces the old. Nothing in it is opened on
the node, run or sent to the TAK server; phones import it themselves.
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any
from xml.etree import ElementTree as ET

from ftx_durable import publish_bytes, publish_record, sync_directory

#: Beside the wizard's other records, which it alone writes (ftx-setup.service).
FOLDER = Path("/var/lib/fml-ftx/setup/own-package")
FILE, ABOUT = "package.zip", "package.json"
#: 50 MB at most (Program Owner, 2026-12-30), counted as ftx_uploads counts the
#: largest file that may cross HaLow, so the standby gets it over any path.
MAX_BYTES = 50_000_000
#: What a package may unpack to, and how many files it may hold: a small zip
#: that unpacks to gigabytes would fill a phone.
MAX_UNPACKED = 500_000_000
MAX_ENTRIES = 5000
#: The manifest ATAK, iTAK and WinTAK read (as ftx_places.package writes one).
MANIFEST = "MANIFEST/manifest.xml"
MANIFEST_MAX = 1 << 20
#: Its place in the list of uploads the standby copies (ftx_uploads.export).
PREFIX = "ftx-own-package/"
#: Where the wizard serves it, by its SHA-256 so a phone never keeps an old one.
HREF = "/setup/own-package/"
NAME_MAX = 60


class PackageError(ValueError):
    """A file that is not one to hand to phones; the message says what to do."""


def _leaves(name: str) -> bool:
    """Whether an entry's name could land outside the folder it is unpacked in."""
    if "\\" in name or name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        return True
    return ".." in PurePosixPath(name).parts


def check(data: bytes, filename: str = "") -> dict[str, Any]:
    """Return what the page says about a package, or raise PackageError."""
    if len(data) > MAX_BYTES:
        raise PackageError(
            f"The file is {len(data) / 1e6:.1f} MB and {MAX_BYTES // 1_000_000} MB "
            "is the most. Make the package smaller and upload it again."
        )
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        infos = z.infolist()
    except (zipfile.BadZipFile, ValueError, OSError):
        raise PackageError(
            "That file is not a zip. Export a data package (.zip) from ATAK or "
            "WinTAK and upload that."
        ) from None
    with z:
        if len(infos) > MAX_ENTRIES:
            raise PackageError(
                f"It holds {len(infos)} files and {MAX_ENTRIES} is the most."
            )
        unpacked = 0
        for info in infos:
            if _leaves(info.filename):
                raise PackageError(
                    f"It holds a file named {info.filename[:80]!r}, which would be "
                    "put outside the package. Make the package again."
                )
            if stat.S_ISLNK(info.external_attr >> 16):
                raise PackageError(
                    "It holds a link to another file. Make the package again "
                    "without links."
                )
            unpacked += info.file_size
        if unpacked > MAX_UNPACKED:
            raise PackageError(
                f"It unpacks to {unpacked / 1e6:.0f} MB and "
                f"{MAX_UNPACKED // 1_000_000} MB is the most."
            )
        found = {i.filename.lower(): i for i in infos}.get(MANIFEST.lower())
        if found is None or found.file_size > MANIFEST_MAX:
            raise PackageError(
                f"It has no {MANIFEST}, so it is not a TAK data package. Export "
                "it from ATAK or WinTAK as a data package and upload that."
            )
        try:
            root = ET.fromstring(z.read(found))  # noqa: S314 (1 MB at most)
        except (ET.ParseError, zipfile.BadZipFile, OSError, RuntimeError):
            raise PackageError(
                f"Its {MANIFEST} cannot be read. Make the package again."
            ) from None
    if root.tag != "MissionPackageManifest":
        raise PackageError(
            f"Its {MANIFEST} is not a TAK manifest. Make the package again."
        )
    named = root.find("Configuration/Parameter[@name='name']")
    name = (named.get("value") if named is not None else "") or Path(filename).stem
    name = " ".join(name.split())[:NAME_MAX] or "TAK package"
    return {"name": name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def save(data: bytes, filename: str, folder: Path = FOLDER) -> dict[str, Any]:
    """Check a package and make it the one offered; return what is known of it."""
    about = check(data, filename)
    folder.mkdir(parents=True, exist_ok=True)
    # The file first: the record never names one that is not whole.
    publish_bytes(folder / FILE, data, public=True)
    publish_record(folder / ABOUT, json.dumps(about) + "\n", public=True)
    return about


def remove(folder: Path = FOLDER) -> None:
    """Offer no package. The record goes first, so nothing offers a missing file."""
    for name in (ABOUT, FILE):
        (folder / name).unlink(missing_ok=True)
    if folder.is_dir():
        sync_directory(folder)


def about(folder: Path = FOLDER) -> dict[str, Any] | None:
    """Return the package offered now, or None when there is none or it is damaged."""
    try:
        told = json.loads((folder / ABOUT).read_text("utf-8"))
        size = (folder / FILE).stat().st_size
    except (OSError, ValueError):
        return None
    good = (
        isinstance(told, dict)
        and isinstance(told.get("name"), str)
        and isinstance(told.get("sha256"), str)
        and len(told["sha256"]) == 64
        and told.get("size") == size
    )
    return told if good else None


def offer(folder: Path = FOLDER) -> dict[str, Any] | None:
    """Return what the join page's layers step lists, or None: the hook for it.

    Returns the package's name, the address to download it from on the host's
    own site, and its size in MB, rounded up to a tenth.
    """
    told = about(folder)
    if told is None:
        return None
    return {
        "name": told["name"],
        "href": f"{HREF}{told['sha256']}.zip",
        "size_mb": -(-told["size"] // 100_000) / 10,
    }


def serve(asked: str, folder: Path = FOLDER) -> Path | None:
    """Return the file for a download address's last part, or None if not ours."""
    told = about(folder)
    if told is None or asked != f"{told['sha256']}.zip":
        return None
    return folder / FILE


def for_standby(folder: Path = FOLDER) -> list[tuple[str, Path]]:
    """Return the package's files as ftx_uploads.export lists them for the standby."""
    if about(folder) is None:
        return []
    return [(PREFIX + FILE, folder / FILE), (PREFIX + ABOUT, folder / ABOUT)]


def restore(copied: dict[str, Path], folder: Path = FOLDER) -> bool:
    """After a takeover: offer the host's package from the standby's copy.

    ``copied`` maps each listed path to the standby's checked copy of it
    (ftx_uploads.taken). Returns whether a package is offered. With no whole
    copy, none is: a package this node offered as an earlier host is removed.
    """
    files = {p.removeprefix(PREFIX): src for p, src in copied.items()}
    if set(files) != {FILE, ABOUT}:
        remove(folder)
        return False
    folder.mkdir(parents=True, exist_ok=True)
    publish_bytes(folder / FILE, files[FILE].read_bytes(), public=True)
    publish_bytes(folder / ABOUT, files[ABOUT].read_bytes(), public=True)
    if about(folder) is None:
        remove(folder)
        return False
    try:
        shutil.chown(folder, "ftx-setup", "ftx-setup")
        for name in (FILE, ABOUT):
            shutil.chown(folder / name, "ftx-setup", "ftx-setup")
    except (LookupError, PermissionError):
        pass  # not on a node: the tests' own folder
    return True
