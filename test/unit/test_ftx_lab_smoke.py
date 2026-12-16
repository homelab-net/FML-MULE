"""Regression checks for the FTX smoke test's own failure reporting."""

from __future__ import annotations

import importlib.util
import ssl
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "lab_smoke", ROOT / "test" / "ftx-2027-iec" / "lab_smoke.py"
)
assert _spec is not None and _spec.loader is not None
smoke = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(smoke)


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, b"You have an account", True),
        (200, b"Try again", False),
        (403, b"You have an account", False),
    ],
)
def test_join_always_records_result(
    monkeypatch: pytest.MonkeyPatch, status: int, body: bytes, expected: bool
) -> None:
    response = MagicMock()
    response.status = status
    response.read.return_value = body
    opener = MagicMock()
    opener.open.return_value.__enter__.return_value = response
    monkeypatch.setattr(smoke, "server_context", ssl.create_default_context)
    monkeypatch.setattr(smoke.urllib.request, "build_opener", lambda *_: opener)

    results = smoke.Results()
    assert smoke.check_join("example.invalid", b"", results) is expected
    assert len(results.rows) == 1
    assert results.rows[0]["ok"] is expected
    assert results.ok is expected


def test_join_connection_error_records_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    opener = MagicMock()
    opener.open.side_effect = urllib.error.URLError("offline")
    monkeypatch.setattr(smoke, "server_context", ssl.create_default_context)
    monkeypatch.setattr(smoke.urllib.request, "build_opener", lambda *_: opener)

    results = smoke.Results()
    assert not smoke.check_join("example.invalid", b"", results)
    assert len(results.rows) == 1
    assert not results.ok


def test_missing_maps_fail_instead_of_skipping(tmp_path: Path) -> None:
    (tmp_path / "not-a-map.txt").touch()
    results = smoke.Results()
    assert smoke.required_maps(tmp_path, results) == []
    assert not results.ok


def test_staged_maps_are_returned_for_content_checks(tmp_path: Path) -> None:
    maps = [tmp_path / "a.mbtiles", tmp_path / "b.mbtiles"]
    for path in reversed(maps):
        path.touch()
    results = smoke.Results()
    assert smoke.required_maps(tmp_path, results) == maps
    assert results.ok


def test_empty_result_cannot_pass() -> None:
    assert not smoke.Results().ok
