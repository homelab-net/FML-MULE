#!/usr/bin/env python3
"""Set the TAK host's clock from the phones' clocks when nothing better has.

Usage: ftx_clock.py run [--samples PATH] [--state PATH]
       ftx_clock.py set-offset SECONDS [--state PATH]
       ftx_clock.py save | follow

FTX 2027 only. Program Owner, 2026-12-18: "For time we should have a mesh
sync or leverage the accurate clocks on EUDs", in place of buying clock
modules. The mesh sync already exists: every other node follows the host with
chrony over the mesh (templates/chrony-access.conf). What the host lacked was a
true time of its own once it has no internet, because a Pi 4 has no
battery-backed clock and boots at its last saved time.

Two sources set it, and nothing else:

- ``run`` (a timer, every minute): the TAK clients' own positions. ATAK and
  iTAK stamp each position with the phone's clock, which the phone keeps from
  the cellular network or GPS. The LoRa gateway, a TAK client on the host,
  records each phone's offset from the host's clock as the position arrives
  (``--clock-samples``). This acts only while the host has no network time, and
  only when at least ``MIN_PHONES`` phones agree within ``AGREE_S``. Once the
  clock is set, the same phones keep checking it: more than ``DRIFT_S`` off on
  ``DRIFT_CHECKS`` runs in a row sets it again (Program Owner, 2026-12-19: "We
  can use phones to hard check drifts and reset as needed").
  With only one or two phones it still sets the clock once after a start, and only
  forward (``from_few``; Program Owner, 2026-12-22: "Can we have the mules auto fix
  their time").
- ``set-offset`` (the setup page's "Set the clock from this phone", run by the
  root step): one signed-in administrator's phone, offered while too few phones
  are connected to check the clock. Deliberate, so one source is enough.
- ``save`` (``ftx-clock-save.timer``, on every node): keep the time systemd starts
  from current, so a restart without internet loses a minute, not hours.
- ``follow`` (the same timer; it acts only on a node that follows a host): start again
  with the host's clock when chrony has stopped believing it (BB-95).

The safe fallback is to change nothing: with no network time, no phone that shows
it to be behind and no administrator step, the clock stays where it is, the
status page says it is not confirmed, and the guide's manual step (section 6)
still works. It never acts on a time before this software existed.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

#: Written by the LoRa gateway on the host: {uid: {"offset": s, "at": epoch}}.
#: In /run, so a restart forgets it: an offset read before a restart says nothing
#: about the clock the node starts with. On 2026-12-19 the host took readings
#: from before its restart, went 85 s the wrong way and kept that time.
SAMPLES = Path("/run/fml-ftx-gw/clock-samples.json")
#: What this decided last, for the status page. In /run, so a reboot forgets
#: that the clock was set: a Pi 4 boots at its last saved time again.
STATE = Path("/run/fml-ftx/clock.json")
CHRONYC = "/usr/bin/chronyc"
#: systemd sets the clock to this file's time at start when the clock is behind
#: it. Its own time service kept the file current; chrony replaced that, and a
#: Pi 4 then came back hours slow after each restart (bench bug BB-1).
SAVED_TIME = Path("/var/lib/systemd/timesync/clock")
#: What can confirm the clock.
CONFIRMED = frozenset({"network", "phones", "administrator"})

#: Phones that must agree before their time is used to move the clock back, or to
#: move it once it is set. One phone with a wrong clock, or one participant who sets
#: theirs wrong on purpose, cannot; two could outvote a third, so three agree out of
#: any number.
MIN_PHONES = 3
#: Readings each phone needs before one or two phones set the clock (from_few).
FEW_READINGS = 3
#: The furthest forward one or two phones set it. A node starts at its last saved
#: time, so it is behind by as long as it was off: more than any storage before the
#: exercise, and less than a phone whose year is wrong.
FEW_LIMIT_S = 60 * 86400
#: How close the phones must be to their median. Phone clocks from the network
#: or GPS agree to well under a second; positions reach the host over Wi-Fi in
#: well under one more. Larger, and a phone set by hand could pass.
AGREE_S = 2.0
#: Below this the host is left to chrony. chronyc(1) on settime: times "are
#: parsed by getdate", which is precise to one second, so a smaller step is
#: noise.
STEP_S = 2.0
#: How far off its host a node is before it starts afresh with it: chrony steps at 1 s
#: (templates/chrony-access.conf), so a node that follows is never this far off.
FOLLOW_S = 1.0
#: Once set, the clock is corrected only when the phones put it further off than
#: this, on this many runs (minutes) in a row: one late or odd reading must not
#: move a running exercise's clock. The limit is ftx_status.CLOCK_DIFFERS_S,
#: where the status page turns bad.
DRIFT_S = 5.0
DRIFT_CHECKS = 3
#: A sample older than this was taken against a clock that may since have
#: moved, so it is not used.
SAMPLE_AGE_S = 600
#: The same floor the status page uses (ftx_status.EARLIEST_PLAUSIBLE).
EARLIEST_PLAUSIBLE = datetime(2026, 12, 1, tzinfo=UTC).timestamp()
#: chronyc(1), tracking: "If the reference ID is 7F7F0101 and there is no name
#: or IP address, it means the computer is not synchronised to any external
#: source and that you have the local mode operating". The host runs local mode
#: (templates/chrony-authority.conf). 00000000 is chrony before any source.
LOCAL_REFIDS = frozenset({"7F7F0101", "00000000"})


@dataclass(frozen=True)
class Decision:
    """What to do with the host's clock, and why, in words for the status page."""

    action: str  # "keep", "confirm" (right already) or "step"
    reason: str
    offset: float | None = None
    phones: int = 0


