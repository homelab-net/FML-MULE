"""Tests for os/ftx-2027-iec/ftx_person.py: one person's connection file (B-36)."""

from __future__ import annotations

import importlib.util
import io
import json
import shutil
import subprocess
import sys
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
FTX = ROOT / "os" / "ftx-2027-iec"
_spec = importlib.util.spec_from_file_location("ftx_person", FTX / "ftx_person.py")
assert _spec is not None and _spec.loader is not None
person = importlib.util.module_from_spec(_spec)
sys.modules["ftx_person"] = person
_spec.loader.exec_module(person)


class Server:
    """OpenTAKServer's four calls, in memory."""

    def __init__(self, broken: str = "") -> None:
        """Hold another person's file from before."""
        self.files = {"bo_CONFIG_iTAK.zip": b"bo"}
        self.broken, self.hosts = broken, set()
        self.base, self.opener = "http://127.0.0.1:8081", self

    def open(self, request, timeout: float) -> object:  # noqa: ANN001
        """Answer one request."""
        path, method = request.full_url.removeprefix(self.base), request.get_method()
        self.hosts.add(request.get_header("Host"))
        if self.broken and self.broken in path:
            raise urllib.error.HTTPError(path, 500, "broken", None, None)  # type: ignore[arg-type]
        body: object = {}
        if method == "POST":
            name = json.loads(request.data)["username"]
            self.files |= {f"{name}{e}": e.encode() for e in person.APPS.values()}
        elif method == "DELETE":
            self.files = {n: d for n, d in self.files.items() if n != path[-len(n) :]}
        elif "download" in path:
            return io.BytesIO(self.files[path.partition("hash=")[2]])
        else:
            body = {"results": [{"filename": n, "hash": n} for n in self.files]}
        return io.BytesIO(json.dumps(body).encode())


def test_the_file_is_taken_and_not_left_for_others() -> None:
    server = Server()
    got = person.connection_files(server, "ann", "ots.ftx.lan")
    assert got == {"iphone": b"_CONFIG_iTAK.zip", "android": b"_CONFIG.zip"}
    assert list(server.files) == ["bo_CONFIG_iTAK.zip"]
    assert server.hosts == {"ots.ftx.lan"}  # it becomes the address in the file


def test_a_failed_download_still_clears_the_listing() -> None:
    server = Server(broken="download")
    with pytest.raises(person.PersonError, match="500"):
        person.connection_files(server, "ann", "ots.ftx.lan")
    assert list(server.files) == ["bo_CONFIG_iTAK.zip"]


def test_a_link_ends_by_time_by_use_and_by_a_newer_one() -> None:
    now = SimpleNamespace(t=0.0)
    links = person.Links(lambda: now.t)
    first = links.add("ann", {"iphone": b"1"})
    assert links.name(first) == "ann" and links.name("guess") is None
    assert links.take(first, "android") is None
    second = links.add("ann", {"iphone": b"2"})
    assert links.name(first) is None
    assert links.take(second, "iphone") == b"2"
    now.t = person.AFTER_DOWNLOAD_S - 1
    assert links.take(second, "iphone") == b"2"
    now.t += 2
    assert links.take(second, "iphone") is None and links.name(second) is None
    third = links.add("ann", {"iphone": b"3"})
    now.t += person.LINK_S
    assert links.name(third) is None


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")
def test_the_tak_certificate_suits_the_name_phones_are_given(tmp_path: Path) -> None:
    """BB-56."""
    ca, leaf = tmp_path / "ca", tmp_path / "ca/certs/opentakserver/opentakserver"
    leaf.parent.mkdir(parents=True)

    def run(*a: str, feed: str = "") -> str:
        return subprocess.run(  # noqa: S603
            a, check=True, capture_output=True, text=True, input=feed
        ).stdout

    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-days", "30", "-subj",
        "/CN=test CA", "-passout", "pass:secret", "-keyout",
        str(ca / "ca-do-not-share.key"), "-out", str(ca / "ca.pem"))  # fmt: skip
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-noenc", "-subj",
        "/C=WW/O=ZZ/CN=opentakserver", "-keyout", f"{leaf}.nopass.key", "-out",
        f"{leaf}.pem")  # fmt: skip
    key = run("openssl", "x509", "-in", f"{leaf}.pem", "-noout", "-pubkey")
    script = ["sh", str(FTX / "ftx-browser-tls.sh"), "tak", str(ca), "ots.ftx.lan"]
    run(*script, feed="secret\n")
    for name in ("ots.ftx.lan", "opentakserver"):
        run("openssl", "verify", "-CAfile", str(ca / "ca.pem"), "-verify_hostname",
            name, f"{leaf}.pem")  # fmt: skip
    text = run("openssl", "x509", "-in", f"{leaf}.pem", "-noout", "-subject", "-pubkey")
    assert key in text and "opentakserver" in text
    assert Path(f"{leaf}.pem").read_text().count("BEGIN CERTIFICATE") == 2
    done = Path(f"{leaf}.pem").read_bytes()
    run(*script)  # a second install needs no password and changes nothing
    assert Path(f"{leaf}.pem").read_bytes() == done
