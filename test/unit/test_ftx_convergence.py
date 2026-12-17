"""Exercise the lab convergence deadline without touching network state."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ftx-2027-iec"))
import wan_data_flow as lab


def test_early_unreachable_does_not_shorten_deadline() -> None:
    attempts = iter([False, True])
    clock = iter([0.0, 0.0, 2.0, 2.0, 3.0, 3.0])
    lab.wait_for_mesh(lambda: next(attempts), lambda: next(clock), lambda _: None)
    assert list(attempts) == []


def test_continuous_loss_still_fails() -> None:
    clock = iter([0.0, 0.0, lab.MESH_WINDOW_S, lab.MESH_WINDOW_S])
    with pytest.raises(subprocess.CalledProcessError):
        lab.wait_for_mesh(lambda: False, lambda: next(clock), lambda _: None)
