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
    # Without it the server stores the person as a map marker too.
    assert f'platform="{position.PLATFORM}"' in event.split("<takv")[1]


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
    names = ["Response", "Response", "Medical.East", "", "__ANON__", "any.*", "#"]
    assert position.group_keys(names) == {"Response.OUT", "Medical.East.OUT"}


def test_access_is_directional_and_never_discloses_group_names() -> None:
    config = {
        "FTX_BROWSER_GROUP_CHAT_ENABLED": True,
        "FTX_BROWSER_HISTORY_ENABLED": True,
    }
    actions = position.browser_actions
    assert actions({}, ["A"], ["A"], True) == []
    # In no group, as everyone is unless the administrator makes groups.
    assert actions(config, [], [], True) == ["send", "receive", "history"]
    assert actions(config, ["A"], ["__ANON__"], True) == ["send"]
    assert actions(config, ["*"], ["A"], False) == ["receive"]
    assert actions(config, ["A"], ["A"], True) == ["send", "receive", "history"]
    assert actions(config, ["A", "*"], ["__ANON__"], True) == []
    assert actions({"FTX_BROWSER_POSITION_ENABLED": True}, [], [], False) == [
        "check-in"
    ]
    assert actions({"FTX_BROWSER_POSITION_ENABLED": "false"}, [], [], False) == []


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
    assert set(result) == {"id", "sender_uid", "text", "time"}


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
def test_receive_rejects_nonbroadcast_content(before: str, after: str) -> None:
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


def test_direct_chat_codec_has_one_recipient_and_no_broadcast() -> None:
    recipient = ("target-uid", "Target")
    cot = position.group_chat_xml(
        "synthetic-sender",
        "Sender",
        "a < b & c",
        datetime(2026, 1, 1, tzinfo=UTC),
        recipient,
    )
    assert '<dest uid="target-uid"' in cot
    assert position.received_group_message(_envelope(cot)) is None
    result = position.received_group_message(_envelope(cot), recipient)
    assert result is not None
    assert result["text"] == "a < b & c"
    other = ("other-uid", "Other")
    assert position.received_group_message(_envelope(cot), other) is None
    callsign_cot = cot.replace('dest uid="target-uid"', 'dest callsign="Target"')
    assert position.received_group_message(_envelope(callsign_cot), recipient)
    double = cot.replace("</detail>", '<dest uid="other"/></detail>')
    assert position.received_group_message(_envelope(double), recipient) is None
    mission = cot.replace('dest uid="target-uid"', 'dest mission="secret"')
    assert position.received_group_message(_envelope(mission), recipient) is None
    broadcast = _broadcast()
    assert position.received_group_message(_envelope(broadcast), recipient) is None


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"recipient_uid": "", "text": "test"},
        {"recipient_uid": "*", "text": "test"},
        {"recipient_uid": "#", "text": "test"},
        {"recipient_uid": "All Chat Rooms", "text": "test"},
        {"recipient_uid": "__ANON__", "text": "test"},
        {"recipient_uid": "x" * 129, "text": "test"},
        {"recipient_uid": "test", "text": "test", "sender": "forged"},
    ],
)
def test_direct_payload_rejects_ambiguous_recipient(payload: object) -> None:
    with pytest.raises(ValueError):
        position.chat_recipient(payload)


def test_direct_payload_accepts_only_uid_and_text() -> None:
    assert position.chat_recipient({"recipient_uid": "target", "text": " hi "}) == (
        "target",
        "hi",
    )


def test_send_rate_limit_shared_between_messages() -> None:
    attempts: dict[int, float] = {}
    assert position.allow_chat_send(attempts, 1, 0)
    assert not position.allow_chat_send(attempts, 1, 1)
    assert position.allow_chat_send(attempts, 2, 1)
    assert position.allow_chat_send(attempts, 1, 2)
    assert attempts == {1: 2, 2: 1}
    assert position.allow_chat_send(attempts, 3, 4)
    assert attempts == {3: 4}


