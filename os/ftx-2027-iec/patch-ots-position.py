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


def patch_geochat(source: str) -> str:
    """Permit a genuinely absent position in the existing GeoChat model."""
    changes = (
        (
            'point_id: Mapped[int] = mapped_column(Integer, ForeignKey("points.id"))',
            'point_id: Mapped[int | None] = mapped_column('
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
    return header + '''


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
'''


def install_geochat_migration(site: Path) -> None:
    """Extend the single pinned head; refuse drift or a conflicting migration."""
    from alembic.script import ScriptDirectory

    model = site / "models/GeoChat.py"
    patched = patch_geochat(model.read_text("utf-8"))
    compile(patched, str(model), "exec")
    directory = site / "migrations"
    script = ScriptDirectory(str(directory))
    head = script.get_current_head()
    migration = directory / "versions" / GEOCHAT_FILE
    if migration.exists():
        if head != GEOCHAT_REVISION:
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
    model.write_text(patched, "utf-8")


def main() -> None:
    """Patch the installed, version-checked API module."""
    if len(sys.argv) != 2 or version("opentakserver") != "1.8.4":
        raise SystemExit("requires the pinned OTS 1.8.4 installation")
    site = Path(sys.argv[1])
    install_geochat_migration(site)
    api = site / "blueprints/ots_api/api.py"
    patched = patch_source(api.read_text("utf-8"))
    compile(patched, str(api), "exec")
    api.write_text(patched, "utf-8")


if __name__ == "__main__":
    main()
