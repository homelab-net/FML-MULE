"""What the standby says about a takeover on its status page (ftx_standby.py)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os/ftx-2027-iec"))
import ftx_replica  # noqa: E402
import ftx_standby as standby  # noqa: E402
import ftx_status  # noqa: E402

MONO = 5000.0


@pytest.fixture(autouse=True)
def _clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "monotonic", lambda: MONO)


def make(
    root: Path,
    *,
    heard: float | None = 40.0,
    epoch: int = 3,
    copy: float | None = 240.0,
    copied: int = 3,
    down: float | None = None,
) -> dict[str, Any]:
    """Lay out a standby: when it heard the host, its copy, and the outage."""
    replica = root / "replica"
    replica.mkdir()
    if copy is not None:
        (replica / ftx_replica.SNAPSHOT).write_bytes(b"x")
        made = {"epoch": copied, "created": int(time.time() - copy)}
        (replica / ftx_replica.MANIFEST).write_text(json.dumps(made))
    if heard is not None:
        beat = {"epoch": epoch, "state": "up", "heard_monotonic": MONO - heard}
        (root / "beat.json").write_text(json.dumps(beat))
    since = None if down is None else MONO - down
    (root / "out.json").write_text(json.dumps({"halow_down_since": since}))
    files = {"heartbeat_file": root / "beat.json", "outage_file": root / "out.json"}
    return {"state": root, "listening": 100.0, **files}


def said(rows: list[dict[str, str]]) -> dict[str, tuple[str, str]]:
    """Return each row by its label."""
    return {r["label"]: (r["state"], r.get("note", "")) for r in rows}


def test_a_healthy_standby_says_so_with_the_age_of_its_copy(tmp_path: Path) -> None:
    got = said(standby.rows(False, **make(tmp_path)))
    assert got == {
        "Main MULE heard on LoRa": ("ok", "less than 1 min ago"),
        "Able to take over": ("ok", "from a copy made 4 min ago"),
    }


@pytest.mark.parametrize(
    ("how", "why"),
    [
        ({"copy": None}, "no copy"),
        ({"heard": None}, "not heard the main MULE"),
        ({"copied": 2}, "before the last takeover"),
        ({"copy": 3000.0}, "what came later would be missing"),
    ],
)
def test_the_reason_it_could_not_take_over_is_said(
    tmp_path: Path, how: dict[str, Any], why: str
) -> None:
    state, note = said(standby.rows(False, **make(tmp_path, **how)))[
        "Able to take over"
    ]
    assert state == "bad" and why in note


def test_a_stopped_lora_program_is_why_it_cannot(tmp_path: Path) -> None:
    made = make(tmp_path, heard=600.0, down=600.0) | {"listening": None}
    got = said(standby.rows(True, **made))
    assert "LoRa program is not running" in got["Able to take over"][1]
    assert got["Takeover"] == (
        "bad",
        "it will not happen by itself. Bring the main MULE back",
    )


def test_a_silent_host_gives_the_time_left_and_no_names(tmp_path: Path) -> None:
    rows = standby.rows(True, **make(tmp_path, heard=100.0, down=90.0))
    got = said(rows)
    assert rows[0]["label"] == "Takeover"
    assert "starts in about 2 min" in got["Takeover"][1]
    assert "paper roster and voice radio" in got["People and emergencies"][1]


def test_no_takeover_while_lora_still_hears_the_host(tmp_path: Path) -> None:
    got = said(standby.rows(True, **make(tmp_path, heard=20.0, down=900.0)))
    assert "not now" in got["Takeover"][1]


def test_only_a_standby_with_lora_says_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    timer = tmp_path / "timer"
    monkeypatch.setattr(ftx_status, "PULL_TIMER", timer)
    assert ftx_status.standby_rows({"role": "access", "lora": True}, []) == []
    timer.touch()
    assert ftx_status.standby_rows({"role": "authority", "lora": True}, []) == []
    assert ftx_status.standby_rows({"role": "access"}, []) == []
    assert ftx_status.standby_rows({"role": "access", "lora": True}, [])
