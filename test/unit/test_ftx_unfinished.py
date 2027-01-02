"""An unfinished map download goes on (os/ftx-2027-iec/ftx_unfinished.py, BB-199)."""

from __future__ import annotations

import functools
import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "os" / "ftx-2027-iec"))
import ftx_setup as su  # noqa: E402
import ftx_unfinished as un  # noqa: E402

spec = importlib.util.spec_from_file_location(
    "ftx_mbtiles_unfinished", ROOT / "tools" / "ftx-mbtiles.py"
)
assert spec is not None and spec.loader is not None
mb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mb)

BOX = (-98.5, 39.0, -98.4, 39.1)  # a made-up area
AT = "39.05, -98.45"


class Net:
    """A map server that can go away, and counts what it is asked."""

    def __init__(self, good: int = 10**9) -> None:
        """Answer this many times, then no more."""
        self.good, self.asked, self.there = good, [], True  # type: ignore[var-annotated]

    def __call__(self, url: str) -> bytes:
        """Return one picture."""
        self.asked.append(url)
        if len(self.asked) > self.good:
            raise OSError("no internet")
        return mb.png_solid((10, 20, 30))


def wizard(tmp: Path, net: Net, asked: list[dict[str, Any]]) -> su.Wizard:
    """Return the setup service as it is after a start."""
    mb.fetch_http = net
    (tmp / "maps").mkdir(exist_ok=True)
    return su.Wizard(
        su.Gate(lambda _pw: True),
        mb,
        tmp / "setup" / "staging",
        tmp / "maps",
        admin_password=lambda: "right",
        api=lambda: None,
        online=lambda: net.there,
        request=asked.append,
    )


def finish(wiz: su.Wizard) -> dict[str, Any]:
    """Wait for the download to end; return its state."""
    assert wiz.pull and wiz.pull.thread
    wiz.pull.thread.join(30)
    return wiz.pull.state


@pytest.fixture(autouse=True)
def _small(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mb, "BATCH_TILES", 5)
    quick = functools.partial(mb.build, sleep=lambda _s: None)
    monkeypatch.setattr(mb, "build", quick)


def planned() -> dict[str, Any]:
    """Return a small plan."""
    return {"bbox": BOX, "maps": su.plan_maps(mb, BOX, 12, 12, stamp=0)}


def test_after_a_power_cut_only_the_rest_is_downloaded(tmp_path: Path) -> None:
    asked: list[dict[str, Any]] = []
    wiz = wizard(tmp_path, Net(good=10), asked)
    wiz.plan = planned()
    wiz.start()
    got = finish(wiz)["fetched"]
    assert 0 < got < wiz.pull.state["total"] and not asked  # type: ignore[union-attr]
    net = Net()
    again = wizard(tmp_path, net, asked)  # as after the power came back
    assert "Not finished" in again._pull_html("c")
    assert again.unfinished.due(None, online=True)
    again.go_on()
    state = finish(again)
    assert state["finished"] and len(asked) == 1
    assert len(net.asked) == state["total"] - got
    assert again.unfinished.read() is None and not again.unfinished.due(
        state, online=True
    )


def test_the_size_in_all_counts_only_what_was_fetched_now(tmp_path: Path) -> None:
    wiz = wizard(tmp_path, Net(), [])
    wiz.unfinished.save(planned())
    wiz.go_on()
    finish(wiz)
    assert wiz.pull
    seen = su.PROJECTION_SAMPLE_TILES
    wiz.pull.state.update(total=10 * seen, done=9 * seen, fetched=seen)
    wiz.pull.state["bytes"] = 1024**3
    assert "about 10.0 GB in all" in wiz._pull_html("c")


def test_stop_holds_until_someone_goes_on(tmp_path: Path) -> None:
    wiz = wizard(tmp_path, Net(), [])
    wiz.unfinished.save(planned())
    wiz.stop_pull()
    again = wizard(tmp_path, Net(), [])
    assert not again.unfinished.due(None, online=True)
    html = again._pull_html("c")
    assert "It is stopped" in html and "Go on with the map pull" in html
    again.go_on()
    assert finish(again)["finished"]


def test_it_waits_for_internet_and_does_not_ask_forever(tmp_path: Path) -> None:
    kept = un.Unfinished(tmp_path)
    kept.save(planned())
    some = {"running": False, "full": False, "fetched": 3}
    assert not kept.due({**some, "running": True}, online=True)
    assert not kept.due(some, online=False)
    assert kept.due(some, online=True)
    nothing = {**some, "fetched": 0}
    assert not kept.due(nothing, online=True)  # these tiles do not exist
    assert not kept.due(nothing, online=True)
    kept.save(planned())
    assert not kept.due({**some, "full": True}, online=True)


def test_the_same_area_again_keeps_what_came(tmp_path: Path) -> None:
    wiz = wizard(tmp_path, Net(), [])
    wiz.make_plan({"position": AT}, "c")
    assert wiz.plan
    first = [{**m, "id": "old-" + m["id"]} for m in wiz.plan["maps"]]
    wiz.unfinished.save({**wiz.plan, "maps": first})
    wiz.make_plan({"position": AT}, "c")
    assert [m["id"] for m in wiz.plan["maps"]] == [m["id"] for m in first]
    page = wiz.make_plan({"position": "39.9, -98.45"}, "c").decode()
    assert "deletes what came of it" in page


def test_a_damaged_file_is_no_plan(tmp_path: Path) -> None:
    (tmp_path / un.NAME).write_text('{"bbox": [1, 2], "maps": []}')
    assert un.Unfinished(tmp_path).read() is None
