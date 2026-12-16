"""Install the narrow browser position route into pinned OTS 1.8.4."""

from __future__ import annotations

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


def main() -> None:
    """Patch the installed, version-checked API module."""
    if len(sys.argv) != 2 or version("opentakserver") != "1.8.4":
        raise SystemExit("requires the pinned OTS 1.8.4 installation")
    api = Path(sys.argv[1]) / "blueprints/ots_api/api.py"
    patched = patch_source(api.read_text("utf-8"))
    compile(patched, str(api), "exec")
    api.write_text(patched, "utf-8")


if __name__ == "__main__":
    main()
