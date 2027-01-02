"""What the standby says about a takeover on its own status page (B-116).

EXPERIMENTAL TRACK (``docs/experiments/ftx-2027-iec/``). The standby cannot check
who signs in without the TAK server, so it shows no names and no positions. It can
say whether it still hears the main MULE, whether it could take over, and how old its
copy is. ftx_failover.py decides; this only reads what that reads.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import ftx_failover
import ftx_replica

#: A copy is made every 5 minutes. Older than this, several were missed.
COPY_OLD_S = 20 * 60.0
NOT_HERE = (
    "can't be shown until the takeover finishes. Use the paper roster and voice radio"
)

Rows = list[dict[str, str]]


def minutes(seconds: float) -> str:
    """Write a time in minutes."""
    return "less than 1 min" if seconds < 60 else f"{int(seconds // 60)} min"


def copy_of(replica: Path, now: float) -> tuple[int | None, float | None]:
    """Return the takeover number and age of the copy; None when there is none."""
    if not (replica / ftx_replica.SNAPSHOT).exists():
        return None, None
    try:
        record = json.loads((replica / ftx_replica.MANIFEST).read_text("utf-8"))
        number, created = ftx_replica.snapshot_order(record)
    except (OSError, ValueError):
        return None, None
    # Another MULE made it, by its own clock: a later time than now is not an age.
    return number, now - created if created <= now + 60 else None


def heard(heartbeat: dict[str, Any] | None, mono: float) -> dict[str, str]:
    """Say when the main MULE was last heard on LoRa."""
    label = "Main MULE heard on LoRa"
    age = ftx_failover.elapsed(mono, (heartbeat or {}).get("heard_monotonic"))
    if age is None:
        return {
            "label": label,
            "state": "unknown",
            "note": "not since this MULE started, so it can't take over yet",
        }
    state = "ok" if age < ftx_failover.SILENCE_S else "bad"
    return {"label": label, "state": state, "note": f"{minutes(age)} ago"}


def able(
    heartbeat: dict[str, Any] | None,
    listening: float | None,
    number: int | None,
    age: float | None,
) -> dict[str, str]:
    """Say whether this MULE could take over now, or the first reason it could not."""
    row = {"label": "Able to take over", "state": "bad"}
    if number is None:
        return {**row, "note": "it has no copy of the main MULE yet"}
    if listening is None:
        return {**row, "note": "its LoRa program is not running"}
    if heartbeat is None:
        return {**row, "note": "it has not heard the main MULE on LoRa yet"}
    if heartbeat.get("epoch") != number:
        return {**row, "note": "its copy is from before the last takeover"}
    if age is None:
        return {**row, "state": "unknown", "note": "the age of its copy is not known"}
    made = f"from a copy made {minutes(age)} ago"
    if age > COPY_OLD_S:
        return {**row, "note": f"only {made}: what came later would be missing"}
    return {**row, "state": "ok", "note": made}


def next_step(
    heartbeat: dict[str, Any] | None,
    down_since: float | None,
    listening: float | None,
    ready: bool,
    mono: float,
) -> dict[str, str]:
    """Say what happens next while the main MULE cannot be reached."""
    label = "Takeover"
    if not ready:
        note = "it will not happen by itself. Bring the main MULE back"
        return {"label": label, "state": "bad", "note": note}
    silent = ftx_failover.elapsed(mono, (heartbeat or {}).get("heard_monotonic"))
    if silent is not None and silent < ftx_failover.SILENCE_S / 2:
        note = "not now: the main MULE is still heard on LoRa"
        return {"label": label, "state": "unknown", "note": note}
    left = ftx_failover.time_left(mono, down_since, heartbeat, listening)
    if left is None:
        note = "when it starts is not known"
    else:
        # It restarts as the host then, which takes a few minutes more.
        note = f"starts in about {minutes(left + 59)} if the main MULE stays silent"
    return {"label": label, "state": "unknown", "note": note}


def rows(
    unreachable: bool,
    *,
    state: Path = ftx_failover.STATE,
    heartbeat_file: Path = ftx_failover.HEARTBEAT_FILE,
    outage_file: Path = ftx_failover.FAILOVER_STATE,
    listening: float | None = None,
) -> Rows:
    """Return the standby's rows for its status page."""
    mono, heartbeat = time.monotonic(), ftx_failover.read_json(heartbeat_file)
    if heartbeat is not None and not ftx_failover.valid_heartbeat(heartbeat):
        heartbeat = None
    number, age = copy_of(state / "replica", time.time())
    could = able(heartbeat, listening, number, age)
    out = [heard(heartbeat, mono), could]
    if unreachable:
        since = (ftx_failover.read_json(outage_file) or {}).get("halow_down_since")
        ready = number is not None and heartbeat is not None and listening is not None
        ready = ready and heartbeat["epoch"] == number
        out = [
            next_step(heartbeat, since, listening, ready, mono),
            {"label": "People and emergencies", "state": "unknown", "note": NOT_HERE},
            *out,
        ]
    return out
