#!/usr/bin/env python3
"""Rebuild and rerun the HaLow rate-control simulation (SIMULATED, not RF).

Fetches Morse Micro's driver at the commit the HAT bundle pins
(os/ftx-2027-iec/halow-hat/build-bundle.sh), compiles its rate control
(mmrc.c, unmodified) with the user-space shim beside this script, links the
harness beside this script, and sweeps operating width, signal, fading and
the driver's mcs10_mode. Prints the median goodput table the record cites.

Needs git, gcc and network access to github.com. Writes only to a temporary
directory.

    python3 docs/evidence/TBR-RF-02/2026-12-20-halow-width-rate-control-sim.py
"""

from __future__ import annotations

import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
STEM = "2026-12-20-halow-width-rate-control-sim"
REPO = HERE.parents[2]
BUNDLE = REPO / "os/ftx-2027-iec/halow-hat/build-bundle.sh"
DRIVER = "https://github.com/MorseMicro/morse_driver"
WIDTHS = (1, 2, 4, 8)
SNRS = (-4, -2, 0, 2, 4, 6, 8, 10, 14, 18, 22, 26, 30)
FADES = (0, 3)
MCS10 = ((0, "off"), (2, "auto"), (3, "forced"))
SEEDS = (1, 2, 3)


def pinned_commit() -> str:
    """Return the driver commit the HAT bundle builds."""
    m = re.search(r"^DRIVER_COMMIT=([0-9a-f]{40})$", BUNDLE.read_text(), re.M)
    if not m:
        sys.exit(f"no DRIVER_COMMIT in {BUNDLE}")
    return m.group(1)


def sh(*args: str) -> str:
    """Run one fixed command from this file and return its output."""
    exe = shutil.which(args[0]) or sys.exit(f"needs {args[0]}")
    return subprocess.run(  # noqa: S603 - fixed commands written in this file
        [exe, *args[1:]], capture_output=True, text=True, check=True
    ).stdout


def build(work: Path) -> Path:
    """Fetch the driver at the pinned commit and build the harness."""
    src = work / "morse_driver"
    git = ("git", "-C", str(src))
    sh("git", "init", "-q", str(src))
    sh(*git, "remote", "add", "origin", DRIVER)
    sh(*git, "fetch", "-q", "--depth", "1", "origin", pinned_commit())
    sh(*git, "checkout", "-q", "FETCH_HEAD")
    sh(*git, "submodule", "-q", "update", "--init", "--depth", "1")
    core = src / "mmrc-submodule/src/core"
    inc = work / "include"
    inc.mkdir()
    shutil.copy(HERE / f"{STEM}-osal.h", inc / "mmrc_osal.h")
    out = work / "sim"
    cc = ("gcc", "-O2", "-std=gnu11", f"-I{inc}", f"-I{core}")
    sh(*cc, "-c", str(core / "mmrc.c"), "-o", str(work / "mmrc.o"))
    sh(*cc, str(HERE / f"{STEM}.c"), str(work / "mmrc.o"), "-lm", "-o", str(out))
    return out


def main() -> None:
    """Run the sweep and print one table per fading level."""
    with tempfile.TemporaryDirectory() as tmp:
        sim = build(Path(tmp))
        cases = [
            (f, m, w, s, seed)
            for f in FADES
            for m, _ in MCS10
            for w in WIDTHS
            for s in SNRS
            for seed in SEEDS
        ]

        def one(c: tuple[int, int, int, int, int]) -> tuple[tuple[int, ...], float]:
            f, m, w, s, seed = c
            out = sh(str(sim), str(w), str(s), str(f), str(m), str(seed)).split()
            return (f, m, w, s), float(out[2])

        got: dict[tuple[int, ...], list[float]] = {}
        with ThreadPoolExecutor() as pool:
            for key, kbps in pool.map(one, cases):
                got.setdefault(key, []).append(kbps)
    for f in FADES:
        print(f"\nfading sigma {f} dB: goodput kb/s, median of {len(SEEDS)} seeds")
        print("width  mcs10   " + " ".join(f"{s:>6}" for s in SNRS))
        for w in WIDTHS:
            for m, name in MCS10:
                cells = (statistics.median(got[f, m, w, s]) for s in SNRS)
                row = " ".join(f"{c:>6.0f}" for c in cells)
                print(f"{w} MHz  {name:<6}  {row}")


if __name__ == "__main__":
    main()
