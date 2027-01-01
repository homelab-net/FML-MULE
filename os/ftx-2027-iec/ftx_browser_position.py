"""Experimental opt-in browser check-in using the existing OTS account and EUD."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4
from xml.etree.ElementTree import Element, ParseError, SubElement, fromstring, tostring

PLATFORM = "FML Browser"
#: OpenTAKServer 1.8.4 puts people who are in no group in this one (cot_parser.py:
#: "Default to the __ANON__ group if the user doesn't belong to any IN groups"), so
#: they all hear each other. The browser map does the same (B-67).
NO_GROUP = "__ANON__"
NO_GROUP_ROUTE = NO_GROUP + ".OUT"
#: In a history grant: any account that is in no group.
ANY_ACCOUNT = "*"
#: The LoRa gateway's sessions (fml-lora-gw.py, GW_PLATFORM). It speaks for people
#: who have only a radio, so its messages carry another person's UID.
GATEWAY = "FML-LORA-GW"
#: How the gateway's own UID starts (GW_UID in the node's gateway settings).
GATEWAY_UID = "fml-ftx-gw-"
MIN_INTERVAL = 30
CHAT_INTERVAL = 2
CHAT_RATE_CAPACITY = 1024
#: How many of the newest position rows are searched for each person's latest.
#: The table has no index by device and only grows (108,000 rows after six days on
#: a bench node, 2026-12-27), so a search without a limit would slow with age.
RECENT_POSITIONS = 20000
#: The setup page's "TAK-style map" switch (B-111), written by ftx_setup.write_tak_map
#: and copied to a replacement host (ftx_replica.py). Only the browser map reads it.
TAK_MAP_FILE = "tak-map.json"
TAK_MAP = Path("/etc/fml-ftx") / TAK_MAP_FILE


def tak_map_on(path: Path = TAK_MAP) -> bool:
    """Say whether the administrator turned the TAK-style map on. Unset is off."""
    try:
        return json.loads(path.read_text("utf-8")) == {"on": True}
    except (OSError, ValueError):
        return False


def own_callsign(username: str, identity: tuple[str, str] | None) -> str:
    """Return the name everyone else sees for this browser.

    Its own device's name once it has one, else the name it is given then.
    """
    return identity[1] if identity else username + " (web)"


def access_reply(actions: list[str], tak_map: bool, callsign: str) -> dict[str, object]:
    """Return the access answer. The own name goes only with the TAK-style map."""
    reply: dict[str, object] = {"actions": actions, "tak_map": tak_map}
    if tak_map:
        reply["callsign"] = callsign
    return reply


def contact_label(
    callsign: str, platform: str | None, connected: bool, last: str | None
) -> str:
    """Return a name as the list shows it: how to reach the person, or since when not.

    Only for reading: the browser sends to the UID.
    """
    if platform == PLATFORM:
        return callsign  # its name says "(web)", and its status is never kept
    if connected:
        return f"{callsign} (by LoRa)" if platform == GATEWAY else callsign
    return f"{callsign} (away, last here {last})" if last else f"{callsign} (away)"


def position_values(payload: object) -> tuple[float, float, float]:
    """Validate a position fix without accepting identity or routing fields."""
    if not isinstance(payload, dict) or set(payload) != {
        "latitude",
        "longitude",
        "accuracy",
    }:
        raise ValueError("invalid position fields")
    values = []
    for name in ("latitude", "longitude", "accuracy"):
        value = payload[name]
        if isinstance(value, bool) or not isinstance(value, (float, int)):
            raise ValueError("invalid position value")
        if not math.isfinite(value):
            raise ValueError("invalid position value")
        values.append(float(value))
    lat, lon, accuracy = values
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise ValueError("invalid coordinates")
    if (lat, lon) == (0, 0) or not 0 <= accuracy <= 100000:
        raise ValueError("invalid position or accuracy")
    return lat, lon, accuracy


def same_https_origin(origin: str, host: str) -> bool:
    """Match the HTTPS origin forwarded by the existing nginx listener."""
    try:
        actual = urlsplit(origin)
        expected = urlsplit("https://" + host)
        return (
            actual.scheme == "https"
            and actual.hostname is not None
            and actual.hostname == expected.hostname
            and (actual.port or 443) == (expected.port or 443)
            and not actual.username
            and not actual.password
            and not actual.path
            and not actual.query
            and not actual.fragment
        )
    except ValueError:
        return False


def event_xml(
    uid: str, callsign: str, fix: tuple[float, float, float], now: datetime
) -> str:
    """Construct an event from server-controlled identity and time."""
    lat, lon, accuracy = fix
    start = now.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    stale = (
        (now + timedelta(seconds=120))
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
    event = Element(
        "event",
        {
            "version": "2.0",
            "uid": uid,
            "type": "a-f-G",
            "how": "m-g",
            "time": start,
            "start": start,
            "stale": stale,
        },
    )
    SubElement(
        event,
        "point",
        lat=str(lat),
        lon=str(lon),
        hae="9999999.0",
        ce=str(accuracy),
        le="9999999.0",
    )
    detail = SubElement(event, "detail")
    SubElement(detail, "contact", callsign=callsign)
    # Without <takv>, OpenTAKServer 1.8.4 (cot_parser.py, parse_marker) also stores
    # a person as a map marker, and every map draws them twice.
    SubElement(
        detail, "takv", device="Browser", platform=PLATFORM, os="Browser", version="1"
    )
    SubElement(detail, "precisionlocation", geolocationsrc="Browser")
    return tostring(event, encoding="unicode")


def chat_text(payload: object) -> str:
    """Validate a bounded plain-text message without accepting a recipient."""
    if not isinstance(payload, dict) or set(payload) != {"text"}:
        raise ValueError("invalid message fields")
    value = payload["text"]
    if not isinstance(value, str):
        raise ValueError("invalid message")
    value = value.strip()
    if not value or len(value.encode("utf-8")) > 255:
        raise ValueError("invalid message length")
    if any(ord(char) < 32 and char != "\n" for char in value):
        raise ValueError("invalid message character")
    return value


def group_chat_xml(
    uid: str,
    callsign: str,
    message: str,
    now: datetime,
    recipient: tuple[str, str] | None = None,
    point: tuple[str, str] | None = None,
) -> str:
    """Encode a server-authored broadcast or direct GeoChat.

    Without a location unless point (latitude, longitude) is given: a TAK app makes
    the sender a contact at this point, and iTAK moves the map there when it is
    opened (BB-138).
    """
    room, room_label = recipient or ("All Chat Rooms", "All Chat Rooms")
    message_id = str(uuid4())
    timestamp = now.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    stale = (
        (now + timedelta(hours=1))
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
    event = Element(
        "event",
        {
            "version": "2.0",
            "uid": f"GeoChat.{uid}.{room}.{message_id}",
            "type": "b-t-f",
            "how": "h-g-i-g-o",
            "time": timestamp,
            "start": timestamp,
            "stale": stale,
        },
    )
    lat, lon = point or ("0", "0")
    SubElement(event, "point", lat=lat, lon=lon, hae="0", ce="9999999", le="9999999")
    detail = SubElement(event, "detail")
    chat = SubElement(
        detail,
        "__chat",
        parent="RootContactGroup",
        groupOwner="false",
        messageId=message_id,
        chatroom=room_label,
        id=room,
        senderCallsign=callsign,
    )
    SubElement(chat, "chatgrp", uid0=uid, uid1=room, id=room)
    SubElement(detail, "link", uid=uid, type="a-f-G", relation="p-p")
    remarks = SubElement(
        detail, "remarks", source=f"BAO.F.ATAK.{uid}", to=room, time=timestamp
    )
    remarks.text = message
    if recipient is not None:
        SubElement(detail, "dest", uid=room)
    return tostring(event, encoding="unicode")


def allow_chat_send(attempts: dict[int, float], account: int, now: float) -> bool:
    """Bound process-local send attempts; expire old entries before admission."""
    for key in list(attempts):
        if now - attempts[key] >= CHAT_INTERVAL:
            del attempts[key]
    if account in attempts or len(attempts) >= CHAT_RATE_CAPACITY:
        return False
    attempts[account] = now
    return True


def group_keys(names: list[str]) -> set[str]:
    """Use exact, explicit group names, never anonymous or wildcard bindings."""
    return {
        name + ".OUT"
        for name in names
        if valid_route_key(name) and len(name.encode("utf-8")) <= 251
    }


def routes(names: list[str]) -> set[str]:
    """Return where someone in these groups hears chat; in none, with everyone."""
    return group_keys(names) if names else {NO_GROUP_ROUTE}


def active_names(rows: list[tuple[str, bool]], *, receiving: bool) -> list[str]:
    """Return the enabled groups among (name, enabled) memberships.

    Someone whose every group is switched off sends to everyone but hears nobody, as
    in OpenTAKServer 1.8.4: cot_parser.py looks for enabled groups, EudHandler.py for
    any. NO_GROUP by name is never a route (group_keys), so it stands for "nobody".
    """
    names = [name for name, enabled in rows if enabled]
    return [NO_GROUP] if receiving and rows and not names else names


def can_send(names: list[str]) -> bool:
    """Use the same explicit send groups for discovery and publication."""
    return len(group_keys(names)) == len(set(names))


def browser_actions(
    config: Mapping[str, object],
    send: list[str],
    receive: list[str],
    history_ready: bool,
) -> list[str]:
    """Project permissions for an already authenticated ordinary participant."""
    actions = []
    if config.get("FTX_BROWSER_POSITION_ENABLED") is True:
        actions.append("check-in")
    if config.get("FTX_BROWSER_GROUP_CHAT_ENABLED") is True:
        if can_send(send):
            actions.append("send")
        if routes(receive):
            actions.append("receive")
            if config.get("FTX_BROWSER_HISTORY_ENABLED") is True and history_ready:
                actions.append("history")
    return actions


def valid_route_key(value: str) -> bool:
    """Reject ambiguous AMQP route keys and reserved room names."""
    return bool(
        value
        and len(value.encode("utf-8")) <= 255
        and value not in {"All Chat Rooms", "__ANON__"}
        and all(ord(char) >= 32 and char not in "*#" for char in value)
    )


def chat_recipient(payload: object) -> tuple[str, str]:
    """Accept only a selected device UID and text, not arbitrary routing data."""
    if not isinstance(payload, dict) or set(payload) != {"recipient_uid", "text"}:
        raise ValueError("invalid direct message fields")
    uid = payload["recipient_uid"]
    if not isinstance(uid, str) or not valid_route_key(uid) or len(uid) > 128:
        raise ValueError("invalid recipient")
    return uid, chat_text({"text": payload["text"]})


def envelope_uid(body: bytes) -> str:
    """Return whose connection a message came in on, or nothing."""
    try:
        envelope = json.loads(body)
    except ValueError:
        return ""
    uid = envelope.get("uid") if isinstance(envelope, dict) else None
    return uid if isinstance(uid, str) else ""


def received_group_message(
    body: bytes, recipient: tuple[str, str] | None = None, *, relayed: bool = False
) -> dict[str, str] | None:
    """Project broadcast or explicitly addressed native chat, never raw CoT.

    relayed: the sender is the LoRa gateway, which speaks for other people.
    """
    if len(body) > 32768:
        return None
    try:
        envelope = json.loads(body)
        if not isinstance(envelope, dict):
            return None
        cot = envelope.get("cot")
        sender = envelope.get("uid")
        if not isinstance(cot, str) or not isinstance(sender, str):
            return None
        # Bound input and refuse DTDs, entities and other markup declarations.
        if len(cot) > 16384 or "<!" in cot:
            return None
        event = fromstring(cot)  # noqa: S314 (bounded; declarations refused above)
        if (
            event.tag != "event"
            or event.get("type") != "b-t-f"
            or any("}" in node.tag or ":" in node.tag for node in event.iter())
        ):
            return None
        chat = event.find("./detail/__chat")
        group = event.find("./detail/__chat/chatgrp")
        remarks = event.find("./detail/remarks")
        if chat is None or group is None or remarks is None:
            return None
        paths = (
            "./detail",
            "./detail/__chat",
            "./detail/__chat/chatgrp",
            "./detail/remarks",
        )
        if any(len(event.findall(path)) != 1 for path in paths):
            return None
        if relayed:
            sender = group.get("uid0") or ""
        if group.get("uid0") != sender or not sender or len(sender) > 255:
            return None
        destinations = event.findall(".//dest")
        if recipient is None:
            if (
                destinations
                or chat.get("id") != "All Chat Rooms"
                or chat.get("chatroom") != "All Chat Rooms"
                or group.get("uid1") != "All Chat Rooms"
                or remarks.get("to") not in (None, "All Chat Rooms")
            ):
                return None
        else:
            recipient_uid, recipient_label = recipient
            if len(destinations) != 1:
                return None
            dest = destinations[0]
            if (
                not dest.attrib
                or not set(dest.attrib) <= {"uid", "callsign"}
                or ("uid" in dest.attrib and dest.get("uid") != recipient_uid)
                or (
                    "callsign" in dest.attrib
                    and dest.get("callsign") != recipient_label
                )
                or chat.get("id") not in {recipient_uid, recipient_label}
                or chat.get("chatroom") not in {recipient_uid, recipient_label}
                or group.get("uid1") not in {recipient_uid, recipient_label}
                or remarks.get("to") not in (None, recipient_uid, recipient_label)
            ):
                return None
        uid = event.get("uid", "")
        if not uid or len(uid) > 255 or len(remarks):
            return None
        return {
            "id": uid,
            "sender_uid": sender,
            "text": chat_text({"text": remarks.text}),
            "time": event.get("time", "")[:32],
        }
    except (ParseError, ValueError, UnicodeError, RecursionError):
        return None


HISTORY_LIMIT = 128


def history_account_key(user: object, *, gateway: bool = False) -> str | None:
    """Bind a grant to an active ordinary account, not a reusable username.

    gateway: also the LoRa gateway's account, as a sender.
    """
    if (
        user is None
        or not user.active
        or not user.has_role("user")
        or user.has_role("administrator")
        or not user.fs_uniquifier
        or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", user.username or "")
        or (user.username.lower().startswith("gw_") and not gateway)
    ):
        return None
    return hashlib.sha256(user.fs_uniquifier.encode()).hexdigest()


def history_group_key(group: object) -> str:
    """Bind a grant to a group incarnation rather than a reusable label."""
    identity = json.dumps([group.id, group.name, group.created.isoformat()])
    return hashlib.sha256(identity.encode()).hexdigest()


def history_senders_current(
    observed: set[tuple[str, str, frozenset[str]]],
    current: Callable[[str], tuple[str, frozenset[str]] | None],
) -> bool:
    """Withhold the whole response if any included sender changed mid-read."""
    return all(current(uid) == (account, groups) for uid, account, groups in observed)


def history_groups(user_id: int, direction: str) -> dict[str, str]:
    """Return bounded explicit enabled native group memberships, else NO_GROUP."""
    from opentakserver.extensions import db
    from opentakserver.models.Group import Group
    from opentakserver.models.GroupUser import GroupUser
    from sqlalchemy import select

    query = (
        select(Group, GroupUser.enabled)
        .join(GroupUser, GroupUser.group_id == Group.id)
        .where(GroupUser.user_id == user_id, GroupUser.direction == direction)
        .limit(HISTORY_LIMIT + 1)
    )
    rows = db.session.execute(query).all()
    if len(rows) > HISTORY_LIMIT:
        return {}
    names = active_names(
        [(group.name, bool(enabled)) for group, enabled in rows],
        receiving=direction == Group.OUT,
    )
    if not names:
        return {NO_GROUP_ROUTE: NO_GROUP}
    return {
        group.name + ".OUT": history_group_key(group)
        for group, enabled in rows
        if enabled and group.name + ".OUT" in group_keys([group.name])
    }


def capture_history_route(
    exchange: str, routing_key: str, body: str, uid: str, user_id: int
) -> dict | None:
    """Snapshot eligible accounts before an actual native publish; fail closed."""
    from opentakserver.extensions import db
    from opentakserver.models.EUD import EUD
    from opentakserver.models.Group import Group
    from opentakserver.models.GroupUser import GroupUser
    from opentakserver.models.user import User
    from sqlalchemy import or_, select

    if exchange not in {"groups", "dms"} or not uid or not user_id:
        return None
    sender = db.session.execute(
        select(EUD).where(EUD.uid == uid, EUD.user_id == user_id)
    ).scalar_one_or_none()
    relayed = bool(sender and sender.platform == GATEWAY)
    sender_key = history_account_key(sender.user, gateway=relayed) if sender else None
    if not sender_key:
        return None
    send_groups = history_groups(user_id, Group.IN)
    if not send_groups:
        return None
    audience = []
    if exchange == "groups":
        message = received_group_message(body.encode(), relayed=relayed)
        group_key = send_groups.get(routing_key)
        if message is None or group_key is None:
            return None
        if group_key == NO_GROUP:
            audience.append(
                {"account": ANY_ACCOUNT, "groups": [NO_GROUP], "target": None}
            )
        query = (
            select(User, Group)
            .select_from(User)
            .join(GroupUser, GroupUser.user_id == User.id)
            .join(Group, Group.id == GroupUser.group_id)
            .where(
                Group.name == routing_key[:-4],
                GroupUser.direction == Group.OUT,
                GroupUser.enabled.is_(True),
                User.active.is_(True),
            )
            .limit(HISTORY_LIMIT + 1)
        )
        rows = db.session.execute(query).all()
        if len(rows) > HISTORY_LIMIT:
            return None
        for account, group in rows:
            key = history_account_key(account)
            if key and history_group_key(group) == group_key:
                audience.append({"account": key, "groups": [group_key], "target": None})
    else:
        if not valid_route_key(routing_key):
            return None
        targets = (
            db.session.execute(
                select(EUD)
                .where(or_(EUD.uid == routing_key, EUD.callsign == routing_key))
                .limit(2)
            )
            .scalars()
            .all()
        )
        if len(targets) != 1:
            return None
        target = targets[0]
        if not target.callsign or not target.user_id or target.user_id == user_id:
            return None
        message = received_group_message(body.encode(), (target.uid, target.callsign))
        key = history_account_key(target.user)
        receive_groups = history_groups(target.user_id, Group.OUT)
        common = sorted(set(send_groups.values()) & set(receive_groups.values()))
        if message is None or key is None or not common:
            return None
        audience.append({"account": key, "groups": common, "target": target.uid})
    if (message["sender_uid"] != uid and not relayed) or not audience:
        return None
    return {
        "id": message["id"],
        "sender_uid": message["sender_uid"],
        "sender": sender_key,
        "kind": "group" if exchange == "groups" else "direct",
        "audience": audience,
    }


def persist_history_route(cot_id: int, grant: dict) -> None:
    """Attach a grant to this exact native GeoChat row after publish returns."""
    from opentakserver.extensions import db
    from opentakserver.models.GeoChat import GeoChat
    from sqlalchemy import select

    try:
        row = db.session.execute(
            select(GeoChat)
            .where(
                GeoChat.uid == grant["id"],
                GeoChat.sender_uid == grant["sender_uid"],
                GeoChat.cot_id == cot_id,
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is None:
            return
        existing = row.ftx_audience or []
        if not isinstance(existing, list) or len(existing) >= HISTORY_LIMIT:
            return
        row.ftx_audience = [*existing, grant]
        db.session.commit()
    finally:
        db.session.rollback()


def history_grant_allows(
    grant: object,
    account_key: str,
    sender_key: str,
    receive_groups: set[str],
    send_groups: set[str],
    browser_uid: str,
) -> bool:
    """Require routing-time eligibility and matching current access."""
    if not sender_key or not account_key:
        return False
    if not isinstance(grant, dict) or grant.get("sender") != sender_key:
        return False
    kind = grant.get("kind")
    audience = grant.get("audience")
    if kind not in ("group", "direct") or not isinstance(audience, list):
        return False
    if len(audience) > HISTORY_LIMIT:
        return False
    for entry in audience:
        if not isinstance(entry, dict) or entry.get("account") not in (
            {account_key, ANY_ACCOUNT} if kind == "group" else {account_key}
        ):
            continue
        groups = entry.get("groups")
        if (
            not isinstance(groups, list)
            or len(groups) > HISTORY_LIMIT
            or not all(isinstance(key, str) for key in groups)
        ):
            continue
        if kind == "group" and entry.get("target") is not None:
            continue
        if kind == "direct" and entry.get("target") != browser_uid:
            continue
        if set(groups) & receive_groups & send_groups:
            return True
    return False


def last_position(row: Mapping[str, object]) -> dict[str, object]:
    """Return one stored position in the form the map's live events use."""
    stamp = row["timestamp"]
    return {
        "device_uid": row["device_uid"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "ce": row["ce"],
        "course": row["course"],
        "speed": row["speed"],
        # Stored without a zone, in UTC.
        "timestamp": stamp.replace(tzinfo=UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
    }


def register_position_route(blueprint: object) -> None:
    """Register before upstream registers its API blueprint."""
    import pika
    from flask import Response, current_app, jsonify, request, stream_with_context
    from flask_security import auth_required, current_user
    from opentakserver.blueprints.ots_api.api import get_blocking_rabbitmq_channel
    from opentakserver.extensions import db, socketio
    from opentakserver.models.EUD import EUD
    from opentakserver.models.GeoChat import GeoChat
    from opentakserver.models.Group import Group
    from opentakserver.models.GroupUser import GroupUser
    from opentakserver.models.Point import Point
    from opentakserver.models.user import User
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    attempts: dict[int, float] = {}
    attempts_lock = Lock()

    def membership_names(user_id: int, direction: str) -> list[str]:
        query = (
            select(Group.name, GroupUser.enabled)
            .join(GroupUser, GroupUser.group_id == Group.id)
            .where(GroupUser.user_id == user_id, GroupUser.direction == direction)
        )
        return active_names(
            [(name, bool(enabled)) for name, enabled in db.session.execute(query)],
            receiving=direction == Group.OUT,
        )

    def active_participant(user_id: int) -> bool:
        user = db.session.execute(
            select(User)
            .where(User.id == user_id)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        return bool(
            user
            and user.active
            and user.has_role("user")
            and not user.has_role("administrator")
            and re.fullmatch(r"[A-Za-z0-9_]{1,64}", user.username or "")
            and not user.username.lower().startswith("gw_")
        )

    def browser_identity(user_id: int) -> tuple[str, str] | None:
        matches = (
            db.session.execute(
                select(EUD).where(EUD.user_id == user_id, EUD.platform == PLATFORM)
            )
            .scalars()
            .all()
        )
        if len(matches) != 1:
            return None
        eud = matches[0]
        if not eud.uid.startswith("fml-web-") or not eud.callsign:
            return None
        if not valid_route_key(eud.uid) or not valid_route_key(eud.callsign):
            return None
        if not unique_aliases(eud.uid, eud.callsign):
            return None
        return eud.uid, eud.callsign

    def receive_state(user_id: int) -> tuple[set[str], tuple[str, str] | None]:
        try:
            if current_app.config.get(
                "FTX_BROWSER_GROUP_CHAT_ENABLED"
            ) is not True or not active_participant(user_id):
                return set(), None
            return (
                routes(membership_names(user_id, Group.OUT)),
                browser_identity(user_id),
            )
        finally:
            db.session.remove()

    def direct_allowed(sender_id: int, recipient_id: int) -> bool:
        if sender_id == recipient_id or not active_participant(recipient_id):
            return False
        return bool(
            routes(membership_names(sender_id, Group.IN))
            & routes(membership_names(recipient_id, Group.OUT))
        )

    def unique_aliases(uid: str, callsign: str) -> bool:
        collision = db.session.execute(
            select(EUD.uid)
            .where(
                EUD.uid != uid,
                (EUD.callsign == uid) | (EUD.uid == callsign),
            )
            .limit(1)
        ).first()
        return collision is None

    def resolve_contact(uid: str, sender_id: int) -> tuple[str, str] | None:
        target = db.session.execute(
            select(EUD).where(EUD.uid == uid)
        ).scalar_one_or_none()
        if (
            target is None
            or target.user_id is None
            or not target.callsign
            or not valid_route_key(target.uid)
            or not valid_route_key(target.callsign)
            or len(target.uid) > 128
            or not direct_allowed(sender_id, target.user_id)
        ):
            return None
        # Native OTS binds both UID and callsign. Refuse ambiguous aliases.
        if not unique_aliases(target.uid, target.callsign):
            return None
        return target.uid, target.callsign

    @blueprint.route("/api/ftx/browser/last-positions", methods=["GET"])
    @auth_required()
    def browser_last_positions() -> tuple[Response, int]:
        """Return each device's latest position, which map_state leaves out.

        OpenTAKServer 1.8.4 sends ``last_point: None`` for every device (EUD.py,
        to_json), so a map just opened showed nobody until each phone reported
        again. Anyone signed in already sees these positions live.
        """
        newest = (
            select(
                Point.id,
                Point.device_uid,
                Point.latitude,
                Point.longitude,
                Point.ce,
                Point.course,
                Point.speed,
                Point.timestamp,
            )
            .order_by(Point.id.desc())
            .limit(RECENT_POSITIONS)
            .subquery()
        )
        rows = db.session.execute(
            select(newest)
            .where(
                newest.c.device_uid.is_not(None),
                # A phone with no fix reports 0, 0.
                (newest.c.latitude != 0) | (newest.c.longitude != 0),
            )
            .distinct(newest.c.device_uid)
            .order_by(newest.c.device_uid, newest.c.id.desc())
        ).mappings()
        response = jsonify({"positions": [last_position(row) for row in rows]})
        response.headers["Cache-Control"] = "no-store"
        return response, 200

    @blueprint.route("/api/ftx/browser/who", methods=["GET"])
    @auth_required()
    def browser_who() -> tuple[str, int, dict[str, str]]:
        """Tell nginx who asks for live video; it never passes this to a browser."""
        if not active_participant(current_user.id):
            return "", 403, {}
        return "", 204, {"X-FTX-Who": current_user.username}

    @blueprint.route("/api/ftx/browser/access", methods=["GET"])
    @auth_required()
    def browser_access() -> tuple[Response, int]:
        """Read the caller's own permissions without creating a browser EUD."""
        uid = current_user.id
        if request.headers.get(
            "Sec-Fetch-Site"
        ) != "same-origin" or not active_participant(uid):
            return jsonify({"success": False}), 403
        config = current_app.config
        chat = config.get("FTX_BROWSER_GROUP_CHAT_ENABLED") is True
        history_ready = bool(
            chat
            and config.get("FTX_BROWSER_HISTORY_ENABLED") is True
            and browser_identity(uid)
            and history_account_key(current_user)
            and history_groups(uid, Group.OUT)
        )
        actions = browser_actions(
            config,
            membership_names(uid, Group.IN) if chat else [],
            membership_names(uid, Group.OUT) if chat else [],
            history_ready,
        )
        # The browser's own name, for its own box, and only for itself (B-111).
        tak_map = tak_map_on()
        callsign = (
            own_callsign(current_user.username, browser_identity(uid))
            if tak_map
            else ""
        )
        response = jsonify(access_reply(actions, tak_map, callsign))
        response.headers["Cache-Control"] = "no-store"
        return response, 200

    @blueprint.route("/api/ftx/browser/chat/connect", methods=["POST"])
    @auth_required()
    def browser_chat_connect() -> tuple[Response, int]:
        """Establish a stable account-owned chat identity without GPS."""
        if current_app.config.get("FTX_BROWSER_GROUP_CHAT_ENABLED") is not True:
            return jsonify({"success": False, "error": "Not enabled"}), 503
        if not same_https_origin(request.headers.get("Origin", ""), request.host):
            return jsonify({"success": False, "error": "Invalid origin"}), 403
        user = db.session.execute(
            select(User).where(User.id == current_user.id).with_for_update()
        ).scalar_one_or_none()
        if user is None or not active_participant(user.id):
            db.session.rollback()
            return jsonify({"success": False, "error": "Not permitted"}), 403
        if not routes(membership_names(user.id, Group.OUT)):
            db.session.rollback()
            return jsonify({"success": False, "error": "Receive group required"}), 403
        matches = (
            db.session.execute(
                select(EUD).where(EUD.user_id == user.id, EUD.platform == PLATFORM)
            )
            .scalars()
            .all()
        )
        if not matches:
            db.session.add(
                EUD(
                    uid="fml-web-" + str(uuid4()),
                    callsign=user.username + " (web)",
                    platform=PLATFORM,
                    device="Browser",
                    user_id=user.id,
                )
            )
        elif browser_identity(user.id) is None:
            db.session.rollback()
            return jsonify({"success": False, "error": "Identity conflict"}), 409
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"success": False, "error": "Identity conflict"}), 409
        return jsonify({"success": True}), 200

    @blueprint.route("/api/ftx/browser/chat/contacts", methods=["GET"])
    @auth_required()
    def browser_chat_contacts() -> tuple[Response, int]:
        """List bounded eligible device identities, not account or position data."""
        if current_app.config.get("FTX_BROWSER_GROUP_CHAT_ENABLED") is not True:
            return jsonify({"success": False, "error": "Not enabled"}), 503
        if request.headers.get("Sec-Fetch-Site") != "same-origin":
            return jsonify({"success": False, "error": "Invalid origin"}), 403
        user_id = current_user.id
        if not active_participant(user_id):
            return jsonify({"success": False, "error": "Not permitted"}), 403
        candidates = (
            db.session.execute(
                select(EUD.uid, EUD.platform, EUD.last_status)
                .where(
                    EUD.user_id.is_not(None),
                    EUD.user_id != user_id,
                    # The LoRa gateway itself is nobody to write to.
                    EUD.uid.not_like(f"{GATEWAY_UID}%"),
                )
                .order_by(EUD.callsign, EUD.uid)
                .limit(256)
            )
        ).all()
        try:
            from opentakserver.ftx_presence import last_times

            times = last_times(db.session, "")
        except Exception:
            # The names still matter without the times.
            db.session.rollback()
            current_app.logger.exception("could not read who was last here when")
            times = {}
        contacts = []
        for uid, platform, status in candidates:
            target = resolve_contact(uid, user_id)
            if target is not None:
                here = status == "Connected"
                label = contact_label(target[1], platform, here, times.get(uid))
                contacts.append({"uid": target[0], "callsign": label})
                if len(contacts) == 128:
                    break
        response = jsonify({"contacts": contacts})
        response.headers["Cache-Control"] = "no-store"
        return response, 200

    def current_sender(uid: str) -> tuple[str, frozenset[str]] | None:
        eud = db.session.execute(select(EUD).where(EUD.uid == uid)).scalar_one_or_none()
        if eud is None or not eud.user_id:
            return None
        key = history_account_key(eud.user, gateway=True)
        if not key:
            return None
        return key, frozenset(history_groups(eud.user_id, Group.IN).values())

    @blueprint.route("/api/ftx/browser/chat/history", methods=["GET"])
    @auth_required()
    def browser_chat_history() -> tuple[Response, int]:
        """Return bounded recent native messages with original and current access."""
        if (
            current_app.config.get("FTX_BROWSER_GROUP_CHAT_ENABLED") is not True
            or current_app.config.get("FTX_BROWSER_HISTORY_ENABLED") is not True
        ):
            return jsonify({"success": False, "error": "Not enabled"}), 503
        origin = request.headers.get("Origin")
        if origin is not None:
            same_origin = same_https_origin(origin, request.host)
        else:
            same_origin = request.headers.get("Sec-Fetch-Site") == "same-origin"
        if not same_origin:
            return jsonify({"success": False, "error": "Invalid origin"}), 403
        user_id = current_user.id
        if not active_participant(user_id):
            return jsonify({"success": False, "error": "Not permitted"}), 403
        identity = browser_identity(user_id)
        account_key = history_account_key(current_user)
        groups = set(history_groups(user_id, Group.OUT).values())
        if identity is None or not account_key or not groups:
            return jsonify({"success": False, "error": "Receive group required"}), 403

        # Bound the candidate window before projecting rows; this is recent
        # received history, not an exhaustive archive or delivery guarantee.
        query = (
            select(GeoChat, EUD)
            .select_from(GeoChat)
            .join(EUD, EUD.uid == GeoChat.sender_uid)
            .where(GeoChat.ftx_audience.is_not(None))
            .order_by(GeoChat.cot_id.desc())
            .limit(HISTORY_LIMIT)
        )
        rows = db.session.execute(query).all()
        messages = []
        senders = set()
        for row, sender in rows:
            grants = row.ftx_audience
            if not isinstance(grants, list) or len(grants) > HISTORY_LIMIT:
                continue
            if not sender.user_id:
                continue
            sender_key = history_account_key(sender.user, gateway=True)
            if not sender_key:
                continue
            send_groups = set(history_groups(sender.user_id, Group.IN).values())
            for grant in grants:
                if (
                    not isinstance(grant, dict)
                    or grant.get("id") != row.uid
                    or grant.get("sender_uid") != row.sender_uid
                    or not history_grant_allows(
                        grant, account_key, sender_key, groups, send_groups, identity[0]
                    )
                ):
                    continue
                try:
                    text = chat_text({"text": row.remarks})
                except (ValueError, UnicodeError):
                    continue
                senders.add((sender.uid, sender_key, frozenset(send_groups)))
                messages.append(
                    {
                        "id": row.uid,
                        "sender": sender.callsign or sender.uid,
                        "text": text,
                        "time": row.timestamp.replace(tzinfo=UTC).isoformat(),
                        "mine": sender.uid == identity[0],
                        "kind": grant["kind"],
                    }
                )
                break
            if len(messages) >= 64:
                break
        # Do not return a transcript if participant access changed during the read.
        db.session.expire_all()
        if (
            not history_senders_current(senders, current_sender)
            or not active_participant(user_id)
            or history_account_key(current_user) != account_key
            or browser_identity(user_id) != identity
            or set(history_groups(user_id, Group.OUT).values()) != groups
        ):
            return jsonify({"success": False, "error": "Access changed"}), 403
        response = jsonify({"messages": list(reversed(messages)), "bounded": True})
        response.headers["Cache-Control"] = "no-store"
        return response, 200

    @blueprint.route("/api/ftx/browser/group-chat/stream", methods=["GET"])
    @auth_required()
    def browser_group_stream() -> Response | tuple[Response, int]:
        """Deliver live broadcast chat on the existing native receive groups."""
        if current_app.config.get("FTX_BROWSER_GROUP_CHAT_ENABLED") is not True:
            return jsonify({"success": False, "error": "Not enabled"}), 503
        origin = request.headers.get("Origin")
        if origin is not None:
            same_origin = same_https_origin(origin, request.host)
        else:
            same_origin = request.headers.get("Sec-Fetch-Site") == "same-origin"
        if not same_origin:
            return jsonify({"success": False, "error": "Invalid origin"}), 403
        if request.accept_mimetypes["text/event-stream"] <= 0:
            return jsonify({"success": False, "error": "Stream required"}), 400
        user_id = current_user.id
        keys, identity = receive_state(user_id)
        if not keys or identity is None:
            return jsonify({"success": False, "error": "Receive group required"}), 403

        def messages() -> Iterator[str]:
            connection = None
            try:
                connection, channel = get_blocking_rabbitmq_channel()
                # One for each open map: a page that is loaded again, or a second
                # device, must not wait until the first is noticed to be gone.
                queue = channel.queue_declare(
                    queue=f"ftx-browser-chat-{user_id}-{uuid4().hex}",
                    exclusive=True,
                    auto_delete=True,
                    arguments={"x-max-length": 64, "x-message-ttl": 30000},
                ).method.queue
                for key in keys:
                    channel.queue_bind(queue=queue, exchange="groups", routing_key=key)
                for key in identity:
                    channel.queue_bind(queue=queue, exchange="dms", routing_key=key)
                yield "event: ready\ndata: {}\n\n"
                deadline = monotonic() + 25
                next_heartbeat = monotonic() + 5
                for method, _properties, body in channel.consume(
                    queue, auto_ack=True, inactivity_timeout=1
                ):
                    # Re-read enabled membership and account status before every
                    # message, and on idle with each heartbeat: every open map
                    # does this. No transaction is held while waiting on AMQP.
                    now = monotonic()
                    if (method is not None or now >= next_heartbeat) and (
                        receive_state(user_id) != (keys, identity)
                    ):
                        yield "event: revoked\ndata: {}\n\n"
                        return
                    if now >= deadline:
                        yield "event: renew\ndata: {}\n\n"
                        return
                    if now >= next_heartbeat:
                        yield "event: heartbeat\ndata: {}\n\n"
                        next_heartbeat = now + 5
                    if method is None:
                        continue
                    direct = method.exchange == "dms"
                    if direct:
                        if method.routing_key not in identity:
                            continue
                    elif method.exchange != "groups" or method.routing_key not in keys:
                        continue
                    try:
                        sender = db.session.execute(
                            select(EUD).where(EUD.uid == envelope_uid(body))
                        ).scalar_one_or_none()
                        relayed = bool(sender and sender.platform == GATEWAY)
                        message = received_group_message(
                            body, identity if direct else None, relayed=relayed
                        )
                        if (
                            message is None
                            or sender is None
                            or sender.user_id is None
                            or not sender.user
                            or not sender.user.active
                            or (direct and not direct_allowed(sender.user_id, user_id))
                            or (
                                not direct
                                and method.routing_key
                                not in routes(
                                    membership_names(sender.user_id, Group.IN)
                                )
                            )
                        ):
                            continue
                        # Resolve the displayed label from the existing EUD.
                        if relayed:
                            sender = db.session.execute(
                                select(EUD).where(EUD.uid == message["sender_uid"])
                            ).scalar_one_or_none()
                            if sender is None:
                                continue
                        message["sender"] = sender.callsign or sender.uid
                        message["mine"] = sender.uid == identity[0]
                        del message["sender_uid"]
                        message["kind"] = "direct" if direct else "group"
                    finally:
                        db.session.remove()
                    yield "event: chat\ndata: " + json.dumps(message) + "\n\n"
            except (pika.exceptions.AMQPError, OSError):
                yield "event: unavailable\ndata: {}\n\n"
            finally:
                db.session.remove()
                if connection is not None and connection.is_open:
                    try:
                        connection.close()
                    except (pika.exceptions.AMQPError, OSError):
                        current_app.logger.debug("Browser chat queue cleanup failed")

        return Response(
            stream_with_context(messages()),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @blueprint.route("/api/ftx/browser/direct-chat", methods=["POST"])
    @blueprint.route("/api/ftx/browser/group-chat", methods=["POST"])
    @auth_required()
    def browser_group_chat() -> tuple[Response, int]:
        """Accept a group or authorized direct message using the existing EUD."""
        if current_app.config.get("FTX_BROWSER_GROUP_CHAT_ENABLED") is not True:
            return jsonify({"success": False, "error": "Not enabled"}), 503
        if not same_https_origin(request.headers.get("Origin", ""), request.host):
            return jsonify({"success": False, "error": "Invalid origin"}), 403
        if not request.is_json or request.content_length is None:
            return jsonify({"success": False, "error": "JSON required"}), 400
        if request.content_length > 2048:
            return jsonify({"success": False, "error": "Too large"}), 413
        recipient_uid = None
        try:
            payload = request.get_json(silent=True)
            if request.path.endswith("/direct-chat"):
                recipient_uid, message = chat_recipient(payload)
            else:
                message = chat_text(payload)
        except (ValueError, UnicodeError):
            return jsonify({"success": False, "error": "Invalid message"}), 400
        user = db.session.execute(
            select(User)
            .where(User.id == current_user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if (
            user is None
            or not user.active
            or not user.has_role("user")
            or user.has_role("administrator")
            or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", user.username or "")
            or user.username.lower().startswith("gw_")
        ):
            return jsonify({"success": False, "error": "Not permitted"}), 403
        send_groups = membership_names(user.id, Group.IN)
        if not can_send(send_groups):
            db.session.rollback()
            return jsonify({"success": False, "error": "Send group required"}), 403
        with attempts_lock:
            allowed = allow_chat_send(attempts, user.id, monotonic())
        if not allowed:
            db.session.rollback()
            return jsonify({"success": False, "error": "Try again later"}), 429
        recipient = None
        if recipient_uid is not None:
            recipient = resolve_contact(recipient_uid, user.id)
            if recipient is None:
                db.session.rollback()
                return jsonify({"success": False, "error": "Recipient denied"}), 403
        matches = (
            db.session.execute(
                select(EUD).where(EUD.user_id == user.id, EUD.platform == PLATFORM)
            )
            .scalars()
            .all()
        )
        if len(matches) > 1 or (matches and not matches[0].uid.startswith("fml-web-")):
            db.session.rollback()
            return jsonify({"success": False, "error": "Identity conflict"}), 409
        if matches:
            eud = matches[0]
        else:
            # Messaging must not require disclosing a location.
            eud = EUD(
                uid="fml-web-" + str(uuid4()),
                callsign=user.username + " (web)",
                platform=PLATFORM,
                device="Browser",
                user_id=user.id,
            )
            db.session.add(eud)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"success": False, "error": "Identity conflict"}), 409
        cot = group_chat_xml(
            eud.uid, eud.callsign, message, datetime.now(UTC), recipient
        )
        body = json.dumps({"uid": eud.uid, "user_id": user.id, "cot": cot})
        try:
            connection, channel = get_blocking_rabbitmq_channel()
            try:
                channel.confirm_delivery()
                channel.basic_publish(
                    exchange="cot_parser",
                    routing_key="cot_parser",
                    body=body,
                    mandatory=True,
                    properties=pika.BasicProperties(
                        expiration=current_app.config.get("OTS_RABBITMQ_TTL")
                    ),
                )
            finally:
                connection.close()
        except (pika.exceptions.AMQPError, OSError):
            return jsonify({"success": False, "error": "Queue unavailable"}), 503
        # The page shows it at once, and knows it when it comes back by this.
        sent = fromstring(cot).get("uid")  # noqa: S314 (made here, just now)
        return jsonify({"success": True, "id": sent}), 202

    @blueprint.route("/api/ftx/browser/position", methods=["POST"])
    @auth_required()
    def browser_position() -> tuple[Response, int]:
        """Accept one authorized location check-in when enabled for lab use."""
        if current_app.config.get("FTX_BROWSER_POSITION_ENABLED") is not True:
            return jsonify({"success": False, "error": "Not enabled"}), 503
        if not same_https_origin(request.headers.get("Origin", ""), request.host):
            return jsonify({"success": False, "error": "Invalid origin"}), 403
        if not request.is_json or request.content_length is None:
            return jsonify({"success": False, "error": "JSON required"}), 400
        if request.content_length > 1024:
            return jsonify({"success": False, "error": "Too large"}), 413
        try:
            fix = position_values(request.get_json(silent=True))
        except (ValueError, OverflowError):
            return jsonify({"success": False, "error": "Invalid position"}), 400

        # Serialize check-ins and registration for the existing account.
        user = db.session.execute(
            select(User)
            .where(User.id == current_user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if (
            user is None
            or not user.active
            or not user.has_role("user")
            or user.has_role("administrator")
            or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", user.username or "")
            or user.username.lower().startswith("gw_")
        ):
            db.session.rollback()
            return jsonify({"success": False, "error": "Not permitted"}), 403

        matches = (
            db.session.execute(
                select(EUD).where(EUD.user_id == user.id, EUD.platform == PLATFORM)
            )
            .scalars()
            .all()
        )
        if len(matches) > 1:
            db.session.rollback()
            return jsonify({"success": False, "error": "Identity conflict"}), 409
        eud = matches[0] if matches else None
        now = datetime.now(UTC)
        naive = now.replace(tzinfo=None)
        if eud is not None and not eud.uid.startswith("fml-web-"):
            db.session.rollback()
            return jsonify({"success": False, "error": "Identity conflict"}), 409
        if eud is not None and eud.last_event_time is not None:
            last = eud.last_event_time.replace(tzinfo=None)
            if (naive - last).total_seconds() < MIN_INTERVAL:
                db.session.rollback()
                return jsonify({"success": False, "error": "Try later"}), 429
        if eud is None:
            eud = EUD(
                uid="fml-web-" + str(uuid4()),
                callsign=user.username + " (web)",
                platform=PLATFORM,
                device="Browser",
                user_id=user.id,
            )
            db.session.add(eud)
        eud.last_event_time = naive
        eud.last_status = "Check-in"
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify({"success": False, "error": "Identity conflict"}), 409

        # The pinned parser handles group routing and position persistence.
        # No client-supplied identity, group, destination or arbitrary XML.
        body = json.dumps(
            {
                "uid": eud.uid,
                "user_id": user.id,
                "cot": event_xml(eud.uid, eud.callsign, fix, now),
            }
        )
        try:
            connection, channel = get_blocking_rabbitmq_channel()
            try:
                channel.confirm_delivery()
                socketio.emit("eud", eud.to_json(), namespace="/socket.io")
                channel.basic_publish(
                    exchange="cot_parser",
                    routing_key="cot_parser",
                    body=body,
                    mandatory=True,
                    properties=pika.BasicProperties(
                        expiration=current_app.config.get("OTS_RABBITMQ_TTL")
                    ),
                )
            finally:
                connection.close()
        except (pika.exceptions.AMQPError, OSError):
            return jsonify({"success": False, "error": "Queue unavailable"}), 503
        return jsonify({"success": True, "uid": eud.uid}), 202
