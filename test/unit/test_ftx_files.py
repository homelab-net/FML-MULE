"""Tests for patch-ots-files.py: files and range lines reach everyone (B-61).

OpenTAKServer is not among the test packages, so these run the changed lines with
stand-ins. The real server is used in test/ftx-2027-iec/lab_smoke.py (check_files).
"""

from __future__ import annotations

import importlib.util
import textwrap
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "os/ftx-2027-iec/patch-ots-files.py"
spec = importlib.util.spec_from_file_location("patch_ots_files", SCRIPT)
assert spec is not None and spec.loader is not None
files = importlib.util.module_from_spec(spec)
spec.loader.exec_module(files)


def _pinned(changes: tuple[tuple[str, str], ...]) -> str:
    return "# before\n" + "# between\n".join(old for old, _new in changes) + "# after\n"


@pytest.mark.parametrize("name", list(files.CHANGES))
def test_each_change_is_made_once_and_only_to_the_pinned_text(name: str) -> None:
    changes = files.CHANGES[name]
    out = files.patch(_pinned(changes), changes)
    assert all(out.count(new) == 1 for _old, new in changes)
    assert files.patch(out, changes) == out  # installing again
    with pytest.raises(ValueError, match="differs"):
        files.patch("# another version\n", changes)
    with pytest.raises(ValueError, match="differs"):
        files.patch(_pinned(changes) * 2, changes)


def test_a_line_that_cannot_be_stored_is_still_passed_on() -> None:
    did: list[str] = []

    class Parser:
        context = pytest.MonkeyPatch.context()
        db = SimpleNamespace(session=SimpleNamespace(rollback=lambda: did.append("un")))
        logger = SimpleNamespace(error=did.append)

        def parse_rbline(self, *_a: object) -> None:
            raise TypeError("no range")

    code = textwrap.dedent(files.LINES[0][1]) + "did.append('passed on')\n"
    names: dict[str, Any] = dict(did=did, self=Parser(), event=0, uid=0)
    exec(code, names | {"point_pk": 0, "cot_pk": 0})  # noqa: S102
    assert did == ["un", "Failed to store R&B line: no range", "passed on"]


@pytest.mark.parametrize(("units", "mils"), [(None, False), ("0", False), ("1", True)])
def test_a_line_with_no_unit_is_in_degrees(units: str | None, mils: bool) -> None:
    code = "if 1:\n" + files.UNITS[0][1] + "            mils = False\n"
    names: dict[str, Any] = {"self": SimpleNamespace(bearing_units=units), "mils": True}
    exec(code, names)  # noqa: S102
    assert names["mils"] is mils


def test_the_end_of_a_line_is_plain_numbers() -> None:
    class Array(float):
        """What the database refuses: not exactly a float. It comes in a list."""

    code = "def end(start_point, great_circle):\n"
    code += "".join(new for _old, new in files.UNITS[1:3])
    names: dict[str, Any] = {}
    exec(code, names)  # noqa: S102
    got = names["end"](
        SimpleNamespace(longitude=1.0),
        lambda **_k: {"latitude": [Array(2)], "longitude": [Array(3)]},
    )
    assert got == {"latitude": 2.0, "longitude": 3.0}
    assert {type(v) for v in got.values()} == {float}


@pytest.mark.parametrize(
    ("units", "name"), [(None, "degrees"), (0, "degrees"), (1, "mils"), (7, None)]
)
def test_a_line_with_no_or_an_unknown_unit_does_not_break_the_map(
    units: int | None, name: str | None
) -> None:
    code = "(\n" + files.UNITS[4][1] + ")"
    line = SimpleNamespace(bearing_unit_names=["degrees", "mils"], bearing_units=units)
    assert eval(code, {"self": line}) == name  # noqa: S307


@pytest.mark.parametrize(
    ("taken", "kept"),
    [(True, "image-abcdef01.zip"), (False, "image.zip")],
)
def test_a_second_package_with_one_name_gets_a_name_of_its_own(
    taken: bool, kept: str
) -> None:
    import os

    class Column:
        def __ne__(self, _other: object) -> bool:  # type: ignore[override]
            return True

        __hash__ = None  # type: ignore[assignment]

    query = SimpleNamespace(where=lambda *_a: None)
    db = SimpleNamespace(
        select=lambda _m: query,
        session=SimpleNamespace(
            execute=lambda _q: SimpleNamespace(first=lambda: taken or None)
        ),
    )
    package = SimpleNamespace()
    names: dict[str, Any] = {
        "os": os,
        "db": db,
        "DataPackage": SimpleNamespace(filename=Column(), hash=Column()),
        "data_package": package,
        "filename": "image.zip",
        "sha256_hash": "abcdef0123",
    }
    exec(textwrap.dedent(files.PACKAGES[0][1]), names)  # noqa: S102
    assert package.filename == kept


def test_two_mission_files_with_one_name_are_both_on_disk(tmp_path: Path) -> None:
    import hashlib
    import os

    body = textwrap.dedent(files.MISSION_FILES[0][1]) + "    f.write(data)\n"
    for data in (b"one", b"two"):
        names: dict[str, Any] = {
            "os": os,
            "sha256": hashlib.sha256(data),
            "file_name": "image.jpg",
            "data": data,
            "app": SimpleNamespace(config={"UPLOAD_FOLDER": str(tmp_path)}),
        }
        exec(body, names)  # noqa: S102
        stored = tmp_path / f"{hashlib.sha256(data).hexdigest()}.jpg"
        assert stored.read_bytes() == data
    assert len(list(tmp_path.iterdir())) == 2


def test_the_server_starts_without_downloading_anything() -> None:
    """BB-195: it waited for GitHub before it answered, without a time limit."""
    (_old, fetch), (_old2, read) = files.ICONS
    assert "requests" not in fetch + read
    installer = (SCRIPT.parent / "install.sh").read_text("utf-8")
    assert "$PREFIX/iconsets.sqlite" in installer and "PREFIX=/opt/fml-ftx" in installer
    assert "/opt/fml-ftx/iconsets.sqlite?mode=ro" in read
