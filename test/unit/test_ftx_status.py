"""Tests for os/ftx-2027-iec/ftx_status.py, the FTX node status page.

The rule pinned here is AGENTS.md characteristic failure 5: a check that cannot
answer says ``unknown``. It never says ``ok``.
"""

from __future__ import annotations

import importlib.util
import json
import socket
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ftx_status", ROOT / "os" / "ftx-2027-iec" / "ftx_status.py"
)
assert _spec is not None and _spec.loader is not None
st = importlib.util.module_from_spec(_spec)
sys.modules["ftx_status"] = st
_spec.loader.exec_module(st)


def boom() -> str:
    raise RuntimeError("cannot tell")


def test_a_check_that_raises_or_answers_nonsense_is_unknown() -> None:
    out = st.evaluate([("a", boom), ("b", lambda: "fine"), ("c", lambda: "ok")])
    assert [r["state"] for r in out] == ["unknown", "unknown", "ok"]


def test_unit_check_is_unknown_without_systemctl(monkeypatch: object) -> None:
    def no_systemctl(*_a: object, **_k: object) -> None:
        raise FileNotFoundError("/usr/bin/systemctl")

    monkeypatch.setattr(st.subprocess, "run", no_systemctl)
    assert st.unit_active("ftx-martin.service")() == "unknown"


def test_tcp_check_sees_an_open_and_a_closed_port() -> None:
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    assert st.tcp_open("127.0.0.1", port)() == "ok"
    srv.close()
    assert st.tcp_open("127.0.0.1", port)() == "bad"


def test_clock_before_this_software_existed_is_bad() -> None:
    assert st.clock_plausible(lambda: datetime(2000, 1, 1, tzinfo=UTC))() == "bad"
    assert st.clock_plausible(lambda: datetime(2027, 1, 20, tzinfo=UTC))() == "ok"


def test_checks_follow_the_node_role() -> None:
    labels = [c[0] for c in st.checks_for({"role": "access", "lora": False}, "x")]
    assert "TAK server process" not in labels and "Meshtastic gateway" not in labels
    labels = [c[0] for c in st.checks_for({"role": "authority", "lora": True}, "x")]
    assert "TAK server process" in labels and "Meshtastic gateway" in labels


def test_status_file_is_written_whole(tmp_path: Path) -> None:
    f = st.write(
        {"node": "mule-a", "role": "authority"},
        [{"label": "x", "state": "ok"}],
        tmp_path,
    )
    doc = json.loads(f.read_text())
    assert doc["node"] == "mule-a" and doc["checks"][0]["state"] == "ok"
    assert not (tmp_path / ".status.json.tmp").exists()