def decide(
    samples: dict[str, dict[str, float]],
    now: float,
    network: bool | None,
    already_set: bool,
) -> Decision:
    """Decide from the phones' offsets whether to step the host's clock."""
    if network:
        return Decision("keep", "network time")
    if already_set:
        return Decision("keep", "set since this boot")
    fresh = [
        float(s["offset"])
        for s in samples.values()
        if 0 <= now - float(s.get("at", 0)) <= SAMPLE_AGE_S
    ]
    if len(fresh) < MIN_PHONES:
        return Decision(
            "keep", f"not confirmed: {len(fresh)} of {MIN_PHONES} phones heard", None
        )
    middle = statistics.median(fresh)
    agree = [o for o in fresh if abs(o - middle) <= AGREE_S]
    if len(agree) < MIN_PHONES:
        return Decision(
            "keep", f"not confirmed: phones disagree ({len(agree)} agree)", None
        )
    offset = statistics.median(agree)
    if now + offset < EARLIEST_PLAUSIBLE:
        return Decision("keep", "not confirmed: phones' time is implausible", None)
    if abs(offset) < STEP_S:
        return Decision("confirm", "matches the phones", offset, len(agree))
    return Decision("step", "set from the phones", offset, len(agree))


def from_few(samples: dict[str, dict[str, Any]], now: float) -> Decision | None:
    """Decide from one or two phones, for a clock nothing has set since the start.

    A node without a clock battery starts behind, never ahead, so a few phones may
    move it forward only. A phone's position that arrives late makes the phone look
    behind, so a phone that is ahead is not merely late. Three phones that agree, or
    the administrator, can still correct what this sets.
    """
    fresh = [
        s for s in samples.values() if 0 <= now - float(s.get("at", 0)) <= SAMPLE_AGE_S
    ]
    if not 0 < len(fresh) < MIN_PHONES:
        return None
    offsets = [float(s["offset"]) for s in fresh]
    if max(offsets) - min(offsets) > AGREE_S:
        return None
    # The later of two is right: the other's position took longer to arrive.
    offset, heard = max(offsets), "one phone" if len(fresh) == 1 else "two phones"
    if now + offset < EARLIEST_PLAUSIBLE or offset > FEW_LIMIT_S:
        return None
    if abs(offset) < STEP_S:
        return Decision("confirm", f"matches {heard}", offset, len(fresh))
    if offset < 0:
        return None
    return Decision("step", f"set from {heard}", offset, len(fresh))


