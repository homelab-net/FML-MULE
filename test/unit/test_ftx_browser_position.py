"""Pure validation and pinned-source registration tests for browser check-in."""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "os/ftx-2027-iec"


def _load(name: str, path: Path) -> object:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


position = _load("ftx_browser_position", ROOT / "ftx_browser_position.py")
patch = _load("patch_ots_position", ROOT / "patch-ots-position.py")


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {"latitude": 91, "longitude": 1, "accuracy": 10},
        {"latitude": 1, "longitude": -181, "accuracy": 10},
        {"latitude": 1, "longitude": 1, "accuracy": -1},
        {"latitude": True, "longitude": 1, "accuracy": 10},
        {"latitude": 1, "longitude": float("nan"), "accuracy": 10},
        {"latitude": 0, "longitude": 0, "accuracy": 10},
        {"latitude": 1, "longitude": 1, "accuracy": 10, "uid": "other"},
    ],
)
def test_invalid_position(payload: object) -> None:
    with pytest.raises(ValueError):
        position.position_values(payload)


def test_position_values_and_server_event() -> None:
    fix = position.position_values({"latitude": 1, "longitude": 2, "accuracy": 3})
    assert fix == (1.0, 2.0, 3.0)
    event = position.event_xml(
        "server-uid", "a&b", fix, datetime(2026, 1, 1, tzinfo=UTC)
    )
    assert 'uid="server-uid"' in event
    assert 'callsign="a&amp;b"' in event
    assert 'stale="2026-01-01T00:02:00.000Z"' in event
    assert 'lat="1.0"' in event
    assert 'lon="2.0"' in event


@pytest.mark.parametrize(
    "origin, allowed",
    [
        ("https://ots.ftx.lan", True),
        ("https://ots.ftx.lan:443", True),
        ("http://ots.ftx.lan", False),
        ("https://other.ftx.lan", False),
        ("https://ots.ftx.lan:8443", False),
        ("https://ots.ftx.lan/path", False),
        ("null", False),
        ("", False),
    ],
)
def test_origin(origin: str, allowed: bool) -> None:
    assert position.same_https_origin(origin, "ots.ftx.lan:443") is allowed


def test_patch_refuses_drift_and_is_idempotent() -> None:
    source = (
        'api_blueprint = Blueprint("api_blueprint", __name__)\n'
        "def get_blocking_rabbitmq_channel():\n    pass\n"
        "def get_settings():\n    pass\n"
    )
    result = patch.patch_source(source)
    compile(result, "synthetic-api.py", "exec")
    assert result.count("register_position_route(api_blueprint)") == 1
    assert patch.patch_source(result) == result
    with pytest.raises(ValueError):
        patch.patch_source("unrecognized API")
