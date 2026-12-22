#!/usr/bin/env python3
"""Keep a week of each node's temperature, power warnings, speed and load.

EXPERIMENTAL TRACK (docs/experiments/ftx-2027-iec/). Program Owner, 2026-12-22: "Do
we have scripts to monitor thermal and power for the Pi?" The status page shows how a
node is now (ftx_status.py); this keeps what happened while nobody looked.

Usage: ftx_heat.py log  [--out DIR]   add one line (ftx-heat.timer, every minute)
       ftx_heat.py show [--out DIR]   print one line for each day

One CSV file a day, the newest KEEP_DAYS kept, about 60 KB each. A Pi 4 measures no
current: it says that its supply was too weak, not how much power it draws or how
much a battery has left.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

OUT = Path("/var/lib/fml-ftx/heat")
VCGENCMD = "/usr/bin/vcgencmd"
HEADER = "time,temp_c,throttled,mhz,load"
COLUMNS = HEADER.count(",") + 1
KEEP_DAYS = 7
DAY_FILE = re.compile(r"\d{4}-\d\d-\d\d\.csv")
#: Raspberry Pi documentation, "vcgencmd", get_throttled: bit 0 "Undervoltage
#: detected", 1 "Arm frequency capped", 2 "Currently throttled", 3 "Soft temperature
#: limit active".
WEAK_POWER = 0x1
SLOWED = 0xE


def read(path: Path) -> str:
    """Return a kernel file's text, or "" on a board without it."""
    try:
        return path.read_text("utf-8").strip()
    except OSError:
        return ""


def ask_throttled() -> str | None:
    """Return what ``vcgencmd get_throttled`` says, or None where it cannot run."""
    try:
        r = subprocess.run(  # noqa: S603 (fixed argv, no shell)
            [VCGENCMD, "get_throttled"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout


def throttled(text: str | None) -> str:
    """Return the power and heat flags as hex, or "" when they cannot be read."""
    found = re.fullmatch(r"throttled=(0x[0-9a-fA-F]+)", (text or "").strip())
    return found[1] if found else ""


def line(now: float, root: Path, ask: Callable[[], str | None]) -> str:
    """Return one reading; what cannot be read is left empty."""
    temp = read(root / "sys/class/thermal/thermal_zone0/temp")
    khz = read(root / "sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
    load = read(root / "proc/loadavg").split(" ")[0]
    return ",".join(
        [
            datetime.fromtimestamp(now, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            f"{int(temp) / 1000:.1f}" if temp.isdigit() else "",
            throttled(ask()),
            str(int(khz) // 1000) if khz.isdigit() else "",
            load,
        ]
    )


def days(out: Path) -> list[Path]:
    """Return the day files, oldest first; anything else in out is left alone."""
    return sorted(p for p in out.glob("*.csv") if DAY_FILE.fullmatch(p.name))


def log(
    out: Path = OUT,
    now: float | None = None,
    root: Path = Path("/"),
    ask: Callable[[], str | None] = ask_throttled,
) -> Path:
    """Add one reading to its day's file, and drop the files past KEEP_DAYS."""
    now = datetime.now(UTC).timestamp() if now is None else now
    text = line(now, root, ask)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{text[:10]}.csv"
    new = not path.exists()
    with path.open("a", encoding="utf-8") as f:
        f.write((HEADER + "\n" if new else "") + text + "\n")
    for old in days(out)[:-KEEP_DAYS]:
        old.unlink()
    return path


def summary(out: Path = OUT) -> list[str]:
    """Return one line for each day: its hottest minute and how often it slowed."""
    lines = []
    for path in days(out):
        rows = [r.split(",") for r in path.read_text("utf-8").splitlines()[1:]]
        # A power loss can cut the last line short.
        rows = [r for r in rows if len(r) == COLUMNS]
        if not rows:
            continue
        flags = [int(r[2], 16) for r in rows if r[2]]
        hot = max((r for r in rows if r[1]), key=lambda r: float(r[1]), default=None)
        hottest = f"hottest {hot[1]} C at {hot[0][11:16]}" if hot else "no temperature"
        lines.append(
            f"{path.stem}: {len(rows)} readings, {hottest}, "
            f"{sum(bool(b & SLOWED) for b in flags)} slowed down, "
            f"{sum(bool(b & WEAK_POWER) for b in flags)} with weak power"
        )
    return lines


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("action", choices=("log", "show"))
    p.add_argument("--out", type=Path, default=OUT)
    a = p.parse_args(argv)
    if a.action == "log":
        log(a.out)
    else:
        print("\n".join(summary(a.out)) or "no readings yet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
