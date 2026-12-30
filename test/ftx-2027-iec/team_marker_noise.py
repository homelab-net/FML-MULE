"""How often GPS error alone moves someone in or out of the team marker (FTX B-48).

Six people stand still for 30 minutes. Each phone's error drifts, as GPS error does,
and is given as the radius that holds 68 % of its fixes. Run through the gateway's own
rule (test/bench/team_marker.py). SIMULATED: made-up errors, no phone.

Usage: python3 test/ftx-2027-iec/team_marker_noise.py [RUNS]
"""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))
import team_marker as tm

HOME = (38.03, -98.02)
PEOPLE, MINUTES, SPREAD_M = 6, 30, 5.0
#: A reading this often, and an error that lasts about this long, in seconds.
PERIODS_S, LASTING_S = (10, 60), (60, 300)
ERRORS_M = (5, 10, 20)


def changes(error: float, period: int, lasting: int, leave: int, seed: int) -> int:
    """Return the most times any one of them left the team or came back."""
    r = random.Random(seed)  # noqa: S311 - a simulation, not a secret
    sigma, keep = error / math.sqrt(2.28), math.exp(-period / lasting)
    uids = [f"p{n}" for n in range(PEOPLE)]
    stand = {u: [r.uniform(-SPREAD_M, SPREAD_M) for _ in range(2)] for u in uids}
    off = {u: [r.gauss(0, sigma) for _ in range(2)] for u in uids}
    team = tm.Teams(tm.Choice(True, leave_m=leave))
    count = dict.fromkeys(uids, 0)
    for now in range(0, MINUTES * 60, period):
        team.note_near([("a", "mule-1", uids)], now)
        for u in uids:
            off[u] = [
                keep * x + math.sqrt(1 - keep**2) * r.gauss(0, sigma) for x in off[u]
            ]
            north, east = (a + b for a, b in zip(stand[u], off[u], strict=True))
            turn = tm.METRES_PER_DEGREE * math.cos(math.radians(HOME[0]))
            where = (HOME[0] + north / tm.METRES_PER_DEGREE, HOME[1] + east / turn, 0.0)
            before = team.people[u].apart
            team.read(u, where, str(now), now)
            count[u] += team.people[u].apart != before
    return max(count.values())


def main() -> None:
    """Print, for each distance, how many runs pass and the worst person."""
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    print("A run passes when nobody changes more than once in 30 minutes.")
    for leave, back in tm.DISTANCES.items():
        row = []
        for error in ERRORS_M:
            worst = [
                changes(error, p, s, leave, seed)
                for p in PERIODS_S
                for s in LASTING_S
                for seed in range(runs)
            ]
            good = 100 * sum(w <= 1 for w in worst) // len(worst)
            row.append(f"{error} m off: {good} % pass, worst {max(worst)}")
        print(f"leave at {leave} m, back at {back:.0f} m: " + "; ".join(row))


if __name__ == "__main__":
    main()
