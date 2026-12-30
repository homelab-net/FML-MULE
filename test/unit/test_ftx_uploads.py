"""Uploaded files reach the standby one by one (ftx_uploads.py)."""

import hashlib
import io
import json
import os
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "os/ftx-2027-iec"))
import ftx_replica as rp
import ftx_uploads as up


class Host:
    """A host's uploads folder, exported, and what was asked of it."""

    def __init__(self, tmp: Path, files: dict[str, bytes]) -> None:
        """Write the files and export them."""
        self.ots, self.out = tmp / "ots", tmp / "host-replica"
        self.asked: list[str] = []
        self.out.mkdir(parents=True)
        for name, data in files.items():
            path = self.ots / "uploads" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.export()

    def export(self) -> None:
        """List and copy what is there now."""
        up.export(self.ots, self.out, lambda p: None, lambda p: None)

    def listing(self) -> bytes:
        """Return the list as served."""
        return (self.out / up.LIST).read_bytes()

    def ask(self, name: str) -> io.BytesIO:
        """Open one served file."""
        self.asked.append(name)
        return io.BytesIO((self.out / name).read_bytes())


def names(folder: Path) -> list[bytes]:
    return sorted(p.read_bytes() for p in (folder / up.FOLDER).iterdir())


def test_uploads_are_copied_once_and_come_back_in_place(tmp_path: Path) -> None:
    host = Host(tmp_path, {"a.zip": b"one", "deep/b.jpg": b"two", "c.zip": b"one"})
    here = tmp_path / "standby"
    assert up.pull(host.listing(), here, host.ask, lambda: "wifi") == ""
    assert names(here) == [b"one", b"two"] and len(host.asked) == 2
    assert up.pull(host.listing(), here, host.ask, lambda: "wifi") == ""
    assert len(host.asked) == 2  # nothing is fetched twice
    back = tmp_path / "restored"
    assert up.restore(here, back) == 0
    assert (back / "a.zip").read_bytes() == (back / "c.zip").read_bytes() == b"one"
    assert (back / "deep/b.jpg").read_bytes() == b"two"
    # A file deleted on the host goes from both copies.
    (host.ots / "uploads/deep/b.jpg").unlink()
    host.export()
    up.pull(host.listing(), here, host.ask, lambda: "wifi")
    assert names(host.out) == names(here) == [b"one"]


