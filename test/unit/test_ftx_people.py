"""Tests for os/ftx-2027-iec/ftx_people.py: how far each person has come (B-36)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os" / "ftx-2027-iec"))
import ftx_people as people  # noqa: E402

HEAD = "  sl  local_address rem_address   st\n"


def row(address: str) -> str:
    """One established connection to port 8089 from address, as Linux prints it."""
    raw = bytes(int(p) for p in address.split("."))[::-1].hex().upper()
    return f"   1: 01004D0A:1F99 {raw}:D431 01\n"


def devices(*pages: list[dict[str, Any]]) -> Any:  # noqa: ANN401
    """Answer /api/eud as OpenTAKServer 1.8.4 does."""

    def get(path: str) -> dict[str, Any]:
        asked = parse_qs(urlsplit(path).query)
        assert urlsplit(path).path == "/api/eud" and asked["sort_by"] == ["uid"]
        n = int(asked["page"][0])
        return {"results": pages[n - 1], "total_pages": len(pages)}

    return get


def test_owners_reads_every_page() -> None:
    get = devices(
        [{"uid": "u1", "username": "ann"}, {"uid": "gw", "username": None}],
        [{"uid": "u2", "username": "ben"}],
    )
    assert people.owners(get) == {"u1": "ann", "u2": "ben"}
    with pytest.raises(ValueError, match="device list"):
        people.owners(lambda _path: None)


@pytest.mark.skipif(sys.byteorder != "little", reason="the table is little-endian")
def test_each_person_has_a_state(tmp_path: Path) -> None:
    """Whoever OpenTAKServer still calls Connected counts only with a connection."""
    node = tmp_path / "node.json"
    node.write_text(json.dumps({"address": "10.77.0.1"}))
    get = devices(
        [
            {"uid": "u1", "username": "ann", "last_status": "Connected"},
            {"uid": "u2", "username": "ben", "last_status": "Connected"},
            {"uid": "fml-web-1", "username": "dee"},
            {"uid": "fml-web-2", "username": "ben"},
        ]
    )
    # ann; one unknown and one with no fix; this host's gateway; the standby's check.
    table = HEAD + "".join(
        row(a)
        for a in ("10.77.1.50", "10.77.1.52", "10.77.1.53", "10.77.0.1", "10.77.0.2")
    )
    users = {"10.77.1.50": "u1", "10.77.1.51": "u2", "10.77.1.53": "u3"}
    placed = {"10.77.1.50", "10.77.1.51"}
    got = people.read(
        ["ann", "ben", "cat", "dee"],
        get,
        node,
        lambda: table,
        lambda: users,
        lambda: placed,
    )
    assert got == (
        {
            "ann": people.CONNECTED,
            "ben": people.AWAY,
            "cat": people.NOT_JOINED,
            "dee": people.BROWSER,
        },
        2,
    )


def test_only_a_marked_address_has_a_position(tmp_path: Path) -> None:
    (tmp_path / "10.77.1.50").write_text("u1")
    (tmp_path / f"10.77.1.51{people.ftx_go.FIX}").touch()
    assert people.placed(tmp_path) == {"10.77.1.51"}
    assert people.placed(tmp_path / "none") == set()
    assert people.ftx_where.tak_users(tmp_path) == {"10.77.1.50": "u1"}
    # The server's side runs apart from this one, and must write the same name.
    presence = (ROOT / "os" / "ftx-2027-iec" / "ftx_presence.py").read_text("utf-8")
    assert f'FIX = "{people.ftx_go.FIX}"' in presence
