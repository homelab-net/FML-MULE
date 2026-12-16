"""Tests for the after-exercise teardown (os/ftx-2027-iec/ftx_teardown.py)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "ftx_teardown", ROOT / "os" / "ftx-2027-iec" / "ftx_teardown.py"
)
assert spec is not None and spec.loader is not None
td = importlib.util.module_from_spec(spec)
sys.modules["ftx_teardown"] = td
spec.loader.exec_module(td)


def node_tree(tmp: Path) -> dict[str, Path]:
    """Make a used host's folders with what an exercise leaves behind."""
    conf, state, ots = tmp / "conf", tmp / "state", tmp / "ots"
    leases, nginx = tmp / "dnsmasq.leases", tmp / "nginx"
    for d in (conf / "gw", state / "maps", state / "www", state / "replica"):
        d.mkdir(parents=True)
    for name in (
        "secrets.env",
        "ots-admin.env",
        "deployment.yml",
        "node.yml",
        "setup-wifi.txt",
        "join-secrets.env",
        "meshtastic-url.txt",
        "ots.env",
    ):
        (conf / name).write_text("example")
    (conf / "gw" / "gw.key").write_text("example key")
    (state / "maps" / "area.mbtiles").write_bytes(b"tiles")
    (state / "www" / "index.html").write_text("portal")
    (state / "replica" / "snapshot.tar").write_bytes(b"copy with the CA key")
    (state / "epoch").write_text("2")
    (state / "split-20270123T1000").mkdir()
    (ots / "ca").mkdir(parents=True)
    (ots / "ca" / "ca-do-not-share.key").write_text("example CA key")
    (ots / "config.yml").write_text("SECRET_KEY: example")
    (ots / "uploads").mkdir()
    (ots / "logs").mkdir()
    (ots / ".bashrc").write_text("skeleton")
    leases.write_text("lease with a phone's MAC address")
    nginx.mkdir()
    (nginx / "access.log").write_text("10.77.1.20 GET /")
    (nginx / "access.log.1.gz").write_bytes(b"old")
    return {
        "conf": conf,
        "state": state,
        "ots_home": ots,
        "leases": leases,
        "nginx_logs": nginx,
    }


def test_plan_keeps_software_maps_and_the_database_login(tmp_path: Path) -> None:
    t = node_tree(tmp_path)
    p = td.plan(**t)
    deleted = {x.relative_to(tmp_path).as_posix() for x in p.delete}
    assert "conf/ots.env" not in deleted
    assert "state/maps" not in deleted
    assert "state/www" not in deleted
    assert "ots/.bashrc" not in deleted
    for gone in (
        "conf/secrets.env",
        "conf/ots-admin.env",
        "conf/setup-wifi.txt",
        "conf/gw",
        "state/replica",
        "state/epoch",
        "state/split-20270123T1000",
        "ots/ca",
        "ots/config.yml",
        "ots/uploads",
        "ots/logs",
        "dnsmasq.leases",
        "nginx/access.log.1.gz",
    ):
        assert gone in deleted, gone
    assert [x.name for x in p.truncate] == ["access.log"]


def test_plan_on_a_node_never_set_up(tmp_path: Path) -> None:
    p = td.plan(*(tmp_path / n for n in ("c", "s", "o", "l", "n")))
    assert p.delete == () and p.truncate == ()


def test_teardown_clears_in_order_and_returns_to_setup_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    t = node_tree(tmp_path)
    p = td.plan(**t)
    monkeypatch.setattr(td.shutil, "which", lambda name: f"/usr/bin/{name}")
    seen: list[list[str]] = []
    state_when: dict[str, bool] = {}

    def run(cmd: list[str]) -> None:
        seen.append(cmd)
        if "dropdb" in cmd:
            # The database goes while the files that name it are still there.
            state_when["ca_at_dropdb"] = (t["ots_home"] / "ca").exists()

    td.teardown(p, run=run)
    names = [c[0] if c[0] != "runuser" else c[4] for c in seen]
    assert names[0] == "systemctl" and seen[0][1] == "stop"
    assert names.index("dropdb") < names.index("journalctl")
    assert ["rabbitmqctl", "reset"] in seen
    assert seen[-1][1:] == ["--standard", "--configure"]
    assert seen[-1][0].endswith("install.sh")
    assert state_when["ca_at_dropdb"]
    assert not (t["ots_home"] / "ca").exists()
    assert not (t["conf"] / "secrets.env").exists()
    assert not (t["state"] / "replica").exists()
    assert not t["leases"].exists()
    assert (t["conf"] / "ots.env").exists()
    assert (t["state"] / "maps" / "area.mbtiles").exists()
    assert (t["nginx_logs"] / "access.log").read_text() == ""


def test_lab_teardown_leaves_systemd_and_the_journal_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    t = node_tree(tmp_path)
    monkeypatch.setattr(td.shutil, "which", lambda name: f"/usr/bin/{name}")
    seen: list[list[str]] = []
    td.teardown(td.plan(**t), run=seen.append, lab=True)
    assert not any(c[0] in ("systemctl", "journalctl") for c in seen)
    assert seen[-1][-1] == "--lab"


def test_run_refuses_without_yes(capsys: pytest.CaptureFixture[str]) -> None:
    assert td.main(["run"]) == 2
    assert "--yes" in capsys.readouterr().err


def test_install_returns_to_setup_mode_without_touching_a_radio() -> None:
    install = (ROOT / "os" / "ftx-2027-iec" / "install.sh").read_text()
    detect = '[ "$OFFLINE" -eq 1 ] && [ "$STANDARD" -eq 0 ] && [ -x "$PREFIX/gw-venv'
    assert detect in install
    # The new setup Wi-Fi is printed before the restart, not after it.
    printed = install.index("sed -n 's/^SETUP_/  /p'")
    assert printed < install.index("systemctl reboot")
