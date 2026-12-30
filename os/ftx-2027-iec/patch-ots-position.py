"""Install FTX browser adapters into pinned OTS 1.8.4."""

from __future__ import annotations

import re
import sys
from importlib.metadata import version
from pathlib import Path

MARKER = """
# FTX optional browser position adapter.
from opentakserver.ftx_browser_position import register_position_route
register_position_route(api_blueprint)
"""


def patch_source(source: str) -> str:
    """Apply the registration once, refusing unexpected upstream source."""
    if MARKER in source:
        return source
    for expected in (
        'api_blueprint = Blueprint("api_blueprint", __name__)',
        "def get_blocking_rabbitmq_channel():",
        "def get_settings():",
    ):
        if expected not in source:
            raise ValueError("pinned OTS API source differs")
    return source.rstrip() + "\n" + MARKER


GEOCHAT_REVISION = "fmlftx000001"
GEOCHAT_FILE = GEOCHAT_REVISION + "_nullable_geochat_point.py"
AUDIENCE_REVISION = "fmlftx000002"
AUDIENCE_FILE = AUDIENCE_REVISION + "_geochat_audience.py"
AUDIENCE_MIGRATION = '''"""Private route-time audience metadata on native GeoChat."""

import sqlalchemy as sa
from alembic import op

revision = "fmlftx000002"
down_revision = "fmlftx000001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("geochat", sa.Column("ftx_audience", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("geochat", "ftx_audience")
'''


def patch_audience_model(source: str) -> str:
    """Add private routing metadata without changing upstream serializers."""
    changes = (
        (
            "from sqlalchemy import DateTime, ForeignKey, Integer, String",
            "from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String",
        ),
        (
            '    cot_id: Mapped[int] = mapped_column(Integer, ForeignKey("cot.id"))',
            '    cot_id: Mapped[int] = mapped_column(Integer, ForeignKey("cot.id"))\n'
            "    ftx_audience: Mapped[list | None] = mapped_column(\n"
            "        JSON(none_as_null=True), nullable=True\n"
            "    )",
        ),
    )
    for old, new in changes:
        if source.count(new) == 1:
            continue
        if source.count(old) != 1:
            raise ValueError("pinned GeoChat audience anchor differs")
        source = source.replace(old, new)
    return source


#: After a direct message is routed: one answer to its writer if the person it is for
#: is away (ftx_presence.answer_away). Never in the way of the message itself.
AWAY_MARKER = """
        # FTX: tell the writer once that someone away gets it later (ftx_presence.py).
        if event.attrs.get("type") == "b-t-f" and destinations:
            with self.context:
                try:
                    from opentakserver.ftx_presence import answer_away

                    answer_away(self.rabbit_channel, self.db.session, str(event), uid)
                except Exception:
                    self.db.session.rollback()
                    self.logger.exception("FTX could not answer for someone away")
"""


def patch_parser(source: str) -> str:
    """Capture audience only at the existing native routing boundary."""
    marker = "        # FTX private route-time audience capture."
    if marker in source:
        return source
    start = "    def route_cot(self, event, uid: str, user_id: int):"
    end = "    def on_message("
    call = '                self.route_cot(event, uid, body.get("user_id"))'
    if source.count(start) != 1 or source.count(call) != 1:
        raise ValueError("pinned OTS routing source differs")
    a = source.index(start)
    b = source.index(end, a)
    route = source[a:b]
    if route.count("self.rabbit_channel.basic_publish(") != 5:
        raise ValueError("pinned OTS publish anchors differ")
    route = route.replace("self.rabbit_channel.basic_publish(", "publish(")
    route = route.replace(
        start,
        "    def route_cot(self, event, uid: str, user_id: int, cot_id=None):\n"
        + marker
        + """
        from opentakserver.ftx_browser_position import (
            capture_history_route, persist_history_route,
        )

        def publish(**kwargs):
            grant = None
            if (
                cot_id is not None
                and event.attrs.get("type") == "b-t-f"
                and self.context.app.config.get(
                    "FTX_BROWSER_GROUP_CHAT_ENABLED"
                ) is True
            ):
                with self.context:
                    try:
                        grant = capture_history_route(
                            kwargs["exchange"], kwargs["routing_key"],
                            kwargs["body"], uid, user_id,
                        )
                    except Exception:
                        self.db.session.rollback()
                        self.logger.warning("FTX history audience capture failed")
            self.rabbit_channel.basic_publish(**kwargs)
            if grant is not None:
                with self.context:
                    try:
                        persist_history_route(cot_id, grant)
                    except Exception:
                        self.db.session.rollback()
                        self.logger.warning("FTX history audience persistence failed")
""",
    )
    route = route.rstrip("\n") + "\n" + AWAY_MARKER + "\n"
    source = source[:a] + route + source[b:]
    return source.replace(
        call, '                self.route_cot(event, uid, body.get("user_id"), cot_pk)'
    )


