"""Test the offline scenario's fail-closed isolation gate."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "offline_smoke", ROOT / "test" / "ftx-2027-iec" / "offline_smoke.py"
)
assert _spec is not None and _spec.loader is not None
offline = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(offline)


def test_isolated_lab_accepts_only_loopback_and_local_bridge() -> None:
    offline.require_isolation([{"ifname": "lo"}, {"ifname": "br0"}], [], {"lo", "br0"})


@pytest.mark.parametrize(
    ("links", "routes"),
    [
        ([{"ifname": "lo"}, {"ifname": "br0"}, {"ifname": "eth0"}], []),
        ([{"ifname": "lo"}, {"ifname": "br0"}], [{"dst": "default"}]),
        ([{"ifname": "lo"}], []),
    ],
)
def test_isolation_rejects_unexpected_network(
    links: list[dict], routes: list[dict]
) -> None:
    with pytest.raises(RuntimeError):
        offline.require_isolation(links, routes, {"lo", "br0"})


def test_refuses_to_run_on_ordinary_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(offline.os, "getpid", lambda: 42)
    with pytest.raises(RuntimeError, match="dedicated PID"):
        offline.main(["--secrets", "unused", "--out", "unused"])


@pytest.mark.parametrize("fail_at", [None, 0, 2, 8, 16])
def test_workloads_follow_successful_smoke_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, fail_at: int | None
) -> None:
    import json
    import subprocess

    calls = []
    out = tmp_path / "smoke.json"
    workloads = tmp_path / "loads"

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        if "--out" in command:
            target = Path(command[command.index("--out") + 1])
            clients = (
                int(command[command.index("--clients") + 1])
                if "--clients" in command
                else 0
            )
            calls.append(clients)
            target.write_text(json.dumps({"results": []}))
            if clients == fail_at:
                return subprocess.CompletedProcess(command, 1)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(offline.os, "getpid", lambda: 1)
    monkeypatch.setattr(offline, "check_isolation", lambda allowed: None)
    monkeypatch.setattr(offline.subprocess, "run", run)
    status = offline.main(
        ["--secrets", "unused", "--out", str(out), "--workload-dir", str(workloads)]
    )
    expected = [0, 2, 8, 16]
    if fail_at is not None:
        expected = expected[: expected.index(fail_at) + 1]
    assert calls == expected
    assert bool(status) == (fail_at is not None)
