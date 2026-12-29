"""Hand the TAK host over to the standby on purpose (FTX experimental, B-26).

For a battery swap or a planned shutdown: nobody waits out the 3 minutes of
silence that a lost host costs, and no new account is left behind.

On the host, as root (``ftx_failover.py handover``, ftx-handover.service):

  1. refuse, and say why, unless this node's LoRa gateway runs and the standby
     asked for the host's copy within STANDBY_S;
  2. close the setup page to every change, new accounts among them, wait for those
     that had begun, and only then write a fresh copy;
  3. wait until the standby says that it holds the newest copy and every file
     people sent (HOLDS_HEADER, which ftx_replica.py pull sends);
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
import hashlib
import json
import math
import os
import re
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

import ftx_uploads
from ftx_durable import publish_record

#: The standby names what it holds in this header when it asks for the host's
#: manifest: NOTHING, or the SHA-256 of its snapshot, the SHA-256 of its list of
#: uploaded files (NOTHING without one) and how many of those it still lacks.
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
#: Exists while someone's change on the setup page is being made (Changes).
CHANGING_FILE = Path("/run/fml-ftx-setup/changing")
SHA256 = re.compile(r"[0-9a-f]{64}")
HOLDS = re.compile(rf"({SHA256.pattern}) ({NOTHING}|{SHA256.pattern}) ([0-9]{{1,6}})")
GATEWAY_UNIT = "ftx-lora-gw.service"
EXPORT_UNIT = "ftx-replica-export.service"
#: Making a copy, or about to (units/ftx-join-copy.service).
COPYING_UNITS = (EXPORT_UNIT, "ftx-join-copy.service")
#: Carries out what the setup page asked for.
APPLY_UNIT = "ftx-maps-apply.service"

#: The standby asks every 30 s (units/ftx-replica-pull.timer). Older than this and
#: it is off, out of reach, or on software that does not say what it holds.
STANDBY_S = 120.0
#: How long a change that had begun may take to finish: adding a full list of
#: people takes the longest.
CHANGES_S = 120.0
#: How long the standby may take to fetch the copy. Over HaLow one of a few MB takes
#: seconds; one too large for HaLow is never fetched (ftx_uploads.too_large_for).
FETCH_S = 180.0
#: The copy must match in two looks this far apart, once nothing can change.
SETTLE_S = 3.0
LOOK_S = 1.0
#: A standby that still asks for copies this long after the first "handover" has
#: not acted on it. The gateway says it three times in 20 s, the standby looks
#: every 15 s, and it restarted 50 s after it decided (two Pi 4B, 2026-12-26).
DEAF_S = 120.0
#: And in any case. From the decision to phones on the new host took 106 to 135 s
#: on two Pi 4B (2026-12-26), and a start-up check may add a minute.
TAKEN_S = 360.0
#: Meanwhile the setup page takes no change: only what the standby holds goes along.
RUNNING = ("copying", "matching", "sent")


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


def list_digest(out: Path) -> str:
    """Return the SHA-256 of the list of uploaded files in ``out``, or NOTHING."""
    try:
        return hashlib.sha256((out / ftx_uploads.LIST).read_bytes()).hexdigest()
    except OSError:
        return NOTHING


def held(manifest: Path, archive: Path) -> str:
    """Return what this standby holds, for HOLDS_HEADER.

    The archive was checked against its SHA-256 when it arrived, and is again before
    it is restored. Its size tells one that is missing or was cut short.
    """
    record = _read(manifest)
    digest = record.get("sha256")
    try:
        whole = archive.stat().st_size == record.get("size")
    except OSError:
        return NOTHING
    if not whole or not isinstance(digest, str) or not SHA256.fullmatch(digest):
        return NOTHING
    out = manifest.parent
    return f"{digest} {list_digest(out)} {ftx_uploads.left(out)}"


# --- the setup page ----------------------------------------------------------


class Changes:
    """Marks the changes under way on the setup page, and refuses new ones.

    The mark comes first and the look at the handover second. The handover says
    that it has begun first and looks for the mark second. So one of the two
    always sees the other, and no change falls between a copy and its transfer.
    """

    def __init__(self, mark: Path = CHANGING_FILE, state: Path = STATE_FILE) -> None:
        """Begin with nothing under way."""
        self.mark, self.state = mark, state
        self.lock, self.count = threading.Lock(), 0

    @contextlib.contextmanager
    def one(self) -> Iterator[bool]:
        """Make one change if this yields True."""
        # A page that cannot leave the mark goes on: without its folder there is no
        # word from a standby either, and no handover.
        with self.lock, contextlib.suppress(OSError):
            self.count += 1
            self.mark.touch()
        try:
            yield not under_way(self.state)
        finally:
            with self.lock:
                self.count -= 1
                if not self.count:
                    self.mark.unlink(missing_ok=True)


class Standby(NamedTuple):
    """What the standby last said it holds, and how many seconds ago."""

    copy: str
    uploads: str
    missing: int
    age: float


def note_standby(
    said: str | None, now: float | None = None, path: Path = HOLDS_FILE
) -> None:
    """Record what the standby says it holds. The caller has checked its token."""
    got = HOLDS.fullmatch(said or "")
    if said != NOTHING and not got:
        return
    copy, uploads, missing = got.groups() if got else (NOTHING, NOTHING, "0")
    record = {
        "copy": copy,
        "uploads": uploads,
        "missing": int(missing),
        "monotonic": time.monotonic() if now is None else now,
    }
    new = path.with_suffix(".new")
    # A page that cannot write this still gives the standby its copy.
    with contextlib.suppress(OSError):
        new.write_text(json.dumps(record) + "\n")
        os.replace(new, path)


def standby(path: Path = HOLDS_FILE, now: float | None = None) -> Standby:
    """Return what the standby last said it holds."""
    record = _read(path)
    age = _age(record, time.monotonic() if now is None else now)
    copy, uploads = record.get("copy"), record.get("uploads")
    missing = record.get("missing")
    if (
        age is None
        or not isinstance(copy, str)
        or not isinstance(uploads, str)
        or type(missing) is not int
    ):
        return Standby(NOTHING, NOTHING, 0, math.inf)
    return Standby(copy, uploads, missing, age)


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


def under_way(path: Path = STATE_FILE) -> bool:
    """Whether this host is being handed over now."""
    return state(path)[0] in RUNNING


def cannot(radio: bool, asked_ago: float) -> str:
    """Return why the host cannot be handed over now, or an empty string."""
    if not radio:
        return (
            "This MULE has no working Meshtastic radio. The backup MULE hears of a "
            "handover by LoRa"
        )
    if asked_ago > STANDBY_S:
        return (
            "The backup MULE has not asked for this MULE's copy in the last 2 minutes. "
            "It may be off, out of range or not updated"
        )
    return ""


# --- the host ----------------------------------------------------------------


@dataclass
class Host:
    """What a handover needs from the node; tests replace it."""

    radio: Callable[[], bool]
    #: Whether a change on the setup page is still being made.
    changing: Callable[[], bool]
    copy: Callable[[], None]
    #: The SHA-256 of the newest copy and of its list of uploaded files, or None
    #: while a copy is due or being made.
    newest: Callable[[], tuple[str, str] | None]
    standby: Callable[[], Standby]
    #: Start or stop saying "handover" on LoRa.
    say: Callable[[bool], None]
    #: Whether this node has begun to step down for the new host.
    stepping_down: Callable[[], bool]
    report: Callable[[str, str], None]
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep


def _wait_for_changes(h: Host) -> None:
    """Wait for the changes that had begun before the setup page closed."""
    until = h.clock() + CHANGES_S
    while h.changing():
        if h.clock() > until:
            raise HandoverError(
                "A change on the setup page was still being made after 2 minutes. "
                "Try again when it is done"
            )
        h.sleep(LOOK_S)


def _wait_for_match(h: Host) -> None:
    """Wait until the standby holds the newest copy and no other is on its way."""
    until = h.clock() + FETCH_S
    matched = 0
    while matched < 2:
        newest, has = h.newest(), h.standby()
        same = newest == (has.copy, has.uploads)
        matched = matched + 1 if same and not has.missing else 0
        if matched < 2:
            if h.clock() > until:
                if same and has.missing:
                    raise HandoverError(
                        f"{has.missing} files that people sent have not reached the "
                        "backup MULE. Files over 50 MB need the Wi-Fi mesh or a cable "
                        "between the MULEs"
                    )
                raise HandoverError(
                    "The backup MULE did not fetch the newest copy within 3 minutes. "
                    "Its status page says why"
                )
            h.sleep(SETTLE_S)


def _wait_to_be_relieved(h: Host) -> None:
    """Wait until this node steps down, or the standby shows that it will not."""
    sent = h.clock()
    while not h.stepping_down():
        now = h.clock()
        if now - h.standby().age > sent + DEAF_S:
            raise HandoverError(
                "The backup MULE did not take over. It may not have heard this MULE by "
                "LoRa: check the radio on both"
            )
        if now > sent + TAKEN_S:
            raise HandoverError(
                "No new main MULE answered within 6 minutes. Look at the other MULE"
            )
        h.sleep(LOOK_S)


def hand_over(h: Host) -> None:
    """Hand the host over, or raise HandoverError and go on as before."""
    said = False
    try:
        if why := cannot(h.radio(), h.standby().age):
            raise HandoverError(why)
        h.report("copying", "")
        _wait_for_changes(h)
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
        raise HandoverError("This MULE could not write a fresh copy") from e


def _say(on: bool) -> None:
    if on:
        HANDOVER_FILE.parent.mkdir(parents=True, exist_ok=True)
        HANDOVER_FILE.write_text("")
    else:
        HANDOVER_FILE.unlink(missing_ok=True)


def report(phase: str, why: str) -> None:
    """Say how the handover stands, in the log and to the setup page."""
    print(json.dumps({"ev": "handover", "phase": phase, "why": why}), flush=True)
    record = {"phase": phase, "why": why, "monotonic": time.monotonic()}
    publish_record(STATE_FILE, json.dumps(record) + "\n", public=True)


def this_host(
    node: dict[str, Any],
    manifest: Path,
    copy_due: Path,
    role_pending: Path,
    asked: Callable[[], bool],
) -> Host:
    """Return the real node. ``asked`` tells a request that waits for the root step."""

    def newest() -> tuple[str, str] | None:
        if copy_due.exists() or any(_active(u) == "activating" for u in COPYING_UNITS):
            return None
        digest = _read(manifest).get("sha256")
        if not isinstance(digest, str):
            return None
        return digest, list_digest(manifest.parent)

    def changing() -> bool:
        # In the order in which a change passes through them.
        return CHANGING_FILE.exists() or asked() or _active(APPLY_UNIT) == "activating"

    return Host(
        radio=lambda: (
            bool(node.get("lora_device")) and _active(GATEWAY_UNIT) == "active"
        ),
        changing=changing,
        copy=_copy,
        newest=newest,
        standby=standby,
        say=_say,
        stepping_down=role_pending.exists,
        report=report,
    )