def patch_geochat(source: str) -> str:
    """Permit a genuinely absent position in the existing GeoChat model."""
    changes = (
        (
            'point_id: Mapped[int] = mapped_column(Integer, ForeignKey("points.id"))',
            "point_id: Mapped[int | None] = mapped_column("
            'Integer, ForeignKey("points.id"), nullable=True)',
        ),
        (
            '"point": self.point.to_json() or None,',
            '"point": self.point.to_json() if self.point is not None else None,',
        ),
    )
    for old, new in changes:
        if source.count(new) == 1 and old not in source:
            continue
        if source.count(old) != 1 or new in source:
            raise ValueError("pinned OTS GeoChat source differs")
        source = source.replace(old, new)
    return source


def migration_source(parent: str) -> str:
    """Generate the local extension to the pinned upstream migration graph."""
    if re.fullmatch(r"[0-9a-f]{12}", parent) is None:
        raise ValueError("unexpected upstream Alembic head")
    header = f'''"""Allow GeoChat without a point; never fabricate coordinates."""

import sqlalchemy as sa
from alembic import op

revision = "{GEOCHAT_REVISION}"
down_revision = "{parent}"
branch_labels = None
depends_on = None
'''
    body = """


def upgrade():
    if op.get_bind().dialect.name != "postgresql":
        raise RuntimeError("FTX GeoChat migration requires PostgreSQL")
    op.alter_column("geochat", "point_id", existing_type=sa.Integer(), nullable=True)


def downgrade():
    conn = op.get_bind()
    if conn.dialect.name != "postgresql":
        raise RuntimeError("FTX GeoChat migration requires PostgreSQL")
    # Prevent a concurrent insert between the check and the schema change.
    conn.execute(sa.text("LOCK TABLE geochat IN ACCESS EXCLUSIVE MODE"))
    if conn.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM geochat WHERE point_id IS NULL)"
    )).scalar_one():
        raise RuntimeError(
            "Export and resolve location-free GeoChat rows before downgrade"
        )
    op.alter_column("geochat", "point_id", existing_type=sa.Integer(), nullable=False)
"""
    return header + body


def install_geochat_migration(site: Path) -> None:
    """Extend the single pinned head; refuse drift or a conflicting migration."""
    from alembic.script import ScriptDirectory

    model = site / "models/GeoChat.py"
    patched = patch_audience_model(patch_geochat(model.read_text("utf-8")))
    compile(patched, str(model), "exec")
    directory = site / "migrations"
    script = ScriptDirectory(str(directory))
    head = script.get_current_head()
    migration = directory / "versions" / GEOCHAT_FILE
    if migration.exists():
        if head not in (GEOCHAT_REVISION, AUDIENCE_REVISION):
            raise ValueError("unexpected FTX migration head")
        parent = script.get_revision(GEOCHAT_REVISION).down_revision
        if not isinstance(parent, str):
            raise ValueError("unexpected FTX migration parent")
        expected = migration_source(parent)
        if migration.read_text("utf-8") != expected:
            raise ValueError("FTX migration source differs")
    else:
        if not isinstance(head, str):
            raise ValueError("no single upstream migration head")
        expected = migration_source(head)
        compile(expected, str(migration), "exec")
        migration.write_text(expected, "utf-8")
    audience = directory / "versions" / AUDIENCE_FILE
    if audience.exists():
        if (
            head != AUDIENCE_REVISION
            or audience.read_text("utf-8") != AUDIENCE_MIGRATION
        ):
            raise ValueError("FTX audience migration differs")
    else:
        compile(AUDIENCE_MIGRATION, str(audience), "exec")
        audience.write_text(AUDIENCE_MIGRATION, "utf-8")
    model.write_text(patched, "utf-8")


