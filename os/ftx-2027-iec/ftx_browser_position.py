"""Experimental opt-in browser check-in using the existing OTS account and EUD."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4
from xml.etree.ElementTree import Element, ParseError, SubElement, fromstring, tostring

PLATFORM = "FML Browser"
MIN_INTERVAL = 30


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
) -> str:
    """Encode a server-authored broadcast or direct GeoChat without location."""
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
    SubElement(event, "point", lat="0", lon="0", hae="0", ce="9999999", le="9999999")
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


def group_keys(names: list[str]) -> set[str]:
    """Use exact, explicit group names, never anonymous or wildcard bindings."""
    return {
        name + ".OUT"
        for name in names
        if name and name != "__ANON__" and "*" not in name and "#" not in name
    }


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


def received_group_message(
    body: bytes, recipient: tuple[str, str] | None = None
) -> dict[str, str] | None:
    """Project broadcast or explicitly addressed native chat, never raw CoT."""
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
                    "callsign" in dest.attrib and dest.get("callsign") != recipient_label
                )
                or chat.get("id") not in {recipient_uid, recipient_label}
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
        }
    except (ParseError, ValueError, UnicodeError, RecursionError):
        return None


def register_position_route(blueprint: object) -> None:
    """Register before upstream registers its API blueprint."""
    import pika
    from flask import Response, current_app, jsonify, request, stream_with_context
    from flask_security import auth_required, current_user
    from opentakserver.blueprints.ots_api.api import get_blocking_rabbitmq_channel
    from opentakserver.extensions import db, socketio
    from opentakserver.models.EUD import EUD
    from opentakserver.models.Group import Group
    from opentakserver.models.GroupUser import GroupUser
    from opentakserver.models.user import User
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    def membership_names(user_id: int, direction: str) -> list[str]:
        query = (
            select(Group.name)
            .join(GroupUser, GroupUser.group_id == Group.id)
            .where(
                GroupUser.user_id == user_id,
                GroupUser.direction == direction,
                GroupUser.enabled.is_(True),
            )
        )
        return list(db.session.execute(query).scalars().all())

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

    def receive_keys(user_id: int) -> set[str]:
        try:
            if not active_participant(user_id):
                return set()
            return group_keys(membership_names(user_id, Group.OUT))
        finally:
            db.session.remove()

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
        keys = receive_keys(user_id)
        if not keys:
            return jsonify({"success": False, "error": "Receive group required"}), 403

        def messages() -> Iterator[str]:
            connection = None
            try:
                connection, channel = get_blocking_rabbitmq_channel()
                queue = channel.queue_declare(
                    queue=f"ftx-browser-chat-{user_id}",
                    exclusive=True,
                    auto_delete=True,
                    arguments={"x-max-length": 64, "x-message-ttl": 30000},
                ).method.queue
                for key in keys:
                    channel.queue_bind(queue=queue, exchange="groups", routing_key=key)
                yield "event: ready\ndata: {}\n\n"
                deadline = monotonic() + 25
                for method, _properties, body in channel.consume(
                    queue, auto_ack=True, inactivity_timeout=1
                ):
                    # Re-read enabled membership and account status even on idle.
                    # Do not hold a database transaction while waiting on AMQP.
                    if receive_keys(user_id) != keys:
                        yield "event: revoked\ndata: {}\n\n"
                        return
                    if monotonic() >= deadline:
                        return
                    if method is None:
                        yield ": heartbeat\n\n"
                        continue
                    if method.routing_key not in keys:
                        continue
                    message = received_group_message(body)
                    if message is None:
                        continue
                    try:
                        sender = db.session.execute(
                            select(EUD).where(EUD.uid == message["sender_uid"])
                        ).scalar_one_or_none()
                        if (
                            sender is None
                            or sender.user_id is None
                            or not sender.user
                            or not sender.user.active
                            or method.routing_key
                            not in group_keys(
                                membership_names(sender.user_id, Group.IN)
                            )
                        ):
                            continue
                        # Resolve the displayed label from the existing EUD.
                        message["sender"] = sender.callsign or sender.uid
                        del message["sender_uid"]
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

    @blueprint.route("/api/ftx/browser/group-chat", methods=["POST"])
    @auth_required()
    def browser_group_chat() -> tuple[Response, int]:
        """Accept one exercise-wide message from an existing browser identity."""
        if current_app.config.get("FTX_BROWSER_GROUP_CHAT_ENABLED") is not True:
            return jsonify({"success": False, "error": "Not enabled"}), 503
        if not same_https_origin(request.headers.get("Origin", ""), request.host):
            return jsonify({"success": False, "error": "Invalid origin"}), 403
        if not request.is_json or request.content_length is None:
            return jsonify({"success": False, "error": "JSON required"}), 400
        if request.content_length > 2048:
            return jsonify({"success": False, "error": "Too large"}), 413
        try:
            message = chat_text(request.get_json(silent=True))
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
        if not send_groups or len(group_keys(send_groups)) != len(set(send_groups)):
            db.session.rollback()
            return jsonify({"success": False, "error": "Send group required"}), 403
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
                callsign="browser-" + user.username,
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
        body = json.dumps(
            {
                "uid": eud.uid,
                "user_id": user.id,
                "cot": group_chat_xml(
                    eud.uid, eud.callsign, message, datetime.now(UTC)
                ),
            }
        )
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
        return jsonify({"success": True}), 202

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
                callsign="browser-" + user.username,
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
