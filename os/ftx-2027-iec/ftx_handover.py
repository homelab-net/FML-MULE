"""Hand the TAK host over to the standby on purpose (FTX experimental, B-26).

For a battery swap or a planned shutdown: nobody waits out the 3 minutes of
silence that a lost host costs, and no new account is left behind.

On the host, as root (``ftx_failover.py handover``, ftx-handover.service):

  1. refuse, and say why, unless this node's LoRa gateway runs and the standby
     asked for the host's copy within STANDBY_S;
  2. write a fresh copy;
  3. let nobody join, and wait until the standby says that it holds the newest
     copy (HOLDS_HEADER, which ftx_replica.py pull sends);
  4. have the gateway say "handover" on LoRa, which the standby acts on at once;
  5. stop when this node steps down for the new host (ftx_failover.py check).

If the standby carries on as before, the host does too, and the setup page says
why. That is safe at any moment: the host goes on serving until it hears a higher
takeover number, and the higher one always wins (BB-68).

What is said to and by the standby stays in /run: monotonic times compare only
within one start, and a new start is a new situation.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ftx_durable import publish_record

#: The standby names the copy it holds in this header when it asks for the
#: host's manifest: the SHA-256 of its snapshot, or NOTHING.
HOLDS_HEADER = "X-FTX-Holds"
NOTHING = "none"
#: What the setup page last heard from the standby (ftx-setup.service's
#: RuntimeDirectory).
HOLDS_FILE = Path("/run/fml-ftx-setup/standby.json")
#: How a handover stands, for the setup page. Written by root.
STATE_FILE = Path("/run/fml-ftx-handover.json")
#: The gateway says "handover" and nothing else while this exists
#: (ftx_render.HANDOVER_FILE).
HANDOVER_FILE = Path("/run/fml-ftx-gw/handover")
SHA256 = re.compile(r"[0-9a-f]{64}")
GATEWAY_UNIT = "ftx-lora-gw.service"
EXPORT_UNIT = "ftx-replica-export.service"
#: Making a copy, or about to (units/ftx-join-copy.service).
COPYING_UNITS = (EXPORT_UNIT, "ftx-join-copy.service")

#: The standby asks every 30 s (units/ftx-replica-pull.timer). Older than this and
#: it is off, out of reach, or on software that does not say what it holds.
STANDBY_S = 120.0
#: How long the standby may take to fetch the copy. Over HaLow one of a few MB takes
#: seconds; one too large for HaLow is never fetched (ftx_uploads.too_large_for).
FETCH_S = 180.0
#: The copy must match in two looks this far apart, once nobody can join.
SETTLE_S = 3.0
LOOK_S = 1.0
#: A standby that still asks for copies this long after the first "handover" has
#: not acted on it. The gateway says it three times in 20 s, the standby looks
#: every 15 s, and it restarted 50 s after it decided (two Pi 4B, 2026-12-26).
DEAF_S = 120.0
#: And in any case. From the decision to phones on the new host took 106 to 135 s
#: on two Pi 4B (2026-12-26), and a start-up check may add a minute.
TAKEN_S = 360.0
#: While a handover has got this far, nobody new may join: only the copy that the
#: standby holds goes with it.
CLOSED = ("matching", "sent")
RUNNING = ("copying", *CLOSED)


class HandoverError(Exception):
    """Why this node goes on as the host, in words for the administrator."""


def _read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _age(record: dict[str, Any], now: float) -> float | None:
    at = record.get("monotonic")
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return None
    age = now - at
    return age if math.isfinite(age) and age >= 0 else None


# --- the standby -------------------------------------------------------------


def held_copy(manifest: Path, archive: Path) -> str:
    """Return the SHA-256 of the copy this standby holds, or NOTHING.

    The archive was checked against it when it arrived, and is again before it is
    restored. Its size tells one that is missing or was cut short.
    """
    record = _read(manifest)
    digest = record.get("sha256")
    try:
        whole = archive.stat().st_size == record.get("size")
    except OSError:
        return NOTHING
    if whole and isinstance(digest, str) and SHA256.fullmatch(digest):
        return digest
    return NOTHING


# --- the setup page ----------------------------------------------------------


def note_standby(
    said: str | None, now: float | None = None, path: Path = HOLDS_FILE
) -> None:
    """Record what the standby says it holds. The caller has checked its token."""
    if said is None or not (said == NOTHING or SHA256.fullmatch(said)):
        return
    at = time.monotonic() if now is None else now
    new = path.with_suffix(".new")
    # A page that cannot write this still gives the standby its copy.
    with contextlib.suppress(OSError):
        new.write_text(json.dumps({"sha256": said, "monotonic": at}) + "\n")
        os.replace(new, path)


def standby(path: Path = HOLDS_FILE, now: float | None = None) -> tuple[str, float]:
    """Return (the copy the standby holds, seconds since it said so)."""
    record = _read(path)
    age = _age(record, time.monotonic() if now is None else now)
    said = record.get("sha256")
    if age is None or not isinstance(said, str):
        return NOTHING, math.inf
    return said, age


def state(path: Path = STATE_FILE, now: float | None = None) -> tuple[str, str]:
    """Return (phase, why) of the last handover since this node started.

    One that ran for longer than it can has died, and holds nobody up.
    """
    record = _read(path)
    age = _age(record, time.monotonic() if now is None else now)
    phase, why = record.get("phase"), record.get("why", "")
    if age is None or not isinstance(phase, str) or not isinstance(why, str):
        return "", ""
    if phase in RUNNING and age > max(FETCH_S, TAKEN_S) + STANDBY_S:
        return "failed", "it stopped part-way"
    return phase, why


def joining_closed(path: Path = STATE_FILE) -> bool:
    """Whether a handover is too far along for someone new to join."""
    return state(path)[0] in CLOSED


def cannot(radio: bool, asked_ago: float) -> str:
    """Return why the host cannot be handed over now, or an empty string."""
    if not radio:
        return (
            "This node has no working Meshtastic radio. The standby hears of a "
            "handover by LoRa"
        )
    if asked_ago > STANDBY_S:
        return (
            "The standby has not asked for this host's copy in the last 2 minutes. "
            "It may be off, out of range or not updated"
        )
    return ""


# --- the host ----------------------------------------------------------------


@dataclass
class Host:
    """What a handover needs from the node; tests replace it."""

    radio: Callable[[], bool]
    copy: Callable[[], None]
    #: The newest copy's SHA-256, or None while one is due or being made.
    newest: Callable[[], str | None]
    standby: Callable[[], tuple[str, float]]
    #: Start or stop saying "handover" on LoRa.
    say: Callable[[bool], None]
    #: Whether this node has begun to step down for the new host.
    stepping_down: Callable[[], bool]
    report: Callable[[str, str], None]
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep


def _wait_for_match(h: Host) -> None:
    """Wait until the standby holds the newest copy and no other is on its way."""
    until = h.clock() + FETCH_S
    matched = 0
    while matched < 2:
        newest = h.newest()
        matched = matched + 1 if newest and h.standby()[0] == newest else 0
        if matched < 2:
            if h.clock() > until:
                raise HandoverError(
                    "The standby did not fetch the newest copy within 3 minutes. "
                    "Its status page says why"
                )
            h.sleep(SETTLE_S)


def _wait_to_be_relieved(h: Host) -> None:
    """Wait until this node steps down, or the standby shows that it will not."""
    sent = h.clock()
    while not h.stepping_down():
        now = h.clock()
        if now - h.standby()[1] > sent + DEAF_S:
            raise HandoverError(
                "The standby did not take over. It may not have heard this node by "
                "LoRa: check the radio on both"
            )
        if now > sent + TAKEN_S:
            raise HandoverError(
                "No new host answered within 6 minutes. Look at the other node"
            )
        h.sleep(LOOK_S)


def hand_over(h: Host) -> None:
    """Hand the host over, or raise HandoverError and go on as before."""
    said = False
    try:
        if why := cannot(h.radio(), h.standby()[1]):
            raise HandoverError(why)
        h.report("copying", "")
        h.copy()
        h.report("matching", "")
        _wait_for_match(h)
        h.report("sent", "")
        said = True
        h.say(True)
        _wait_to_be_relieved(h)
    except BaseException as e:
        if said:
            h.say(False)
        known = isinstance(e, HandoverError)
        h.report("failed", str(e) if known else f"it stopped with {type(e).__name__}")
        raise


def _active(unit: str) -> str:
    # systemctl(1): is-active prints the state; "activating" is a oneshot at work.
    run = subprocess.run(  # noqa: S603 - fixed program, units named here
        ["/usr/bin/systemctl", "is-active", unit],
        capture_output=True,
        text=True,
        check=False,
    )
    return run.stdout.strip()


def _copy() -> None:
    # restart and not start, as in units/ftx-join-copy.service: a copy already
    # being made may be from before the last change.
    try:
        subprocess.run(  # noqa: S603 - fixed program and unit
            ["/usr/bin/systemctl", "restart", EXPORT_UNIT], check=True
        )
    except subprocess.CalledProcessError as e:
        raise HandoverError("This node could not write a fresh copy") from e


def _say(on: bool) -> None:
    if on:
        HANDOVER_FILE.parent.mkdir(parents=True, exist_ok=True)
        HANDOVER_FILE.write_text("")
    else:
        HANDOVER_FILE.unlink(missing_ok=True)


def _report(phase: str, why: str) -> None:
    print(json.dumps({"ev": "handover", "phase": phase, "why": why}), flush=True)
    record = {"phase": phase, "why": why, "monotonic": time.monotonic()}
    publish_record(STATE_FILE, json.dumps(record) + "\n", public=True)


def this_host(
    node: dict[str, Any], manifest: Path, copy_due: Path, role_pending: Path
) -> Host:
    """Return the real node."""

    def newest() -> str | None:
        if copy_due.exists() or any(_active(u) == "activating" for u in COPYING_UNITS):
            return None
        digest = _read(manifest).get("sha256")
        return digest if isinstance(digest, str) else None

    return Host(
        radio=lambda: (
            bool(node.get("lora_device")) and _active(GATEWAY_UNIT) == "active"
        ),
        copy=_copy,
        newest=newest,
        standby=standby,
        say=_say,
        stepping_down=role_pending.exists,
        report=_report,
    )
