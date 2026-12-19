"""Tests for the access point's password (os/ftx-2027-iec/ftx_ap.py).

A new node's Wi-Fi is open until the password is set on the setup page; the
administrator can change it later. SIMULATED: no radio and no phone.
"""

from __future__ import annotations

import http.client
import importlib.util
import json
import stat
import subprocess
import sys
import threading
import types
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parents[2] / "os" / "ftx-2027-iec"


def _load(name: str, path: Path) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


su = _load("ftx_setup_for_ap", HERE / "ftx_setup.py")
import ftx_ap as ap  # noqa: E402 - on the path once ftx_setup is loaded
import ftx_render as render  # noqa: E402

PW = "first example password"
NEW = "second example password"


def quiet(*_a: object, **_k: object) -> None:
    """Do nothing, in place of systemctl and sleep."""


@pytest.fixture
def conf(tmp_path: Path) -> Path:
    """Return a new node's settings, in setup mode."""
    su.setup_mode(tmp_path / "conf")
    return tmp_path / "conf"


def hostapd(conf: Path, out: Path) -> str:
    """Render the node as install.sh does; return its access point file."""
    import yaml

    dep = yaml.safe_load((conf / "deployment.yml").read_text())
    node = yaml.safe_load((conf / "node.yml").read_text())
    render.render(dep, node, render.read_secrets(conf / "secrets.env"), out)
    return (out / ap.HOSTAPD_CONF).read_text()


def serve(wiz: Any) -> int:  # noqa: ANN401
    """Run the setup page on a free port."""
    srv = su.http.server.ThreadingHTTPServer(("127.0.0.1", 0), su.make_handler(wiz))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]


