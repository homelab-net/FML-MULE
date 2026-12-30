"""Tests for the administrator's own TAK package (os/ftx-2027-iec/ftx_own_package.py).

Program Owner, 2026-12-30: the administrator uploads a data package; it is
checked, 50 MB at most, copied to the standby and offered when people join.
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FTX = ROOT / "os" / "ftx-2027-iec"
sys.path.insert(0, str(FTX))
spec = importlib.util.spec_from_file_location(
    "ftx_own_package", FTX / "ftx_own_package.py"
)
assert spec is not None and spec.loader is not None
op = importlib.util.module_from_spec(spec)
sys.modules["ftx_own_package"] = op
spec.loader.exec_module(op)
import ftx_uploads  # noqa: E402

MANIFEST = (
    '<MissionPackageManifest version="2"><Configuration>'
    '<Parameter name="uid" value="00000000-0000-4000-8000-000000000001"/>'
    '<Parameter name="name" value="Exercise overlays"/></Configuration>'
    '<Contents><Content ignore="false" zipEntry="a.kml"/></Contents>'
    "</MissionPackageManifest>"
)


def package(files: dict[str, bytes] | None = None, manifest: str = MANIFEST) -> bytes:
    """Return a data package as ATAK exports one, with invented contents."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        if manifest:
            z.writestr("MANIFEST/manifest.xml", manifest)
        for name, data in (files or {"a.kml": b"<kml/>"}).items():
            z.writestr(name, data)
    return out.getvalue()


def test_a_data_package_is_offered_by_its_own_name(tmp_path: Path) -> None:
    told = op.save(package(), "upload.zip", tmp_path)
    assert told["name"] == "Exercise overlays"
    offered = op.offer(tmp_path)
    assert offered == {
        "name": "Exercise overlays",
        "href": f"{op.HREF}{told['sha256']}.zip",
        "size_mb": 0.1,
    }
    assert op.serve(f"{told['sha256']}.zip", tmp_path) == tmp_path / op.FILE
    # Only its own address: an old or made-up one is not served.
    assert op.serve("0" * 64 + ".zip", tmp_path) is None
    assert op.serve("../package.json", tmp_path) is None


def test_nothing_is_offered_before_an_upload_or_after_it_is_removed(
    tmp_path: Path,
) -> None:
    assert op.offer(tmp_path) is None
    op.save(package(), "x.zip", tmp_path)
    op.remove(tmp_path)
    assert op.offer(tmp_path) is None
    assert op.for_standby(tmp_path) == []


def test_a_package_without_a_name_takes_its_file_name(tmp_path: Path) -> None:
    bare = MANIFEST.replace('<Parameter name="name" value="Exercise overlays"/>', "")
    assert op.check(package(manifest=bare), "Range cards.zip")["name"] == "Range cards"


def _zip_with_link() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("MANIFEST/manifest.xml", MANIFEST)
        info = zipfile.ZipInfo("a.kml")
        info.external_attr = (0o120777 << 16) | 0  # a symbolic link
        z.writestr(info, "/etc/passwd")
    return out.getvalue()


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (b"not a zip", "not a zip"),
        (package(manifest=""), "no MANIFEST/manifest.xml"),
        (package(manifest="<kml/>"), "not a TAK manifest"),
        (package(manifest="<oops"), "cannot be read"),
        (package({"../../etc/cron.d/x": b"x"}), "outside the package"),
        (package({"/abs/x.kml": b"x"}), "outside the package"),
        (package({"..\\\\x.kml": b"x"}), "outside the package"),
        (package({"C:/x.kml": b"x"}), "outside the package"),
        (_zip_with_link(), "a link to another file"),
    ],
)
def test_a_file_that_is_not_a_safe_data_package_is_refused(
    tmp_path: Path, data: bytes, said: str
) -> None:
    with pytest.raises(op.PackageError, match=said):
        op.save(data, "x.zip", tmp_path)
    assert op.offer(tmp_path) is None  # and nothing is offered


def test_50_mb_is_the_most(monkeypatch: pytest.MonkeyPatch) -> None:
    # The limit is the one ftx_uploads lets cross HaLow, so the standby gets it.
    assert op.MAX_BYTES == ftx_uploads.HALOW_MAX_BYTES == 50_000_000
    with pytest.raises(op.PackageError, match="50 MB is the most"):
        op.check(b"x" * (op.MAX_BYTES + 1))
    monkeypatch.setattr(op, "MAX_UNPACKED", 1000)
    with pytest.raises(op.PackageError, match="unpacks to"):
        op.check(package({"big.bin": bytes(2000)}))


def test_the_standby_gets_it_with_the_uploads_and_offers_it_after_a_takeover(
    tmp_path: Path,
) -> None:
    host, standby = tmp_path / "host", tmp_path / "standby"
    told = op.save(package(), "x.zip", host / "own")
    (host / "ots" / "uploads").mkdir(parents=True)
    listed = ftx_uploads.export(
        host / "ots",
        host / "replica",
        lambda _p: None,
        lambda _p: None,
        op.for_standby(host / "own"),
    )
    assert {e["path"] for e in listed} == {op.PREFIX + op.FILE, op.PREFIX + op.ABOUT}
    served = host / "replica"
    ftx_uploads.pull(
        (served / ftx_uploads.LIST).read_bytes(),
        standby / "replica",
        lambda name: (served / name).open("rb"),
        lambda: "wifi",
    )
    # A takeover: not into the TAK server's own folder, but offered again.
    target = standby / "ots" / "uploads"
    assert ftx_uploads.restore(standby / "replica", target, op.PREFIX) == 0
    assert not (target / "ftx-own-package").exists()
    copies = ftx_uploads.taken(standby / "replica", op.PREFIX)
    assert op.restore(copies, standby / "own") is True
    assert op.offer(standby / "own") == op.offer(host / "own")
    assert (
        json.loads((standby / "own" / op.ABOUT).read_text())["sha256"] == told["sha256"]
    )


def test_a_takeover_with_no_copy_offers_no_old_package(tmp_path: Path) -> None:
    op.save(package(), "x.zip", tmp_path)
    assert op.restore({}, tmp_path) is False
    assert op.offer(tmp_path) is None
