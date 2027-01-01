"""Tests for the after-exercise teardown (os/ftx-2027-iec/ftx_teardown.py)."""

from __future__ import annotations

import fnmatch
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
FTX = ROOT / "os" / "ftx-2027-iec"
spec.loader.exec_module(td)


@pytest.fixture(autouse=True)
def installed_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate installed commands for the recording runner."""
    monkeypatch.setattr(td.shutil, "which", lambda name: f"/usr/bin/{name}")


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
    root = tmp / "root"
    (root / "ftx-record-20270123-1800").mkdir(parents=True)
    (root / "ftx-record-20270123-1800" / "chat.csv").write_text("synthetic")
    (root / "ftx-record.dump").write_bytes(b"dump")
    (root / "ftx-uploads.tar").write_bytes(b"tar")
    (root / ".bashrc").write_text("skeleton")
    (root / "notes.txt").write_text("not the exercise record")
    video = tmp / "video"
    (video / "live").mkdir(parents=True)
    (video / "live" / "1800714721-000000.mp4").write_bytes(b"synthetic")
    (video / "turns").mkdir()
    voice = tmp / "voice"
    voice.mkdir()
    (voice / "mumble-password").write_text("synthetic-pass-word\n")
    return {
        "conf": conf,
        "state": state,
        "ots_home": ots,
        "leases": leases,
        "nginx_logs": nginx,
        "records": root,
        "video_state": video,
        "voice_state": voice,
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
        "voice/mumble-password",
    ):
        assert gone in deleted, gone
    assert [x.name for x in p.truncate] == ["access.log"]


def test_plan_deletes_the_exercise_record_and_nothing_else_in_root(
    tmp_path: Path,
) -> None:
    # The record is kept on the host 30 days after ENDEX (Program Owner,
    # 2026-12-18); the day-30 teardown is what removes it.
    t = node_tree(tmp_path)
    deleted = {x.relative_to(tmp_path).as_posix() for x in td.plan(**t).delete}
    assert "root/ftx-record-20270123-1800" in deleted
    assert "root/ftx-record.dump" in deleted
    assert "root/ftx-uploads.tar" in deleted
    # The live camera's recordings are part of the same record (ftx_recordings.py).
    assert {"video/live", "video/turns"} <= deleted and "video" not in deleted
    assert "root/.bashrc" not in deleted
    assert "root/notes.txt" not in deleted


def test_plan_on_a_node_never_set_up(tmp_path: Path) -> None:
    p = td.plan(*(tmp_path / n for n in ("c", "s", "o", "l", "n", "r", "v", "a")))
    assert p.delete == () and p.truncate == ()


def test_teardown_clears_in_order_and_returns_to_setup_mode(tmp_path: Path) -> None:
    t = node_tree(tmp_path)
    seen: list[list[str]] = []
    state_when: dict[str, bool] = {}

    def run(cmd: list[str]) -> None:
        seen.append(cmd)
        if "dropdb" in cmd:
            # The database goes while the files that name it are still there.
            state_when["ca_at_dropdb"] = (t["ots_home"] / "ca").exists()

    td.teardown(lambda: td.plan(**t), run=run)
    names = [c[0] if c[0] != "runuser" else c[4] for c in seen]
    assert names[0] == "systemctl" and seen[0][1] == "stop"
    assert names.index("dropdb") < names.index("journalctl")
    assert ["rabbitmqctl", "reset"] in seen
    limit = [str(FTX / "queue-limit.sh")]
    assert seen.index(limit) == seen.index(["rabbitmqctl", "start_app"]) + 1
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


def test_lab_teardown_leaves_systemd_and_the_journal_alone(tmp_path: Path) -> None:
    t = node_tree(tmp_path)
    seen: list[list[str]] = []
    td.teardown(lambda: td.plan(**t), run=seen.append, lab=True)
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


def test_stop_collects_final_split_and_status(tmp_path: Path) -> None:
    t = node_tree(tmp_path)
    final = t["state"] / "split-final"
    status = t["state"] / "www" / "status.json"
    temp = status.with_name(".status.json.tmp")
    status.write_text("old checks")
    commands = []

    def run(cmd: list[str]) -> None:
        commands.append(cmd)
        if cmd[:2] == ["systemctl", "stop"]:
            final.mkdir()
            (final / "snapshot.tar").write_bytes(b"synthetic")
            temp.write_text("partial")

    td.teardown(lambda: td.plan(**t), run=run)
    assert not final.exists()
    assert not status.exists() and not temp.exists()
    assert any(fnmatch.fnmatch("nginx.service", p) for p in commands[0])
    assert (t["state"] / "maps" / "area.mbtiles").read_bytes() == b"tiles"


def test_the_exercises_places_go_and_the_maps_stay(tmp_path: Path) -> None:
    t = node_tree(tmp_path)
    places = t["state"] / "www" / "points"
    (places / "1").mkdir(parents=True)
    (places / "1" / "2-police.kml").write_text("example")
    (places / "current").symlink_to("1")
    p = td.plan(**t)
    assert places in p.delete
    assert t["state"] / "maps" not in p.delete


def test_a_linked_places_folder_is_refused(tmp_path: Path) -> None:
    t = node_tree(tmp_path)
    (t["state"] / "www" / "points").symlink_to(tmp_path)
    with pytest.raises(RuntimeError, match="places"):
        td.plan(**t)


def test_plan_targets_status_but_preserves_map_pages(tmp_path: Path) -> None:
    t = node_tree(tmp_path)
    public = t["state"] / "www"
    old = public / "status.json"
    old.write_text("old")
    p = td.plan(**t)
    assert old in p.delete and old.read_text() == "old"
    assert public / "index.html" not in p.delete


def test_residual_copy_prevents_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    t = node_tree(tmp_path)
    original = td._remove

    def remove(path: Path) -> None:
        original(path)
        if path == t["state"] / "replica":
            (t["state"] / "split-late").mkdir()

    monkeypatch.setattr(td, "_remove", remove)
    seen = []
    with pytest.raises(RuntimeError, match="residual"):
        td.teardown(lambda: td.plan(**t), run=seen.append)
    assert all("--configure" not in cmd for cmd in seen)


def test_symlinked_log_never_truncates_its_target(tmp_path: Path) -> None:
    t = node_tree(tmp_path)
    retained = t["state"] / "maps" / "area.mbtiles"
    link = t["nginx_logs"] / "other.log"
    link.symlink_to(retained)
    td.teardown(lambda: td.plan(**t), run=[].append, lab=True)
    assert retained.read_bytes() == b"tiles"
    assert not link.is_symlink()


@pytest.mark.parametrize("missing", ["dropdb", "rabbitmqctl", "journalctl"])
def test_missing_cleanup_command_preserves_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    t = node_tree(tmp_path)
    monkeypatch.setattr(
        td.shutil, "which", lambda name: None if name == missing else f"/usr/bin/{name}"
    )
    seen = []
    with pytest.raises(RuntimeError, match=missing):
        td.teardown(lambda: td.plan(**t), run=seen.append)
    assert (t["state"] / "replica" / "snapshot.tar").is_file()
    assert not any("--configure" in cmd or "dropdb" in cmd for cmd in seen)


def test_linked_log_root_is_refused(tmp_path: Path) -> None:
    t = node_tree(tmp_path)
    alias = tmp_path / "alias"
    alias.symlink_to(t["nginx_logs"], target_is_directory=True)
    t["nginx_logs"] = alias
    with pytest.raises(RuntimeError, match="linked"):
        td.plan(**t)


def test_linked_log_preserves_other_file(tmp_path: Path) -> None:
    t = node_tree(tmp_path)
    retained = t["state"] / "maps" / "area.mbtiles"
    (t["nginx_logs"] / "other.log").hardlink_to(retained)
    td.teardown(lambda: td.plan(**t), run=[].append, lab=True)
    assert retained.read_bytes() == b"tiles"


def test_log_reopened_during_journal_cleanup_prevents_setup(tmp_path: Path) -> None:
    t = node_tree(tmp_path)
    seen = []

    def run(cmd: list[str]) -> None:
        seen.append(cmd)
        if cmd[0] == "journalctl":
            (t["nginx_logs"] / "access.log").write_text("late record")

    with pytest.raises(RuntimeError, match="residual"):
        td.teardown(lambda: td.plan(**t), run=run)
    assert all("--configure" not in cmd for cmd in seen)


def test_the_wipe_names_units_only_by_pattern() -> None:
    """BB-19: systemctl stop exits 5 on a plain name that is not installed."""
    assert all(set(unit) & set("*[?") for unit in td.UNITS)
    for name in ("nginx", "opentakserver", "cot_parser", "eud_handler_ssl", "dnsmasq"):
        assert any(fnmatch.fnmatch(f"{name}.service", unit) for unit in td.UNITS)