EUD_ANCHOR = """                try:
                    db.session.add(eud)
                    db.session.commit()
                except sqlalchemy.exc.IntegrityError:
                    db.session.rollback()
"""
EUD_MARKER = """                    # FTX: report a callsign another device holds.
                    from opentakserver.ftx_callsign import note_conflict

                    note_conflict(db.session, EUD, eud.uid, self.callsign)
"""


#: OpenTAKServer 1.8.4's EudHandler.setup, where it starts its broker loop.
CHANNEL_ANCHOR = """            self.iothread.start()
            self.is_consuming = False
"""
#: Seconds a new connection waits for its broker channel. Locally it opens in
#: milliseconds; a broker that never answers leaves the connection as before.
CHANNEL_WAIT_S = 10
CHANNEL_MARKER = f"""            # FTX: wait for the broker channel first.
            # handle_cot binds and consumes this phone's queues only for its
            # first event (parse_device_info runs while self.uid is unset), and
            # only if the channel is already open. A first position that wins
            # that race leaves the phone receiving nothing for the rest of the
            # connection (exercise-day soak, 2026-12-18).
            import time as ftx_time

            ftx_deadline = ftx_time.monotonic() + {CHANNEL_WAIT_S}
            while not (self.rabbit_channel and self.rabbit_channel.is_open):
                if ftx_time.monotonic() > ftx_deadline:
                    break
                ftx_time.sleep(0.05)
"""


#: OpenTAKServer 1.8.4's EudHandler.on_channel_open, on the broker loop's thread.
LOOP_ANCHOR = """        self.rabbit_channel = channel
"""
LOOP_MARKER = """        # FTX: call the broker from its own thread (ftx_channel.py).
        from opentakserver.ftx_channel import LoopChannel

        self.rabbit_channel = LoopChannel(
            channel, self.rabbit_connection.ioloop, self.iothread
        )
"""


