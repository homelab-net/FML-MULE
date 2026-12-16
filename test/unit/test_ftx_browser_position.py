"""Pure validation and pinned-source registration tests for browser check-in."""

from __future__ import annotations

import importlib.util
import json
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


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"text": ""},
        {"text": " "},
        {"text": "a" * 256},
        {"text": "é" * 128},
        {"text": "x\u0000"},
        {"text": "hello", "recipient": "other"},
        {"text": 1},
    ],
)
def test_group_chat_rejects_invalid_payload(payload: object) -> None:
    with pytest.raises(ValueError):
        position.chat_text(payload)


def test_group_chat_message_escapes_text_and_uses_fixed_room() -> None:
    message = position.chat_text({"text": "  a < b & c  "})
    assert message == "a < b & c"
    event = position.group_chat_xml(
        "server-uid", "browser-example", message, datetime(2026, 1, 1, tzinfo=UTC)
    )
    assert 'type="b-t-f"' in event
    assert 'chatroom="All Chat Rooms"' in event
    assert 'senderCallsign="browser-example"' in event
    assert 'uid0="server-uid"' in event
    assert "a &lt; b &amp; c" in event
    assert 'lat="0" lon="0"' in event
    assert "<dest" not in event


def test_group_keys_exclude_implicit_and_wildcard_groups() -> None:
    assert position.group_keys(
        ["Response", "Response", "Medical.East", "", "__ANON__", "any.*", "#"]
    ) == {"Response.OUT", "Medical.East.OUT"}


def _broadcast() -> str:
    return position.group_chat_xml(
        "synthetic-sender",
        "synthetic-label",
        "a < b & c",
        datetime(2026, 1, 1, tzinfo=UTC),
    )


def _envelope(cot: str, sender: str = "synthetic-sender") -> bytes:
    return json.dumps({"uid": sender, "cot": cot}).encode()


def test_receive_projects_only_plain_broadcast_message() -> None:
    cot = _broadcast()
    result = position.received_group_message(_envelope(cot))
    assert result is not None
    assert result["id"].startswith("GeoChat.synthetic-sender.")
    assert result["sender_uid"] == "synthetic-sender"
    assert result["text"] == "a < b & c"
    assert set(result) == {"id", "sender_uid", "text"}


@pytest.mark.parametrize(
    "before, after",
    [
        ('type="b-t-f"', 'type="a-f-G"'),
        ('id="All Chat Rooms"', 'id="private-room"'),
        ('uid1="All Chat Rooms"', 'uid1="other-participant"'),
        ('uid0="synthetic-sender"', 'uid0="other-participant"'),
        ('to="All Chat Rooms"', 'to="other-participant"'),
        ("</detail>", '<dest uid="other-participant"/></detail>'),
        ("</detail>", '<dest xmlns="urn:example" uid="other"/></detail>'),
        ("a &lt; b &amp; c", ""),
        ("a &lt; b &amp; c", "<nested>private</nested>"),
    ],
)
def test_receive_rejects_nonbroadcast_or_invalid_content(before: str, after: str) -> None:
    cot = _broadcast()
    assert before in cot
    changed = _envelope(cot.replace(before, after))
    assert position.received_group_message(changed) is None


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"null",
        b'{"uid":"sender","cot":null}',
        b'{"uid":"sender","cot":"<event"}',
        b'{"uid":"sender","cot":"<!DOCTYPE event><event/>"}',
        b"x" * 32769,
    ],
)
def test_receive_rejects_malformed_envelopes(body: bytes) -> None:
    assert position.received_group_message(body) is None


def test_receive_rejects_sender_mismatch() -> None:
    assert position.received_group_message(_envelope(_broadcast(), "other")) is None
