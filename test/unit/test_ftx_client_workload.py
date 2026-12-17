"""Test aggregate delivery accounting for the native EUD workload."""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "test" / "ftx-2027-iec"))
import client_workload as workload  # noqa: E402


def chat(message_id: str) -> ET.Element:
    """Build a synthetic observation with the upstream message identity."""
    event = ET.Element("event", {"type": "b-t-f"})
    detail = ET.SubElement(event, "detail")
    ET.SubElement(detail, "__chat", {"messageId": message_id})
    return event


def test_delivery_counts_distinguish_missing_duplicates_and_other_traffic() -> None:
    received = [chat("one"), chat("one"), chat("other"), ET.Element("event")]
    assert workload.summarize(received, {"one", "two"}) == {
        "expected": 2,
        "delivered": 1,
        "missing": 1,
        "duplicates": 1,
    }


def test_empty_delivery_window_is_loss_not_success() -> None:
    assert workload.summarize([], {"one", "two"})["missing"] == 2


def test_all_expected_messages_once() -> None:
    assert workload.summarize([chat("one"), chat("two")], {"one", "two"}) == {
        "expected": 2,
        "delivered": 2,
        "missing": 0,
        "duplicates": 0,
    }


@pytest.mark.parametrize("clients", ["0", "1", "-1"])
def test_invalid_client_count_rejected(clients: str) -> None:
    with pytest.raises(SystemExit) as error:
        workload.main(
            [
                "--clients",
                clients,
                "--host",
                "example.invalid",
                "--secrets",
                "unused",
                "--out",
                "unused",
            ]
        )
    assert error.value.code == 2


def test_positions_require_this_round_and_distinct_peers() -> None:
    peers = {"one", "two"}
    current = ET.fromstring(workload.smoke.sa("one", "A", 1.0, 0.0))  # noqa: S314 (local synthetic fixture)
    old = ET.fromstring(workload.smoke.sa("two", "B", 0.0, 0.0))  # noqa: S314 (local synthetic fixture)
    assert workload.positions([current, current, old, chat("one")], peers, 1.0) == 1
    assert workload.positions([current], {"two"}, 1.0) == 0


def test_failed_round_prints_only_aggregate_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A failed ladder stops before the summary artifact gets uploaded."""
    smoke = workload.smoke
    monkeypatch.setattr(smoke.ots_bootstrap, "Api", MagicMock())
    monkeypatch.setattr(smoke.ots_bootstrap, "read_secret", MagicMock())
    monkeypatch.setattr(
        smoke,
        "enroll_clients",
        lambda api, host, roles, *args: dict.fromkeys(roles, ()),
    )
    monkeypatch.setattr(smoke, "cot_connect", MagicMock())
    reader = MagicMock(closed=True)
    reader.read.return_value = [chat("private-fixture")]
    monkeypatch.setattr(smoke, "EventReader", MagicMock(return_value=reader))
    monkeypatch.setattr(smoke, "required_maps", lambda *args: [])
    out = tmp_path / "report.json"
    clients = 2
    rc = workload.main(
        [
            "--clients",
            str(clients),
            "--rounds",
            "1",
            "--host",
            "example.invalid",
            "--secrets",
            "unused",
            "--out",
            str(out),
        ]
    )
    assert rc != 0
    (row,) = json.loads(out.read_text())["results"]
    assert row["missing"] == row["closed_streams"] == clients
    output = capsys.readouterr().out
    assert "private-fixture" not in output
    for key in (
        "expected",
        "positions",
        "delivered",
        "missing",
        "duplicates",
        "closed_streams",
        "maps_ok",
    ):
        assert f"{key}={row[key]}" in output