#: OpenTAKServer 1.8.4's EudHandler.parse_device_info, where it starts reading
#: the phone's two queues (BB-50: the newest of a phone's sessions gets them).
CONSUME = """                        self.rabbit_channel.basic_consume(
                            queue=self.{queue}, on_message_callback=self.on_message, auto_ack=True
                        )
"""  # noqa: E501
CONSUME_NEWEST = """                        self.rabbit_channel.basic_consume(
                            queue=self.{queue}, on_message_callback=self.on_message, auto_ack=True,
                            arguments=ftx_newest_first(),  # FTX: ftx_channel.py
                        )
"""  # noqa: E501
CONSUME_IMPORT = """                        from opentakserver.ftx_channel import newest_first as ftx_newest_first

"""  # noqa: E501
#: EudHandler.close_connection, with its broker channel open.
END = """            self.rabbit_channel.basic_publish(
                exchange="cot_parser",
                body=json.dumps(
                    {
                        "uid": self.uid,
                        "cot": None,
                        "disconnected": True,
                        "user_id": self.user.id if self.user else None,
                    }
                ),
                routing_key="cot_parser",
                properties=pika.BasicProperties(expiration=self.app.config.get("OTS_RABBITMQ_TTL")),
            )

            self.unbind_rabbitmq_queues()
            self.rabbit_channel.close()
"""
END_SESSION = """            # FTX: a newer session of this phone keeps its routes (ftx_channel.py).
            from opentakserver.ftx_channel import end_session

            ftx_gone = json.dumps(
                {
                    "uid": self.uid,
                    "cot": None,
                    "disconnected": True,
                    "user_id": self.user.id if self.user else None,
                }
            )
            ftx_ttl = pika.BasicProperties(expiration=self.app.config.get("OTS_RABBITMQ_TTL"))
            end_session(
                self.rabbit_channel,
                self.uid,
                self.bound_queues,
                lambda: self.rabbit_channel.basic_publish(
                    exchange="cot_parser",
                    body=ftx_gone,
                    routing_key="cot_parser",
                    properties=ftx_ttl,
                ),
            )
"""  # noqa: E501
#: Put before END_SESSION. The broker's thread may be stuck sending to the phone
#: that left, and it is the one that takes the phone's routes away (BB-112).
LET_GO = """            # FTX: free the broker's thread from a phone that left.
            from opentakserver.ftx_channel import hang_up as ftx_hang_up

            ftx_hang_up(self.request)
"""
#: EudHandler.handle_cot, where it passes an event on. A phone is known from its
#: first position; OpenTAKServer drops what it sends before that (BB-57).
PUBLISH = """                db.session.close()
                db.engine.dispose()

        self.publish_cot(event)
"""
#: Events kept for a phone that has not said who it is. A person types only a few
#: messages in that minute; the limit stops one connection from filling memory.
EARLY_EVENTS = 50
PUBLISH_KNOWN = f"""                db.session.close()
                db.engine.dispose()

        # FTX: keep what a phone sends before its first position.
        ftx_early = self.__dict__.setdefault("ftx_early", [])
        if event and self.is_ssl and not self.uid:
            ftx_early.append(event)
            if len(ftx_early) > {EARLY_EVENTS}:
                self.logger.warning("phone not identified, dropping its oldest event")
                del ftx_early[0]
            return

        self.publish_cot(event)
        while ftx_early:
            self.publish_cot(ftx_early.pop(0))
"""
#: The end of PUBLISH_KNOWN: the phone is known, and others have its position.
ARRIVED_ANCHOR = """        while ftx_early:
            self.publish_cot(ftx_early.pop(0))
"""
ARRIVED_MARKER = """        # FTX: show a phone who is there when it arrives (ftx_presence.py).
        if self.is_ssl and self.uid and not self.__dict__.get("ftx_arrived"):
            self.ftx_arrived = True
            from opentakserver.ftx_presence import arrived

            arrived(self, db)
"""  # noqa: E501
#: After ARRIVED_MARKER, for every event until one says where the phone is.
FIX_MARKER = """        # FTX: note the phone's first real position (ftx_presence.py).
        if self.is_ssl and self.uid and event and not self.__dict__.get("ftx_fixed"):
            from opentakserver.ftx_presence import note_fix

            self.ftx_fixed = note_fix(self, event)
"""
#: After FIX_MARKER, for every event: the phone is there, so ask what it has had.
CHATS_MARKER = """        # FTX: keep which chats the phone has had (ftx_chats.py).
        if self.__dict__.get("ftx_handed"):
            from opentakserver.ftx_chats import confirm

            confirm(self)
"""
#: EudHandler.on_message, where an event is written to the phone.
WRITTEN = """                self.request.send(body["cot"].encode())
"""
WRITTEN_NOTED = """                # FTX: a chat it misses comes again (ftx_chats.py).
                from opentakserver.ftx_chats import deliver

                deliver(self, body["cot"])
"""
#: EudHandler.on_message, when a phone cannot be written to.
WRITE_FAILED = """            self.logger.error(f"{self.callsign}: {e}, closing socket")
            self.close_connection()
"""
WRITE_FAILED_HANG_UP = """            self.logger.error(f"{self.callsign}: {e}, closing socket")
            # FTX: the thread that reads from the phone ends the session. An error
            # here would cut the broker off before it is told (ftx_channel.py).
            from opentakserver.ftx_channel import hang_up

            hang_up(self.request)
"""  # noqa: E501
REPLACEMENTS = (
    (PUBLISH, PUBLISH_KNOWN),
    (
        CONSUME.format(queue="callsign"),
        CONSUME_IMPORT + CONSUME_NEWEST.format(queue="callsign"),
    ),
    (CONSUME.format(queue="uid"), CONSUME_NEWEST.format(queue="uid")),
    (END, END_SESSION),
    (WRITE_FAILED, WRITE_FAILED_HANG_UP),
    (WRITTEN, WRITTEN_NOTED),
)