def req(
    port: int,
    method: str,
    path: str,
    form: dict[str, str] | None = None,
    **headers: str,
) -> tuple[int, dict[str, str], str]:
    """Make one request as nginx passes it on from the setup Wi-Fi."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    head = {"X-Real-IP": "10.78.4.20", **headers}
    c.request(method, path, urllib.parse.urlencode(form or {}), head)
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read().decode()


class NoTak:
    """A TAK server that is not answering, as while it starts."""

    def __getattr__(self, _name: str) -> Any:  # noqa: ANN401
        """Refuse every call."""

        def refuse(*_a: object, **_k: object) -> None:
            raise OSError("not running")

        return refuse


def wizard(tmp_path: Path, conf: Path, asked: list[dict]) -> Any:  # noqa: ANN401
    """Return a setup page whose administrator password is "right"."""
    (tmp_path / "maps").mkdir(exist_ok=True)
    return su.Wizard(
        su.Gate(lambda p: p == "right"),
        None,
        tmp_path / "staging",
        tmp_path / "maps",
        admin_password=lambda: "right",
        api=NoTak,
        online=lambda: False,
        conf=conf,
        request=asked.append,
    )


def test_a_new_node_is_open_and_a_password_locks_it(conf: Path, tmp_path: Path) -> None:
    before = hostapd(conf, tmp_path / "r1")
    assert not [x for x in before.splitlines() if x.startswith("wpa")]
    root, ran = tmp_path / "root", []
    ap.set_password(conf, PW, root, lambda cmd, **_k: ran.append(cmd), quiet)
    live = root / ap.HOSTAPD_CONF
    assert f"wpa_passphrase={PW}\n" in live.read_text()
    assert "wpa=2\n" in live.read_text()
    assert stat.S_IMODE(live.stat().st_mode) == 0o600
    assert stat.S_IMODE((conf / "secrets.env").stat().st_mode) == 0o600
    assert ran == [["/usr/bin/systemctl", "try-restart", "ftx-hostapd.service"]]
    assert not (conf / ap.AP_OPEN).exists()
    # Installing again renders the same lock, and does not reopen it.
    su.setup_mode(conf)
    assert not (conf / ap.AP_OPEN).exists()
    assert hostapd(conf, tmp_path / "r2") == live.read_text()


def test_open_is_refused_outside_setup_mode(conf: Path, tmp_path: Path) -> None:
    dep, node, env = su.host_config("Ex", "EX", "a-long-admin-pw")
    del env["WIFI_PSK"]
    with pytest.raises(render.DeploymentError, match="open access point"):
        render.render(dep, node, {**env, "SETUP_OPEN_AP": "1"}, tmp_path / "r")
    with pytest.raises(su.SetupError, match="Wi-Fi password first"):
        su.configure(conf, {"deployment": dep, "node": node, "secrets": env})
    assert (conf / su.SETUP_MARKER).exists()


@pytest.mark.parametrize(
    "bad",
    ["short", "x" * 64, "twelve chars\nssid=evil", " leading space", "pässword-long"],
)
def test_passwords_the_access_point_cannot_use_are_refused(bad: str) -> None:
    with pytest.raises(ap.PasswordError):
        ap.check_password(bad)


def test_a_cut_before_the_restart_still_asks_for_a_password(
    conf: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cut(*_a: object) -> None:
        raise OSError("power")

    with monkeypatch.context() as m:
        m.setattr(ap.ftx_render, "render", cut)
        with pytest.raises(OSError, match="power"):
            ap.set_password(conf, PW, tmp_path / "root", quiet, quiet)
    assert (conf / ap.AP_OPEN).exists()
    ap.set_password(conf, NEW, tmp_path / "root", quiet, quiet)
    assert NEW in (tmp_path / "root" / ap.HOSTAPD_CONF).read_text()


def test_the_second_person_cannot_replace_the_first_password(
    conf: Path, tmp_path: Path
) -> None:
    ap.set_password(conf, PW, tmp_path / "root", quiet, quiet)
    with pytest.raises(ap.PasswordError, match="already"):
        ap.apply_request(conf, NEW, su.SETUP_MARKER)
    assert ap.read_env(conf / "secrets.env")["WIFI_PSK"] == PW


def test_an_open_node_takes_only_a_password(conf: Path, tmp_path: Path) -> None:
    asked: list[dict] = []
    port = serve(wizard(tmp_path, conf, asked))
    body = req(port, "GET", "/setup/")[2]
    assert "Set a Wi-Fi password" in body and "TAK host" not in body
    # The host's step is not reachable round the password either.
    assert "name=exercise" not in req(port, "GET", "/setup/host")[2]
    for path in ("host", "client"):
        assert req(port, "POST", f"/setup/{path}")[0] == 409
    assert asked == []
    for form in (
        {"password": PW, "password2": NEW},
        {"password": "short", "password2": "short"},
    ):
        assert req(port, "POST", "/setup/ap-password", form)[0] == 400
    # Not from the other side of the node.
    form = {"password": PW, "password2": PW}
    outside = {"X-Real-IP": "192.168.8.20"}
    assert req(port, "POST", "/setup/ap-password", form, **outside)[0] == 403
    assert asked == []
    status, _h, body = req(port, "POST", "/setup/ap-password", form)
    assert status == 200 and PW not in body
    assert asked == [{"ap_password": PW}]
    # Once the root step has run, the choice of host or client follows.
    ap.set_password(conf, PW, tmp_path / "root", quiet, quiet)
    assert "The TAK host" in req(port, "GET", "/setup/")[2]
    assert "Make this the TAK host" in req(port, "GET", "/setup/host")[2]
    req(port, "POST", "/setup/ap-password", {"password": NEW, "password2": NEW})
    assert len(asked) == 1


def test_the_administrator_changes_it_after_signing_in(tmp_path: Path) -> None:
    conf, asked = tmp_path / "conf", []
    su.write_conf(conf, *su.host_config("Ex", "EX-WIFI", "a-long-admin-pw"))
    port = serve(wizard(tmp_path, conf, asked))
    form = {"password": NEW, "password2": NEW}
    assert "Sign in" in req(port, "POST", "/setup/ap-password", form)[2]
    head = req(port, "POST", "/setup/login", {"password": "right"})[1]
    cookie = {"Cookie": head["Set-Cookie"].split(";")[0]}
    assert req(port, "POST", "/setup/ap-password", form, **cookie)[0] == 403  # no csrf
    assert asked == []
    body = req(port, "GET", "/setup/", **cookie)[2]
    assert "Change the Wi-Fi password" in body
    csrf = body.split("name=csrf value=")[1].split(">")[0]
    body = req(port, "POST", "/setup/ap-password", {**form, "csrf": csrf}, **cookie)[2]
    assert "EX-WIFI" in body and asked == [{"ap_password": NEW}]


def test_the_root_step_changes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conf, state = tmp_path / "conf", tmp_path / "state"
    su.setup_mode(conf)
    done: list[tuple] = []
    monkeypatch.setattr(ap, "set_password", lambda *a: done.append(a))
    su.request_apply(state / "staging")({"ap_password": PW})
    args = ["apply", "--conf", str(conf), "--state", str(state)]
    assert su.main(args) == 0 and done == [(conf, PW)]
    assert not (state / "staging/request.json").exists()
    (conf / ap.AP_OPEN).unlink()
    su.request_apply(state / "staging")({"ap_password": NEW})
    assert su.main(args) == 1 and len(done) == 1


@pytest.fixture
def pair(tmp_path: Path) -> tuple[Path, Path]:
    """Return a host's and an access node's settings, as a join leaves them."""
    dep, node, env = su.host_config("Ex", "EX-WIFI", "a-long-admin-pw")
    host, client = tmp_path / "host", tmp_path / "client"
    su.write_conf(host, dep, node, {**env, "WIFI_PSK": PW})
    (host / "join-secrets.env").write_text(
        f"WIFI_PSK={PW}\nNODES_KEY={env['NODES_KEY']}\n"
    )
    (host / "join-secrets.env").chmod(0o640)
    shared = render.join_secrets(3, {**env, "WIFI_PSK": PW})
    su.write_conf(client, dep, su.node_for(3), shared)
    return host, client


def test_other_nodes_follow_a_change_on_the_host(
    pair: tuple[Path, Path], tmp_path: Path
) -> None:
    host, client = pair
    port = serve(wizard(tmp_path, host, []))

    def fetch(_conf: Path, token: str) -> str:
        auth = {"Authorization": f"Bearer {token}"}
        status, _h, body = req(port, "GET", "/setup/node/ap-password", **auth)
        assert status == 200
        return json.loads(body)["password"]

    root = tmp_path / "client-root"

    def apply(c: Path, pw: str) -> None:
        ap.set_password(c, pw, root, quiet, quiet)

    assert ap.pull(client, fetch, apply) is False  # nothing changed
    ap.set_password(host, NEW, tmp_path / "host-root", quiet, quiet)
    shared = host / "join-secrets.env"
    assert stat.S_IMODE(shared.stat().st_mode) == 0o640  # the page still reads it
    assert ap.pull(client, fetch, apply) is True
    assert f"wpa_passphrase={NEW}\n" in (root / ap.HOSTAPD_CONF).read_text()
    assert ap.pull(client, fetch, apply) is False
    # The nodes' key itself is never sent.
    key = ap.read_env(client / "secrets.env")["NODES_KEY"]
    assert key not in ap.node_token(key)


def test_the_host_gives_the_password_to_nodes_only(
    pair: tuple[Path, Path], tmp_path: Path
) -> None:
    port = serve(wizard(tmp_path, pair[0], []))
    for head in ({}, {"Authorization": "Bearer " + "0" * 64}):
        status, _h, body = req(port, "GET", "/setup/node/ap-password", **head)
        assert status == 403 and PW not in body


def test_an_unreachable_host_leaves_the_password_alone(
    pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def gone(_conf: Path, _token: str) -> str:
        raise OSError("no route")

    monkeypatch.setattr(ap.pull, "__defaults__", (gone, ap.set_password))
    assert ap.main(["pull", "--conf", str(pair[1])]) == 0
    assert "no route" in capsys.readouterr().err
    assert ap.read_env(pair[1] / "secrets.env")["WIFI_PSK"] == PW


def test_access_nodes_check_every_minute_and_the_host_does_not(
    pair: tuple[Path, Path], tmp_path: Path
) -> None:
    timer = "etc/systemd/system/ftx-ap-sync.timer"
    hostapd(pair[0], tmp_path / "h")
    hostapd(pair[1], tmp_path / "c")
    assert not (tmp_path / "h" / timer).exists() and (tmp_path / "c" / timer).exists()
    install = (HERE / "install.sh").read_text()
    assert "ftx-map-sync.timer ftx-ap-sync.timer" in install
    assert "systemctl disable ftx-ap-sync.timer" in install


def test_a_password_change_that_stops_half_way_is_tried_again(
    pair: tuple[Path, Path], tmp_path: Path
) -> None:
    """BB-16: secrets.env already had the new password, so no check retried it."""
    _host, client = pair
    restarts: list[list[str]] = []

    def apply(where: Path, password: str) -> None:
        def run(cmd: list[str], **_k: object) -> None:
            restarts.append(cmd)
            if len(restarts) == 1:
                raise subprocess.CalledProcessError(1, cmd)

        ap.set_password(where, password, tmp_path / "root", run, quiet)

    def fetch(_conf: Path, _token: str) -> str:
        return NEW

    with pytest.raises(subprocess.CalledProcessError):
        ap.pull(client, fetch, apply)
    assert ap.pull(client, fetch, apply) is True
    assert len(restarts) == 2
    assert ap.pull(client, fetch, apply) is False  # done: not restarted again
