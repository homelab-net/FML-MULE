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
    manifest.write_text(json.dumps({"mesh_links": CONFIG}))
    calls = []
    links = [member("first", []), member("second", UP)]
    repair(manifest, lambda: links, calls.append)
    assert calls == [[CONFIG[0], "nomaster"]]
    links[0] = member(CONFIG[0], ["UP"], None)
    calls.clear()
    repair(manifest, lambda: links, calls.append)
    assert not calls
    links[0] = member(CONFIG[0], UP, None)
    repair(manifest, lambda: links, calls.append)
    assert calls == [[CONFIG[0], "master", links[1]["master"]]]


def test_peer_carrier_loss_is_not_packet_loss() -> None:
    repair = runpy.run_path(str(SCRIPT))["changes"]
    peer = member(CONFIG[0], ["UP", "NO-CARRIER"])
    assert repair(CONFIG, [peer, member(CONFIG[1], UP)]) == [[CONFIG[0], "nomaster"]]