def patch_eud_handler(source: str) -> str:
    """Report reused callsigns, close the first-event race, call the broker safely.

    And keep a phone's messages with the newest of its sessions.
    """
    for anchor, marker in (
        (EUD_ANCHOR, EUD_MARKER),
        (CHANNEL_ANCHOR, CHANNEL_MARKER),
        (LOOP_ANCHOR, LOOP_MARKER),
    ):
        if marker in source:
            continue
        if source.count(anchor) != 1:
            raise ValueError("pinned OTS EUD handler source differs")
        source = source.replace(anchor, anchor + marker, 1)
    for old, new in REPLACEMENTS:
        if new in source:
            continue
        if source.count(old) != 1:
            raise ValueError("pinned OTS EUD handler source differs")
        source = source.replace(old, new, 1)
    if LET_GO not in source:
        source = source.replace(END_SESSION, LET_GO + END_SESSION, 1)
    if ARRIVED_MARKER not in source:
        source = source.replace(ARRIVED_ANCHOR, ARRIVED_ANCHOR + ARRIVED_MARKER, 1)
    if FIX_MARKER not in source:
        source = source.replace(ARRIVED_MARKER, ARRIVED_MARKER + FIX_MARKER, 1)
    if CHATS_MARKER not in source:
        source = source.replace(FIX_MARKER, FIX_MARKER + CHATS_MARKER, 1)
    return source


#: CoTController.send_disconnect_cot: it tells a user's groups that they left, and
#: tells nobody about a user without one, which is everyone here (BB-59).
GONE_ANCHOR = """                    groups = db.session.execute(group_query).all()
"""
GONE_MARKER = """                    # FTX: tell everyone, as for everything else they send.
                    if not groups:
                        self.rabbit_channel.basic_publish(
                            exchange="groups",
                            routing_key=f"__ANON__.{Group.OUT}",
                            body=message,
                            properties=pika.BasicProperties(
                                expiration=app.config.get("OTS_RABBITMQ_TTL")
                            ),
                        )
"""  # noqa: E501


def patch_gone(source: str) -> str:
    """Tell people without a group that someone left."""
    if GONE_MARKER in source:
        return source
    start = source.find("    def send_disconnect_cot(")
    if start < 0 or source.count(GONE_ANCHOR, start) != 1:
        raise ValueError("pinned OTS disconnect source differs")
    return source[:start] + source[start:].replace(
        GONE_ANCHOR, GONE_ANCHOR + GONE_MARKER, 1
    )


#: Before the parser stores an event, so that an edit of a team point is stored as
#: what it becomes, a point for everyone (ftx_team_points.py, BB-82).
EDIT_ANCHOR = "                cot_pk = self.insert_cot(soup, event, uid)\n"
EDIT_MARKER = """                # FTX: an edit of a team point goes to everyone.
                from opentakserver.ftx_team_points import share_edit

                with self.context:
                    try:
                        share_edit(soup, event, uid, self.db.session)
                    except Exception:
                        self.db.session.rollback()
                        self.logger.exception("FTX team point edit not shared")
"""


def patch_edits(source: str) -> str:
    """Look at each event before it is stored."""
    if EDIT_MARKER in source:
        return source
    if source.count(EDIT_ANCHOR) != 1:
        raise ValueError("pinned OTS storing source differs")
    return source.replace(EDIT_ANCHOR, EDIT_MARKER + EDIT_ANCHOR)


#: verify_itak_certificate gives a database row where its callers read the role, and
#: they do not know its refusals, which are pairs. Taking a place out of a mission,
#: leaving one and deleting one all failed with a server error from iTAK (BB-82).
#: check_permission lets the same refusals through. That stays: iTAK 2.12.3 reads a
#: mission's places and changes without saying which phone it is, and a check that
#: refused it would close every mission to iPhones.
ROLE_OLD = "    return mission_role\n\n\ndef check_permission("
ROLE_NEW = "    return mission_role[0]\n\n\ndef check_permission("
REFUSED_OLD = "        if isinstance(role, flask.Response):\n"
REFUSED_NEW = "        if isinstance(role, (flask.Response, tuple)):\n"