def steady(samples: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Return the phones heard often enough to be here now.

    On connecting, the TAK server repeats the last position of people who are away.
    Each comes once, with an old time, and must not outvote the phones that are here.
    """
    return {
        uid: s
        for uid, s in samples.items()
        if int(s.get("readings", 0)) >= FEW_READINGS
    }


def network_time(tracking_csv: str) -> bool | None:
    """Whether chrony follows a real time source, from ``chronyc -c tracking``.

    chronyc(1): "-c This option enables printing of reports in a
    comma-separated values (CSV) format." The first field is the reference ID
    and the 14th the leap status, "which can be Normal, Insert second, Delete
    second or Not synchronised". None when the output cannot be read.
    """
    fields = tracking_csv.strip().split(",")
    if len(fields) < 14:
        return None
    if fields[0].upper() in LOCAL_REFIDS:
        return False
    return fields[13] != "Not synchronised"


def settime_command(target: float) -> list[str]:
    """Build the chronyc command that sets the clock to ``target`` (epoch s).

    chronyc(1): "The settime command allows the current time to be entered
    manually, if this option has been configured into chronyd. (It can be
    configured either with the manual directive in the configuration file, or
    with the manual command of chronyc.)" The host's chrony.conf has
    ``manual``. Local time, as the guide's own manual step uses.
    """
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(round(target)))
    return [CHRONYC, "settime", stamp]


def set_clock(target: float, execute: Callable[[list[str]], int]) -> bool:
    """Set the clock to ``target``; True if chrony took it.

    chrony compares each settime with the ones before it and corrects the
    clock's rate to fit. The offsets given here are not a measure of the rate:
    on 2026-12-19 a second setting in one run made chrony correct by 500000 ppm,
    and the host gained 7 s a minute. "manual reset" forgets the earlier ones.
    """
    if execute([CHRONYC, "manual", "reset"]) != 0:
        return False
    return execute(settime_command(target)) == 0


def read_json(path: Path) -> dict:
    """Read a JSON object from ``path``; empty when missing or unreadable."""
    try:
        value = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def since_set(samples: dict, set_mono: object) -> dict:
    """Return each phone's best reading since the clock was last set.

    Readings from before compare a phone with the clock as it was. They are told
    apart by the time since boot, which setting the clock does not move.

    A position that arrives late makes its phone look behind, never ahead, so
    the largest offset is the one with the least delay. On the bench
    (2026-12-19) twelve phones connecting at once read 6 s behind, all agreeing.
    """
    after = float(set_mono) if isinstance(set_mono, int | float) else -1.0
    out = {}
    for uid, s in samples.items():
        recent = s.get("recent") or [[s.get("offset"), s.get("mono", 0.0)]]
        offsets = [float(offset) for offset, mono in recent if mono > after]
        if offsets:
            out[uid] = {**s, "offset": max(offsets), "readings": len(offsets)}
    return out


def correct_drift(
    samples: dict[str, dict[str, float]], now: float, earlier: int
) -> tuple[Decision | None, int]:
    """Check a clock already set; return a correction if due, and the count."""
    seen = decide(samples, now, network=False, already_set=False)
    if seen.action != "step" or seen.offset is None or abs(seen.offset) <= DRIFT_S:
        return None, 0
    if earlier + 1 < DRIFT_CHECKS:
        return None, earlier + 1
    reason = f"corrected by {seen.offset:+.0f} s from the phones"
    return Decision("step", reason, seen.offset, seen.phones), 0


def phones_offset(samples: dict[str, dict[str, float]], now: float) -> float | None:
    """Return how far ahead enough agreeing phones are, or None."""
    d = decide(samples, now, network=False, already_set=False)
    return d.offset


def save_time(path: Path, now: float, confirmed: bool) -> bool:
    """Keep the time systemd starts from current; True if it was written.

    A clock behind the file may be wrong, so it does not move the file back
    unless something confirmed it. After a start the clock is unconfirmed
    again: this is only a better first guess.
    """
    try:
        if now <= path.stat().st_mtime and not confirmed:
            return False
    except FileNotFoundError:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o644)
    os.utime(path, (now, now))
    return True


def write_state(
    path: Path,
    decision: Decision,
    source: str,
    now: float,
    phones: float | None = None,
    drift_checks: int = 0,
    network: bool | None = None,
) -> None:
    """Record what was decided, for the status page and the next run."""
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = read_json(path)
    set_at, set_mono = previous.get("set_at"), previous.get("set_mono")
    if decision.action in {"step", "confirm"}:
        set_at = int(now)
    if decision.action == "step":
        set_mono = time.monotonic()
    body = asdict(decision) | {
        "source": source,
        "checked_at": int(now),
        "set_at": set_at,
        "set_mono": set_mono,
        "phones_offset": phones,
        "drift_checks": drift_checks,
        # Whether chrony still follows network time; ``source`` outlives it.
        # chrony gives a lost source up only once its error has grown past the
        # local mode's, so this can stay true for a long time after the link went.
        "network": network,
    }
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(body), "utf-8")
    os.replace(tmp, path)


def run(
    samples: Path,
    state: Path,
    tracking: Callable[[], str],
    execute: Callable[[list[str]], int],
    now: Callable[[], float] = time.time,
) -> Decision:
    """One timer run: read, decide, step if decided, record."""
    previous = read_json(state)
    # A clock that network time, phones or the administrator set this boot is
    # left to chrony, unless the phones keep saying it is wrong.
    already = previous.get("source") in CONFIRMED
    network = network_time(tracking())
    held = since_set(read_json(samples), previous.get("set_mono"))
    d, checks = decide(held, now(), network, already), 0
    if network is False and not already and d.action == "keep":
        d = from_few(steady(held), now()) or d
    if already and not network:
        due, checks = correct_drift(held, now(), int(previous.get("drift_checks") or 0))
        d = due or d
    if d.action == "step" and d.offset is not None:
        if not set_clock(now() + d.offset, execute):
            d = Decision("keep", "not confirmed: chrony refused the time", None)
    if d.action in {"step", "confirm"}:
        source = "phones"
    elif d.reason == "network time":
        source = "network"
    else:
        source = str(previous.get("source", "none")) if already else "none"
    # Against the clock as it is now: after a step the old samples mean nothing.
    differ = None if d.action == "step" else phones_offset(held, now())
    write_state(state, d, source, now(), differ, checks, network)
    return d


def follow(sources_csv: str, execute: Callable[[list[str]], int]) -> bool:
    """Take the host's time afresh if chrony refuses it; True if it was asked to.

    When the phones correct the host by minutes, a node that already followed it sees
    one source that jumped. chrony then marks it "~", too variable, and stays behind
    for minutes (two Pi 4s, 2026-12-22: 140 s behind). "reset sources" is for
    measurements "known to be no longer valid or accurate" (chronyc(1)): it drops them.
    The new ones agree, and "makestep" steps the clock: 4 s on the bench.

    Only for a node with one source, its host, that answered the last time.
    """
    lines = sources_csv.strip().splitlines()
    fields = lines[0].split(",") if len(lines) == 1 else []
    try:
        state, reach, off = fields[1], int(fields[5], 8), abs(float(fields[7]))
    except (IndexError, ValueError):
        return False
    if state == "*" or not reach & 1 or off <= FOLLOW_S:
        return False
    if execute([CHRONYC, "reset", "sources"]) != 0:
        return False
    return execute([CHRONYC, "burst", "4/4"]) == 0


def set_offset(
    offset: float,
    state: Path,
    execute: Callable[[list[str]], int],
    now: Callable[[], float] = time.time,
) -> Decision:
    """Set the clock from the administrator's phone (the setup page)."""
    if now() + offset < EARLIEST_PLAUSIBLE:
        d = Decision("keep", "refused: that phone's time is implausible", None)
        write_state(state, d, str(read_json(state).get("source", "none")), now())
        return d
    if not set_clock(now() + offset, execute):
        d = Decision("keep", "not set: chrony refused the time", None)
        write_state(state, d, str(read_json(state).get("source", "none")), now())
        return d
    d = Decision("step", "set by the administrator", offset, 1)
    write_state(state, d, "administrator", now())
    return d


def _execute(cmd: list[str]) -> int:
    return subprocess.run(cmd, check=False, timeout=30).returncode  # noqa: S603


def _report(name: str) -> str:
    r = subprocess.run(  # noqa: S603 - fixed program
        [CHRONYC, "-c", name],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    return r.stdout if r.returncode == 0 else ""


def _tracking() -> str:
    return _report("tracking")


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("command", choices=["run", "set-offset", "save", "follow"])
    p.add_argument("offset", nargs="?", type=float)
    p.add_argument("--samples", type=Path, default=SAMPLES)
    p.add_argument("--state", type=Path, default=STATE)
    a = p.parse_args(argv)
    if a.command == "save":
        confirmed = (
            read_json(a.state).get("source") in CONFIRMED
            or network_time(_tracking()) is True
        )
        save_time(SAVED_TIME, time.time(), confirmed)
        return 0
    if a.command == "follow":
        if follow(_report("sources"), _execute):
            print("clock: the host's time changed, starting again with it")
        return 0
    if a.command == "set-offset":
        if a.offset is None:
            p.error("set-offset needs SECONDS")
        d = set_offset(a.offset, a.state, _execute)
    else:
        d = run(a.samples, a.state, _tracking, _execute)
    print(f"clock: {d.reason}")
    return 0 if d.action != "keep" or not d.reason.startswith("refused") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
