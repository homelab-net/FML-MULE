"""Tests for the file that lets a new ATAK trust a MULE (ftx_trust.py)."""

import io
import subprocess
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

FTX = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(FTX))
import ftx_person  # noqa: E402
import ftx_trust as trust  # noqa: E402


def openssl(*args: str) -> str:
    done = subprocess.run(  # noqa: S603
        ["openssl", *args],  # noqa: S607
        check=True,
        capture_output=True,
    )
    return done.stdout.decode()


@pytest.fixture
def authority(tmp_path: Path) -> Path:
    """Return a file with a certificate and, as a trap, its private key."""
    key, pem = tmp_path / "ca.key", tmp_path / "ca.pem"
    openssl(
        *("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=Test-CA"),
        *("-days", "2", "-keyout", str(key), "-out", str(pem)),
    )
    pem.write_text(pem.read_text() + key.read_text())
    return pem


def test_the_file_holds_the_named_certificate_and_no_key(
    authority: Path, tmp_path: Path
) -> None:
    out = tmp_path / trust.NAME
    assert trust.main([str(authority), "ots.ftx.lan", str(out)]) == 0
    assert out.stat().st_mode & 0o444 == 0o444  # the web server reads it
    with zipfile.ZipFile(io.BytesIO(out.read_bytes())) as made:
        names = made.namelist()
        store = tmp_path / "got.p12"
        store.write_bytes(made.read(f"mule/{trust.CERTIFICATE}"))
        settings = made.read("mule/mule.pref").decode()
        listed = ET.fromstring(made.read("MANIFEST/manifest.xml"))  # noqa: S314
    held = openssl(
        *("pkcs12", "-in", str(store), "-nodes"),
        *("-passin", f"pass:{trust.PASSWORD}"),
    )
    assert "PRIVATE KEY" not in held and held.count("BEGIN CERTIFICATE") == 1
    # Without a name ATAK 5.5.1.8 "found 0 certs" in the same file.
    assert "friendlyName: MULE" in held
    # Settings that came before the certificate named a file that was not there yet.
    order = [c.get("zipEntry") for c in listed.iter("Content")]
    assert order == [f"mule/{trust.CERTIFICATE}", "mule/mule.pref"]
    assert set(order) < set(names)
    assert '"enabled0" class="class java.lang.Boolean">false<' in settings
    assert "ots.ftx.lan:8089:ssl" in settings


def test_a_missing_authority_is_said_and_leaves_no_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / trust.NAME
    assert trust.main([str(tmp_path / "none.pem"), "ots.ftx.lan", str(out)]) == 1
    assert "was not made" in capsys.readouterr().err and not out.exists()


def fetched(page: str) -> list[str]:
    """Return what ATAK would fetch for each link on the page, in order."""
    links = [part.split('"')[0] for part in page.split('href="tak:')[1:]]
    return [
        urllib.parse.parse_qs(urllib.parse.urlsplit("tak:" + link).query)["url"][0]
        for link in links
    ]


def test_atak_gets_the_certificate_first_and_the_identity_only_over_https() -> None:
    page = ftx_person.steps("tok-1", "ann", "Android", domain="mule.lan")
    assert fetched(page) == [
        "http://ots.mule.lan/mule.zip",
        "https://ots.mule.lan/setup/file/tok-1/android.zip",
    ]
    # Nothing downloads by itself: the browser's copy only got in the way.
    assert "location.href" not in page
    assert "location.href" in ftx_person.steps("tok-1", "ann", "iPhone")


def test_the_installer_makes_it_from_the_public_certificate() -> None:
    install = (FTX / "install.sh").read_text("utf-8")
    line = next(x for x in install.splitlines() if "ftx_trust.py" in x)
    assert "/ca/ca.pem" in line and line.rstrip(" |").endswith('/www/mule.zip"')
