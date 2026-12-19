"""Report a TAK callsign that a second device tries to use (FTX experimental).

Installed beside OpenTAKServer 1.8.4 as ``opentakserver.ftx_callsign`` and
called from its EUD handler by patch-ots-position.py. OpenTAKServer keeps
``euds.callsign`` UNIQUE, so a second device announcing a callsign another
device holds is dropped without a word: that person never appears on anyone's
map (VERIFICATION-AND-BACKLOG.md, defects). Program Owner, 2026-12-18: warn
instead of leaving it silent. This changes nothing OpenTAKServer does; it
records the clash where the status page and the setup page can show it.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

#: Written by the ots user, read by the status page (root) and the setup page
#: (group ftx-setup); install.sh creates the folder 0750 ots:ftx-setup.
REPORT = Path("/var/lib/fml-ftx/ots-reports/callsign-conflicts.json")
#: Entries older than this are dropped when the file is rewritten.
KEEP_S = 24 * 3600
#: At most this many entries are kept, newest first.
KEEP_N = 50

log = logging.getLogger("ftx_callsign")


def holder(session: Any, model: Any, uid: str, callsign: str) -> str | None:  # noqa: ANN401
    """Return the uid of another device that holds ``callsign``, or None."""
    from sqlalchemy import select

    row = session.execute(
        select(model.uid).where(model.callsign == callsign, model.uid != uid)
    ).first()
    return str(row[0]) if row else None


def record(
    path: Path, callsign: str, uid: str, held_by: str, now: float
) -> list[dict[str, Any]]:
    """Add one clash to the report, newest first; return the entries kept."""
    try:
        entries = json.loads(path.read_text("utf-8"))
        if not isinstance(entries, list):
            entries = []
    except (OSError, ValueError):
        entries = []
    kept = [
        e
        for e in entries
        if isinstance(e, dict)
        and now - float(e.get("at", 0)) < KEEP_S
        and (e.get("callsign"), e.get("uid")) != (callsign, uid)
    ]
    kept.insert(
        0, {"callsign": callsign, "uid": uid, "held_by": held_by, "at": int(now)}
    )
    kept = kept[:KEEP_N]
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(kept) + "\n", "utf-8")
    tmp.chmod(0o640)
    os.replace(tmp, path)
    return kept


def note_conflict(
    session: Any,  # noqa: ANN401 - OpenTAKServer's SQLAlchemy session
    model: Any,  # noqa: ANN401 - OpenTAKServer's EUD model
    uid: str,
    callsign: str | None,
    path: Path = REPORT,
    now: Callable[[], float] = time.time,
) -> bool:
    """Record and log a clash if another device holds this callsign.

    Called after OpenTAKServer's own insert failed and was rolled back. Never
    raises: a report that cannot be written must not take the connection down.
    """
    if not callsign or not uid:
        return False
    try:
        other = holder(session, model, uid, callsign)
        if other is None:
            return False
        log.warning(
            "callsign %s is already used by another device; this device is not "
            "shown to anyone until it changes its callsign",
            callsign,
        )
        record(path, callsign, uid, other, now())
    except Exception:  # never break the TAK connection
        log.exception("could not record a callsign clash")
        return False
    return True


def recent(path: Path = REPORT, now: float | None = None, within: float = 3600) -> list:
    """Return the clashes recorded within ``within`` seconds, newest first."""
    now = time.time() if now is None else now
    try:
        entries = json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return []  # no clash yet
    except (OSError, ValueError) as e:
        log.warning("cannot read the callsign report: %s", e)
        return []
    if not isinstance(entries, list):
        return []
    return [
        e
        for e in entries
        if isinstance(e, dict)
        and isinstance(e.get("callsign"), str)
        and now - float(e.get("at", 0)) < within
    ]