def test_send_rate_limit_is_bounded() -> None:
    attempts = dict.fromkeys(range(position.CHAT_RATE_CAPACITY), 0.0)
    assert not position.allow_chat_send(attempts, 2000, 1)
    assert position.allow_chat_send(attempts, 2000, 2)
    assert attempts == {2000: 2}


def test_geochat_optional_point_model() -> None:
    source = (
        'point_id: Mapped[int] = mapped_column(Integer, ForeignKey("points.id"))\n'
        '"point": self.point.to_json() or None,\n'
    )
    result = patch.patch_geochat(source)
    assert "Mapped[int | None]" in result
    assert "nullable=True" in result
    assert "if self.point is not None else None" in result
    assert patch.patch_geochat(result) == result
    with pytest.raises(ValueError):
        patch.patch_geochat("unexpected model")


def test_geochat_migration_has_guarded_downgrade() -> None:
    source = patch.migration_source("123456789abc")
    compile(source, "migration.py", "exec")
    assert 'down_revision = "123456789abc"' in source
    assert "nullable=True" in source
    assert "nullable=False" in source
    assert "LOCK TABLE geochat IN ACCESS EXCLUSIVE MODE" in source
    assert "WHERE point_id IS NULL" in source
    assert source.index("WHERE point_id IS NULL") < source.index("nullable=False")
    with pytest.raises(ValueError):
        patch.migration_source("unexpected")


def test_history_grant_requires_original_audience_and_current_access() -> None:
    grant = {
        "sender": "sender-key",
        "kind": "group",
        "audience": [{"account": "receiver", "groups": ["g"], "target": None}],
    }
    allows = position.history_grant_allows
    assert allows(grant, "receiver", "sender-key", {"g"}, {"g"}, "browser")
    assert not allows(grant, "new-member", "sender-key", {"g"}, {"g"}, "browser")
    assert not allows(grant, "receiver", "new-sender", {"g"}, {"g"}, "browser")
    assert not allows(grant, "receiver", "sender-key", set(), {"g"}, "browser")
    assert not allows(grant, "receiver", "sender-key", {"g"}, set(), "browser")
    assert not allows(grant, "receiver", "sender-key", {"new"}, {"new"}, "browser")
    assert not allows(None, "receiver", "sender-key", {"g"}, {"g"}, "browser")
    grant["kind"] = "direct"
    grant["audience"][0]["target"] = "target"
    assert allows(grant, "receiver", "sender-key", {"g"}, {"g"}, "target")
    assert not allows(grant, "receiver", "sender-key", {"g"}, {"g"}, "other")


def test_history_model_metadata_not_serialized() -> None:
    source = (
        "from sqlalchemy import DateTime, ForeignKey, Integer, String\n"
        '    cot_id: Mapped[int] = mapped_column(Integer, ForeignKey("cot.id"))\n'
    )
    result = patch.patch_audience_model(source)
    assert "JSON(none_as_null=True)" in result
    assert patch.patch_audience_model(result) == result
    compile(patch.AUDIENCE_MIGRATION, "audience-migration.py", "exec")
    with pytest.raises(ValueError):
        patch.patch_audience_model("unexpected")


def test_parser_history_capture_is_scoped_and_drift_checked() -> None:
    source = (
        "class CoTController:\n"
        "    def route_cot(self, event, uid: str, user_id: int):\n"
        + "        self.rabbit_channel.basic_publish(exchange='groups')\n"
        * 5
        + "    def on_message(self):\n"
        '                self.route_cot(event, uid, body.get("user_id"))\n'
    )
    result = patch.patch_parser(source)
    compile(result, "synthetic-parser.py", "exec")
    assert result.count("self.rabbit_channel.basic_publish(") == 1
    assert result.count("publish(exchange='groups')") == 5
    assert patch.patch_parser(result) == result
    with pytest.raises(ValueError):
        patch.patch_parser(source.replace("basic_publish", "unexpected", 1))


def test_history_grant_rejects_malformed_metadata() -> None:
    allows = position.history_grant_allows
    for grant in (
        {"sender": "s", "kind": [], "audience": []},
        {
            "sender": "s",
            "kind": "group",
            "audience": [{"account": "r", "groups": [{}]}],
        },
        {"sender": "s", "kind": "group", "audience": "r"},
    ):
        assert not allows(grant, "r", "s", {"g"}, {"g"}, "b")