#: A mission's row for its group kept the database from deleting the mission.
DELETE_OLD = "        db.session.delete(mission)\n        db.session.commit()\n"
DELETE_NEW = (
    "        from opentakserver.models.GroupMission import GroupMission\n\n"
    "        db.session.query(GroupMission).filter_by(\n"
    "            mission_name=mission_name\n"
    "        ).delete()\n"
) + DELETE_OLD


def patch_missions(source: str) -> str:
    """Let a person on iTAK take a place out of a mission, leave it or delete it."""
    for old, new, times in (
        (ROLE_OLD, ROLE_NEW, 1),
        (REFUSED_OLD, REFUSED_NEW, 5),
        (DELETE_OLD, DELETE_NEW, 1),
    ):
        # Each on its own: a node may hold an earlier build's part of this.
        if source.count(new) == times:
            continue
        if source.count(old) != times:
            raise ValueError("pinned OTS mission source differs")
        source = source.replace(old, new)
    return source


#: OpenTAKServer 1.8.4's EudHandler.setup, where it builds the application again.
WARM_ANCHOR = """    def setup(self):
        self.create_app()
"""
WARM = """    def setup(self):
        # FTX: use the application made before the first phone (ftx_warm.py).
        from opentakserver.ftx_warm import ready_app, stop_if_gone
        stop_if_gone(self.request)
        self.app = ready_app(self.server, db)
        if self.app is None:
            self.create_app()
"""
#: And its eud_handler.main, listening but not yet taking phones.
SERVE_ANCHOR = """    try:
        socket_server.serve_forever()
"""
SERVE = """    # FTX: do once what every phone's process would do first (ftx_warm.py).
    from opentakserver import ftx_warm
    ftx_warm.up(socket_server, app, db)
    try:
        socket_server.serve_forever()
"""


def _once(source: str, old: str, new: str) -> str:
    if new in source:
        return source
    if source.count(old) != 1:
        raise ValueError("pinned OTS EUD handler source differs")
    return source.replace(old, new, 1)


def patch_warm(source: str) -> str:
    """Give each phone's process the application its parent already has."""
    return _once(source, WARM_ANCHOR, WARM)


def patch_main(source: str) -> str:
    """Get ready before the first phone."""
    return _once(source, SERVE_ANCHOR, SERVE)


def main() -> None:
    """Patch the installed, version-checked API module."""
    if len(sys.argv) != 2 or version("opentakserver") != "1.8.4":
        raise SystemExit("requires the pinned OTS 1.8.4 installation")
    site = Path(sys.argv[1])
    parser = site / "cot_parser/cot_parser.py"
    parser_source = patch_edits(patch_gone(patch_parser(parser.read_text("utf-8"))))
    compile(parser_source, str(parser), "exec")
    install_geochat_migration(site)
    parser.write_text(parser_source, "utf-8")
    handler = site / "eud_handler/EudHandler.py"
    handler_source = patch_warm(patch_eud_handler(handler.read_text("utf-8")))
    compile(handler_source, str(handler), "exec")
    service = site / "eud_handler/eud_handler.py"
    service_source = patch_main(service.read_text("utf-8"))
    compile(service_source, str(service), "exec")
    handler.write_text(handler_source, "utf-8")
    service.write_text(service_source, "utf-8")
    missions = site / "blueprints/marti_api/mission_marti_api.py"
    missions_source = patch_missions(missions.read_text("utf-8"))
    compile(missions_source, str(missions), "exec")
    missions.write_text(missions_source, "utf-8")
    api = site / "blueprints/ots_api/api.py"
    patched = patch_source(api.read_text("utf-8"))
    compile(patched, str(api), "exec")
    api.write_text(patched, "utf-8")


if __name__ == "__main__":
    main()
