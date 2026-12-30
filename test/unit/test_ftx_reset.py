"""Tests for os/ftx-2027-iec/ftx_reset.py: starting again after a lost mule."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

TRACK = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"
sys.path.insert(0, str(TRACK))
import ftx_reset as reset  # noqa: E402
import ftx_setup  # noqa: E402
import ftx_teardown as td  # noqa: E402

OLD, NEW = "old-admin-password", "new-admin-password"


@pytest.fixture
def host(tmp_path: Path) -> Path:
    """Return a host's settings folder, as the setup page writes it."""
    conf = tmp_path / "conf"
    made = ftx_setup.host_config("Winter FTX", "Winter FTX", OLD)
    ftx_setup.write_conf(conf, {**made[0], "maps": [{"id": "area"}]}, *made[1:])
    (conf / "ots-admin.env").write_text(f"OTS_ADMIN_PASSWORD={OLD}\n")
    return conf


def start(tmp_path: Path, conf: Path, **k: object) -> tuple[Path, str]:
    """Begin a reset with a record that saves."""
    k.setdefault("save", lambda out: out.mkdir())
    return reset.begin(NEW, conf, tmp_path / "j/wanted.json", tmp_path, **k)  # type: ignore[arg-type]


def everything(folder: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_every_secret_is_new_and_the_exercise_is_the_same(host: Path) -> None:
    before = ftx_setup.read_env_file(host / "secrets.env")
    old = yaml.safe_load((host / "deployment.yml").read_text())
    wanted = reset.new_settings(host, NEW)
    assert set(wanted["secrets"]) >= {k for k in before if k != "REPLICA_TOKEN"}
    assert not set(before.values()) & set(wanted["secrets"].values())
    assert wanted["deployment"].pop("mesh_id") != old.pop("mesh_id")
    assert wanted["deployment"] == old and old["maps"]


def test_nothing_changes_until_the_settings_are_stored(
    tmp_path: Path, host: Path
) -> None:
    before = everything(host)

    def full(_out: Path) -> None:
        raise OSError("no space")

    with pytest.raises(reset.ResetError, match="could not be saved"):
        start(tmp_path, host, save=full)
    assert not (tmp_path / "j/wanted.json").exists()
    record, wifi = start(tmp_path, host)
    assert record.is_dir() and everything(host) == before
    journal = tmp_path / "j/wanted.json"
    assert json.loads(journal.read_text())["secrets"]["WIFI_PSK"] == wifi
    assert journal.stat().st_mode & 0o077 == 0
    with pytest.raises(reset.ResetError, match="already under way"):
        start(tmp_path, host)


@pytest.mark.parametrize("why", ["same password", "short", "client", "setup mode"])
def test_refused(tmp_path: Path, host: Path, why: str) -> None:
    password = {"same password": OLD, "short": "x"}.get(why, NEW)
    if why == "client":
        node = yaml.safe_load((host / "node.yml").read_text())
        (host / "node.yml").write_text(yaml.safe_dump({**node, "role": "access"}))
    if why == "setup mode":
        (host / ftx_setup.SETUP_MARKER).write_text("")
    with pytest.raises(reset.ResetError):
        reset.begin(password, host, tmp_path / "j/w.json", tmp_path, lambda _o: None)
    assert not (tmp_path / "j").exists()


@pytest.mark.parametrize("cut", range(6))
def test_power_lost_at_any_step_ends_on_the_new_settings(
    tmp_path: Path, host: Path, cut: int
) -> None:
    _, wifi = start(tmp_path, host)
    journal, seen = tmp_path / "j/wanted.json", []
    queues = tmp_path / "mnesia"
    (queues / "rabbit@localhost").mkdir(parents=True)

    class PowerCut(BaseException):
        """Not an Exception: nothing may catch it and carry on."""

    def run(cmd: list[str]) -> None:
        if len(seen) == cut and "cut" not in seen:
            seen.append("cut")
            raise PowerCut
        seen.append(cmd[0])
        if cmd == ["systemctl", "start", reset.BROKER]:
            # It never starts on what a power cut left half made.
            assert list(queues.iterdir()) == []
            (queues / "half-made").write_text("")
        if cmd[0].endswith("install.sh"):
            now = ftx_setup.read_env_file(host / "secrets.env")
            assert now["WIFI_PSK"] == wifi and now["OTS_ADMIN_PASSWORD"] == NEW
            assert not (host / "ots-admin.env").exists()
            assert cmd[1:] == ["--configure"]
            journal.unlink()

    def plan() -> td.Plan:
        return td.Plan(tuple(sorted(host.iterdir())), (), True)

    def once() -> None:
        reset.finish(host, journal, run, plan, queues)

    try:
        reset.finish_until_done(journal, once, lambda _s: None)
    except PowerCut:
        assert journal.exists()  # so the next start goes on
        reset.finish_until_done(journal, once, lambda _s: None)
    assert not journal.exists() and seen[-1].endswith("install.sh")
    assert ("cut" in seen) == (cut < 5)


def test_a_failed_step_is_tried_again_and_never_ends_the_wait(tmp_path: Path) -> None:
    journal, waits, tries = tmp_path / "w", [], []
    journal.write_text("{}")

    def once() -> None:
        tries.append(1)
        if len(tries) == 3:
            journal.unlink()
        else:
            raise RuntimeError("a secret")

    reset.finish_until_done(journal, once, waits.append)
    assert waits == [reset.RETRY_S] * 2


def test_the_record_maps_and_places_stay() -> None:
    asked = {}

    def plan(**k: Path) -> td.Plan:
        asked.update(k)
        return td.Plan((Path("/x/points"), Path("/x/ca")), (), True)

    assert reset.leftovers(plan).delete == (Path("/x/ca"),)
    assert not asked["records"].exists()


def test_the_unit_holds_back_what_the_cleanup_stops_but_not_itself() -> None:
    text = (TRACK / "templates/units/fml-reset.service").read_text()
    before = " ".join(x for x in text.splitlines() if x.startswith("Before="))
    for unit in ("ftx-hostapd", "opentakserver", "eud_handler_ssl", "ftx-lora-gw"):
        assert f"{unit}.service" in before
    assert "rabbitmq-server" not in text.split("[Unit]")[1]  # it may never start
    assert "TimeoutStartSec=infinity" in text and str(reset.JOURNAL) in text
    assert not reset.UNIT.startswith("ftx-")
    install = (TRACK / "install.sh").read_text()
    assert install.index(f"rm -f {reset.JOURNAL}") < install.index("systemctl reboot")


def test_the_mesh_waits_without_a_loop_in_the_start_order() -> None:
    """BB-116: Before= a mesh link kept the database from starting at a boot."""
    unit = (TRACK / "templates/units/fml-reset.service").read_text()
    order = [x for x in unit.splitlines() if x.startswith(("Before=", "After="))]
    assert any("postgresql.service" in x for x in order)
    assert not any("wpa_supplicant" in x or "$" in x for x in order)
    (mesh,) = (TRACK / "templates").rglob("wpa-restart.conf")
    held = mesh.read_text().split("[Unit]")[1].split("[Service]")[0]
    assert f"\nConditionPathExists=!{reset.JOURNAL}\n" in held


def test_run_changes_nothing_without_yes(capsys: pytest.CaptureFixture[str]) -> None:
    assert reset.main(["run"]) == 2
    assert "nothing done" in capsys.readouterr().err


WIFI = "A" * ftx_setup.WIFI_PSK_LENGTH


def test_the_page_already_showed_the_wifi_password(host: Path) -> None:
    assert reset.new_settings(host, NEW, WIFI)["secrets"]["WIFI_PSK"] == WIFI
    for bad in ("short", WIFI[1:] + "\n", WIFI + "A"):
        with pytest.raises(reset.ResetError, match="not one this page made"):
            reset.new_settings(host, NEW, bad)


def test_the_page_hears_why_nothing_changed(tmp_path: Path) -> None:
    asked = {"password": NEW, "wifi": WIFI}
    seen: list[object] = []

    def good(password: str, conf: Path, wifi: str) -> tuple[Path, str]:
        seen.append((password, conf, wifi))
        return tmp_path, wifi

    def refuse(*_a: object, **_k: object) -> tuple[Path, str]:
        raise reset.ResetError("the record could not be saved")

    def full(*_a: object, **_k: object) -> tuple[Path, str]:
        raise OSError("no space")

    def begin(b: object, start: object = lambda: seen.append("start")) -> str | None:
        return reset.begin_from_page(tmp_path, asked, b, start)  # type: ignore[arg-type]

    assert begin(good) is None
    assert seen == [(NEW, tmp_path, WIFI), "start"]
    assert begin(refuse) == "nothing changed, the record could not be saved"
    assert "could not be stored" in (begin(full) or "")
    assert len(seen) == 2  # neither started anything

    def broken() -> None:
        raise OSError

    assert "under way" in (begin(good, broken) or "")
