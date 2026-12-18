"""B-24. Exercise the same membership repair on the two FTX roles."""

import json
import runpy
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "os/ftx-2027-iec/ftx_mesh.py"
CONFIG = ("first", "second")
UP = ["UP", "LOWER_UP"]


def member(
    name: str, flags: list[str] | None, master: str | None = "bat0"
) -> dict[str, object]:
    return dict(ifname=name, flags=flags, master=master)


@pytest.mark.parametrize(
    "first",
    [
        member("first", UP),
        member("first", ["UP"]),
        member("first", None),
        member("first", [], "br0"),
    ],
)
def test_no_change_on_medium_loss_unknown_or_another_master(
    first: dict[str, object],
) -> None:
    repair = runpy.run_path(str(SCRIPT))["changes"]
    assert repair(CONFIG, [first, member("second", UP)]) == []


def test_do_not_remove_last_link_or_touch_unlisted_interfaces() -> None:
    repair = runpy.run_path(str(SCRIPT))["changes"]
    assert repair(CONFIG, [member("first", []), member("other", UP)]) == []
    assert repair(CONFIG, [member("first", UP), member("other", [])]) == []


def test_shutdown_then_return(tmp_path: Path) -> None:
    repair = runpy.run_path(str(SCRIPT))["reconcile"]
    manifest = tmp_path / "node.json"
    drivers = dict(zip(CONFIG, ("radio-a", "radio-b"), strict=True))
    manifest.write_text(json.dumps({"mesh_links": CONFIG, "mesh_drivers": drivers}))
    calls = []
    links = [member("first", []), member("second", UP)]
    repair(manifest, lambda: links, calls.append, read_modules=lambda: drivers)
    assert calls == [[CONFIG[0], "nomaster"]]
    links[0] = member(CONFIG[0], ["UP"], None)
    calls.clear()
    repair(manifest, lambda: links, calls.append, read_modules=lambda: drivers)
    assert not calls
    links[0] = member(CONFIG[0], UP, None)
    repair(manifest, lambda: links, calls.append, read_modules=lambda: drivers)
    assert calls == [[CONFIG[0], "master", links[1]["master"]]]


def test_peer_carrier_loss_is_not_packet_loss() -> None:
    repair = runpy.run_path(str(SCRIPT))["changes"]
    peer = member(CONFIG[0], ["UP", "NO-CARRIER"])
    assert repair(CONFIG, [peer, member(CONFIG[1], UP)]) == [[CONFIG[0], "nomaster"]]


@pytest.mark.parametrize("scenario", ["attach", "survivor", "detach"])
def test_repair_refuses_substituted_adapter(tmp_path: Path, scenario: str) -> None:
    """A reused name neither authorizes attachment nor proves a survivor."""
    repair = runpy.run_path(str(SCRIPT))["reconcile"]
    manifest = tmp_path / "node.json"
    expected = {CONFIG[0]: "mt76x2u", CONFIG[1]: "morse"}
    manifest.write_text(json.dumps({"mesh_links": CONFIG, "mesh_drivers": expected}))
    if scenario == "attach":
        links = [member(CONFIG[0], UP, None), member(CONFIG[1], UP)]
    elif scenario == "survivor":
        links = [member(CONFIG[0], UP), member(CONFIG[1], [])]
    else:
        links = [member(CONFIG[0], []), member(CONFIG[1], UP)]
    calls = []
    actual = {**expected, CONFIG[0]: "rtw88_8812au"}
    repair(manifest, lambda: links, calls.append, read_modules=lambda: actual)
    assert not calls


def test_malformed_or_legacy_manifest_cannot_authorize_attachment(
    tmp_path: Path,
) -> None:
    repair = runpy.run_path(str(SCRIPT))["reconcile"]
    manifest = tmp_path / "node.json"
    links = [member(CONFIG[0], UP, None), member(CONFIG[1], UP)]
    for extra in ({}, {"mesh_drivers": []}, {"mesh_drivers": {CONFIG[0]: None}}):
        manifest.write_text(json.dumps({"mesh_links": CONFIG, **extra}))
        calls = []
        repair(
            manifest,
            lambda: links,
            calls.append,
            read_modules=lambda: {CONFIG[0]: "mt76x2u"},
        )
        assert not calls


def test_supplicant_condition_only_allows_current_driver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mule import sysfs

    manifest = tmp_path / "node.json"
    expected = {CONFIG[0]: "mt76x2u"}
    manifest.write_text(
        json.dumps({"mesh_links": CONFIG[:1], "mesh_drivers": expected})
    )
    for modules in (expected, None, {}, {CONFIG[0]: None}, {CONFIG[0]: "rtw88_8812au"}):
        monkeypatch.setattr(sysfs, "network_modules", lambda modules=modules: modules)
        check = runpy.run_path(str(SCRIPT))["main"]
        assert check(["--check-driver", CONFIG[0]], manifest) == (
            0 if modules == expected else 1
        )
        assert check(["--check-driver", CONFIG[1]], manifest) != 0
