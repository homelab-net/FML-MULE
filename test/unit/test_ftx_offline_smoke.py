"""Test the offline scenario's fail-closed isolation gate."""

from __future__ import annotations

import importlib.util
import runpy
from pathlib import Path
from unittest.mock import Mock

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


@pytest.mark.parametrize("status", [401, 403])
def test_itak_settings_require_login(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "test/ftx-2027-iec"))
    check = runpy.run_path(str(ROOT / "test/ftx-2027-iec/browser_ui_smoke.py"))[
        "check_itak"
    ]
    page = Mock()
    page.evaluate.return_value = [status, ""]
    check(page, "https://example.invalid", port=12345, signed_in=False)
    with pytest.raises(RuntimeError):
        check(page, "https://example.invalid", port=12345, signed_in=True)


def test_itak_settings_are_server_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "test/ftx-2027-iec"))
    check = runpy.run_path(str(ROOT / "test/ftx-2027-iec/browser_ui_smoke.py"))[
        "check_itak"
    ]
    page = Mock()
    host = "example.invalid"
    settings = f"OpenTAKServer_{host},{host},12345,SSL"
    page.evaluate.return_value = [200, settings]
    check(page, "https://" + host, port=12345, signed_in=True)
    with pytest.raises(RuntimeError):
        check(page, "https://" + host, port=12345, signed_in=False)
    for wrong in (
        settings + ",synthetic-extra",
        settings.replace("SSL", "TCP"),
        settings.replace(host, "other.invalid"),
        settings.replace("12345", "443"),
    ):
        page.evaluate.return_value = [200, wrong]
        with pytest.raises(RuntimeError) as failed:
            check(page, "https://" + host, port=12345, signed_in=True)
        assert wrong not in str(failed.value)


@pytest.mark.parametrize(("status", "denied"), [(401, True), (403, True), (200, False)])
def test_anonymous_itak_settings_are_asked_outside_the_join_page(
    monkeypatch: pytest.MonkeyPatch, status: int, denied: bool
) -> None:
    """The join page's policy lets it fetch nothing, so the check may not use it."""
    monkeypatch.syspath_prepend(str(ROOT / "test/ftx-2027-iec"))
    check = runpy.run_path(str(ROOT / "test/ftx-2027-iec/browser_ui_smoke.py"))[
        "check_itak_anonymous"
    ]
    page = Mock()
    page.request.get.return_value.status = status
    if denied:
        check(page, "https://example.invalid")
    else:
        with pytest.raises(RuntimeError):
            check(page, "https://example.invalid")
    page.evaluate.assert_not_called()
    assert page.request.get.call_args.kwargs["max_redirects"] == 0


def test_the_smoke_marks_its_browser_as_the_setup_page_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without the mark, nginx sends OpenTAKServer's sign-in to the join page."""
    monkeypatch.syspath_prepend(str(ROOT / "test/ftx-2027-iec"))
    monkeypatch.syspath_prepend(str(ROOT / "os/ftx-2027-iec"))
    import ftx_setup

    mark = runpy.run_path(str(ROOT / "test/ftx-2027-iec/browser_ui_smoke.py"))[
        "ots_mark"
    ]()
    assert ftx_setup.OTS_MARK.startswith("=".join(mark) + ";")
