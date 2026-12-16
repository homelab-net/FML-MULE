"""Experimental opt-in browser check-in using the existing OTS account and EUD."""

from __future__ import annotations

import json
import math
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import uuid4
from xml.etree.ElementTree import Element, SubElement, tostring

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


def group_chat_xml(uid: str, callsign: str, message: str, now: datetime) -> str:
    """Encode a server-authored exercise-wide GeoChat without a location."""
    room = "All Chat Rooms"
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
    SubElement(
        event, "point", lat="0", lon="0", hae="0", ce="9999999", le="9999999"
    )
    detail = SubElement(event, "detail")
    chat = SubElement(
        detail,
        "__chat",
        parent="RootContactGroup",
        groupOwner="false",
        messageId=message_id,
        chatroom=room,
        id=room,
        senderCallsign=callsign,
    )
    SubElement(chat, "chatgrp", uid0=uid, uid1=room, id=room)
    SubElement(detail, "link", uid=uid, type="a-f-G", relation="p-p")
    remarks = SubElement(
        detail, "remarks", source=f"BAO.F.ATAK.{uid}", to=room, time=timestamp
    )
    remarks.text = message
    return tostring(event, encoding="unicode")


def register_position_route(blueprint: object) -> None:
    """Register before upstream registers its API blueprint."""
    import pika
    from flask import Response, current_app, jsonify, request
    from flask_security import auth_required, current_user
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    from opentakserver.blueprints.ots_api.api import get_blocking_rabbitmq_channel
    from opentakserver.extensions import db, socketio
    from opentakserver.models.EUD import EUD
    from opentakserver.models.user import User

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
        matches = (
            db.session.execute(
                select(EUD).where(EUD.user_id == user.id, EUD.platform == PLATFORM)
            )
            .scalars()
            .all()
        )
        if len(matches) > 1 or (
            matches and not matches[0].uid.startswith("fml-web-")
        ):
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