def test_recheck_each_contributing_sender_before_releasing_history() -> None:
    groups = frozenset({"original", "other"})
    observed = {
        ("first", "first-account", groups),
        ("second", "second-account", groups),
    }
    current = {uid: (key, member) for uid, key, member in observed}
    assert position.history_senders_current(observed, current.get)
    for replaced in (
        None,
        ("second-account", frozenset({"other"})),
        ("new-account", groups),
    ):
        current["second"] = replaced
        assert not position.history_senders_current(observed, current.get)


def test_a_stored_position_reads_like_a_live_one() -> None:
    row = {
        "device_uid": "ANDROID-1",
        "latitude": 38.86,
        "longitude": -104.8,
        "ce": 5.0,
        "course": None,
        "speed": None,
        "timestamp": datetime(2026, 12, 27, 18, 40, 31, 769926),
    }
    fix = position.last_position(row)
    assert fix["timestamp"] == "2026-12-27T18:40:31.769926Z"
    assert (fix["device_uid"], fix["latitude"]) == ("ANDROID-1", 38.86)
    assert set(fix) == set(row)


def test_people_in_no_group_share_one_route_and_groups_stay_apart() -> None:
    assert position.routes([]) == {"__ANON__.OUT"}
    assert position.routes(["A"]) == {"A.OUT"}
    assert not position.routes([]) & position.routes(["A"])
    # An unusable group name never falls back to everyone.
    assert position.routes(["any.*"]) == set()


def test_only_the_gateway_may_speak_for_someone_else() -> None:
    envelope = json.dumps({"uid": "gateway", "cot": _broadcast()}).encode()
    assert position.envelope_uid(envelope) == "gateway"
    assert position.received_group_message(envelope) is None
    message = position.received_group_message(envelope, relayed=True)
    assert message is not None
    assert message["sender_uid"] == "synthetic-sender"


@pytest.mark.parametrize("body", [b"", b"[]", b"{", b'{"uid": 3}'])
def test_envelope_uid_of_nonsense_is_nobody(body: bytes) -> None:
    assert position.envelope_uid(body) == ""


def test_someone_whose_groups_are_all_off_does_not_hear_everyone() -> None:
    names = position.active_names
    assert names([], receiving=True) == []
    assert names([("A", True), ("B", False)], receiving=True) == ["A"]
    assert position.routes(names([("A", False)], receiving=True)) == set()
    assert position.routes(names([("A", False)], receiving=False)) == {"__ANON__.OUT"}


def test_everyones_chat_is_history_for_everyone_but_never_a_private_one() -> None:
    everyone = {"account": position.ANY_ACCOUNT, "groups": ["__ANON__"], "target": None}
    grant = {"kind": "group", "sender": "s", "audience": [everyone]}
    allows = position.history_grant_allows
    assert allows(grant, "anyone", "s", {"__ANON__"}, {"__ANON__"}, "browser")
    assert not allows(grant, "in-a-group", "s", {"g"}, {"__ANON__"}, "browser")
    private = grant | {"kind": "direct", "audience": [everyone | {"target": "browser"}]}
    assert not allows(private, "anyone", "s", {"__ANON__"}, {"__ANON__"}, "browser")


@pytest.mark.parametrize(
    ("platform", "connected", "last", "shown"),
    [
        ("iTAK", True, "18:05", "BRAVO"),
        ("FML-LORA-GW", True, "18:05", "BRAVO (by LoRa)"),
        ("iTAK", False, "18:05", "BRAVO (away, last here 18:05)"),
        ("FML-LORA-GW", False, None, "BRAVO (away)"),
        ("FML Browser", False, None, "BRAVO"),
    ],
)
def test_the_list_says_how_to_reach_someone(
    platform: str, connected: bool, last: str | None, shown: str
) -> None:
    assert position.contact_label("BRAVO", platform, connected, last) == shown