def test_a_large_upload_waits_on_halow_and_the_others_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Program Owner, 2026-12-22: over 50 MB only by the Wi-Fi mesh or a cable."""
    assert up.HALOW_MAX_BYTES == 50_000_000
    monkeypatch.setattr(up, "HALOW_MAX_BYTES", 10)
    host = Host(tmp_path, {"big": b"x" * 11, "small": b"y" * 10})
    here = tmp_path / "standby"
    left = up.pull(host.listing(), here, host.ask, lambda: "halow")
    assert left == "1 uploads over 50 MB wait for the Wi-Fi mesh or a cable"
    assert names(here) == [b"y" * 10]
    assert up.restore(here, tmp_path / "r") == 1  # said at takeover, not hidden
    assert up.pull(host.listing(), here, host.ask, lambda: "wifi") == ""
    assert len(names(here)) == 2


def test_a_copy_stops_when_the_path_turns_to_halow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(up, "HALOW_MAX_BYTES", 10)
    monkeypatch.setattr(up, "ROUTE_CHECK_BYTES", 1)
    host, here = Host(tmp_path, {"big": b"x" * 11}), tmp_path / "standby"
    path = iter(["wifi", "halow"])
    assert "wait" in up.pull(host.listing(), here, host.ask, lambda: next(path))
    assert names(here) == []


def test_a_damaged_or_endless_file_is_refused(tmp_path: Path) -> None:
    host, here = Host(tmp_path, {"a": b"aaa", "b": b"bbbb"}), tmp_path / "standby"
    bad = {"a": b"zzz", "b": b"bbbb" * 9}
    digest = {
        hashlib.sha256(v).hexdigest(): k for v, k in ((b"aaa", "a"), (b"bbbb", "b"))
    }
    left = up.pull(
        host.listing(),
        here,
        lambda name: io.BytesIO(bad[digest[name.split("/")[1]]]),
        lambda: "wifi",
    )
    assert left == "2 uploads failed and will be tried again" and names(here) == []


def test_a_listed_path_cannot_leave_the_folder(tmp_path: Path) -> None:
    good = {"path": "a", "sha256": "0" * 64, "size": 1}
    for path in ("/etc/passwd", "../x", "a/../../x", "", "./a"):
        assert not up._sound({**good, "path": path}), path
    assert up._sound(good)
    assert not up._sound({**good, "sha256": "../secrets.env"})
    assert not up._sound({**good, "size": -1})


def test_accounts_and_points_are_not_held_up_by_a_queue(tmp_path: Path) -> None:
    host, here = Host(tmp_path, {"a": b"a", "b": b"bb"}), tmp_path / "standby"
    clock = iter([0.0, 0.0, up.RUN_S + 1])
    left = up.pull(host.listing(), here, host.ask, lambda: "wifi", lambda: next(clock))
    assert left == "1 uploads are next" and names(here) == [b"a"]


def test_only_a_listed_name_is_served(tmp_path: Path) -> None:
    host = Host(tmp_path, {"a": b"a"})
    (name,) = [f"uploads/{p.name}" for p in (host.out / "uploads").iterdir()]
    assert rp.serve(name, "t", "t", host.out) == host.out / name
    assert rp.serve("uploads.json", "t", "t", host.out)
    assert rp.serve(name, "wrong", "t", host.out) is None
    for bad in ("uploads/../uploads.json", "uploads/", "uploads/copying"):
        assert rp.serve(bad, "t", "t", host.out) is None


def test_a_failed_upload_never_fails_the_copy_itself(tmp_path: Path) -> None:
    def gone(name: str) -> io.BytesIO:
        raise OSError("link lost")

    assert rp.pull_uploads("u", "t", lambda: "wifi", tmp_path, gone).startswith("not")
    host = Host(tmp_path / "h", {"a": b"a"})
    assert rp.pull_uploads("u", "t", lambda: "wifi", tmp_path, host.ask) == ""
    assert json.loads((tmp_path / up.LIST).read_text())[0]["path"] == "a"


def test_the_tak_server_takes_no_upload_over_50_mb() -> None:
    """A node cannot tell which link another phone will fetch it over."""
    conf = Path(up.__file__).parent / "templates/nginx-ots.conf"
    text = conf.read_text()
    # A video request holds connection details only, never the picture.
    head, _, rest = text.partition("location ~ ^/video/")
    video, _, tail = rest.partition("\n    }\n")
    assert "client_max_body_size 64k;" in video
    # The administrator's own package is a file in a form: the file itself is
    # held to the same 50,000,000 bytes by ftx_own_package.check.
    head, _, rest = (head + tail).partition("location = /setup/own-package {")
    own, _, tail = rest.partition("\n    }\n")
    assert "client_max_body_size 51m;" in own
    own_package = Path(up.__file__).parent / "ftx_own_package.py"
    assert "MAX_BYTES = 50_000_000" in own_package.read_text()
    lines = (head + tail).splitlines()
    limits = [x.split()[1] for x in lines if "max_body" in x]
    # nginx reads "50M" as 52,428,800 bytes, which HaLow would then never carry.
    assert limits == [f"{up.HALOW_MAX_BYTES};"] * 2


def test_a_damaged_copy_is_fetched_again(tmp_path: Path) -> None:
    host = Host(tmp_path / "h", {"a": b"aaaa", "b": b"bbbb"})
    out = tmp_path / "copy"
    take = lambda: up.pull(host.listing(), out, host.ask, lambda: "wifi")  # noqa: E731
    assert take() == ""
    a, b = (out / up.FOLDER / hashlib.sha256(x).hexdigest() for x in (b"aaaa", b"bbbb"))
    a.write_bytes(b"a")
    b.write_bytes(b"bbbX")
    host.asked.clear()
    assert take() == ""
    assert (a.read_bytes(), len(host.asked)) == (b"aaaa", 1)
    # Same size: seen when the copy is next due to be read.
    old = time.time() - up.CHECK_EVERY_S - 1
    os.utime(b, (old, old))
    assert take() == ""
    assert b.read_bytes() == b"bbbb"


def test_the_list_and_its_files_change_only_under_the_takeovers_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held: list[bool] = []

    @contextmanager
    def lock() -> Iterator[None]:
        held.append(True)
        yield
        held.pop()

    seen: dict[str, bool] = {}
    for name in ("_publish", "_drop_unlisted"):
        real = getattr(up, name)
        note = lambda *a, n=name, r=real: (seen.update({n: bool(held)}), r(*a))[1]  # noqa: E731
        monkeypatch.setattr(up, name, note)
    host = Host(tmp_path / "h", {"a": b"a"})
    seen.clear()

    def ask(name: str) -> io.BytesIO:
        assert not held, "a fetch must not hold up a takeover"
        return host.ask(name)

    assert up.pull(host.listing(), tmp_path / "c", ask, lambda: "wifi", lock=lock) == ""
    assert seen == {"_publish": True, "_drop_unlisted": True}
