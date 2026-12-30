"""Tests for the TAK host's standby copy (os/ftx-2027-iec/ftx_replica.py, B-26)."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "ftx_replica", ROOT / "os" / "ftx-2027-iec" / "ftx_replica.py"
)
assert spec is not None and spec.loader is not None
rp = importlib.util.module_from_spec(spec)
sys.modules["ftx_replica"] = rp
spec.loader.exec_module(rp)

HOST_URI = "postgresql+psycopg://ots:host-only@127.0.0.1/ots"
STANDBY_URI = "postgresql+psycopg://ots:standby-only@127.0.0.1/ots"
TOKEN = "example-replica-token"  # noqa: S105 (a fake for the test)


def host_tree(tmp: Path) -> tuple[Path, Path, Path]:
    """Make a host's OpenTAKServer folder, /etc/fml-ftx and /var/lib/fml-ftx."""
    ots, conf, state = tmp / "ots", tmp / "conf", tmp / "state"
    (ots / "ca" / "certs" / "opentakserver").mkdir(parents=True)
    (ots / "ca" / "ca.pem").write_text("EXAMPLE CA CERT")
    (ots / "ca" / "ca-do-not-share.key").write_text("EXAMPLE CA KEY")
    (ots / "uploads").mkdir()
    (ots / "uploads" / "pin.zip").write_bytes(b"example upload")
    (ots / "logs").mkdir()
    (ots / "logs" / "ots.log").write_text("not copied")
    (ots / "config.yml").write_text(
        yaml.safe_dump(
            {
                "SQLALCHEMY_DATABASE_URI": HOST_URI,
                "OTS_CA_PASSWORD": "example-ca-password",
                "OTS_ENABLE_EMAIL": True,
                "SECURITY_PASSWORD_SALT": "example-salt",
            }
        )
    )
    conf.mkdir()
    (conf / "secrets.env").write_text(f"WIFI_PSK=example\nREPLICA_TOKEN={TOKEN}\n")
    (conf / "ots-admin.env").write_text("OTS_ADMIN_PASSWORD=example-admin\n")
    (conf / "deployment.yml").write_text(
        yaml.safe_dump({"domain": "ftx.lan", "lan": {"authority_address": "10.77.0.1"}})
    )
    (state / "setup").mkdir(parents=True)
    (state / "setup" / "nodes.json").write_text('{"nodes": {}}')
    return ots, conf, state


def test_export_holds_the_durable_set_and_its_hash(tmp_path: Path) -> None:
    ots, conf, state = host_tree(tmp_path / "host")
    out = tmp_path / "replica"
    m = rp.export(out, ots, conf, state, dump=lambda: b"PGDMP-example", now=lambda: 9)
    assert m["sha256"] == hashlib.sha256((out / rp.SNAPSHOT).read_bytes()).hexdigest()
    assert json.loads((out / rp.MANIFEST).read_text()) == m
    with tarfile.open(out / rp.SNAPSHOT) as tar:
        names = set(tar.getnames())
    # FML-ADR-071: the SQL backend plus config.yml, ca/ and uploads/.
    for want in (
        "ots.dump",
        "ots/config.yml",
        "ots/ca/ca-do-not-share.key",
        "conf/ots-admin.env",
        "conf/secrets.env",
        "state/setup/nodes.json",
    ):
        assert want in names, want
    assert not any(n.startswith("ots/logs") for n in names)
    # Uploads go file by file, so one cannot hold back accounts and points.
    assert not any(n.startswith("ots/uploads") for n in names)
    (listed,) = json.loads((out / "uploads.json").read_text())
    assert listed["path"] == "pin.zip"
    assert (out / "uploads" / listed["sha256"]).read_bytes() == b"example upload"
    # It holds the CA's private key: nobody but root and the wizard reads it.
    assert out.stat().st_mode & 0o007 == 0
    assert (out / rp.SNAPSHOT).stat().st_mode & 0o007 == 0


def test_only_the_token_gets_the_copy(tmp_path: Path) -> None:
    (tmp_path / rp.SNAPSHOT).write_bytes(b"x")
    (tmp_path / rp.MANIFEST).write_text("{}")
    assert rp.serve(rp.SNAPSHOT, TOKEN, TOKEN, tmp_path) == tmp_path / rp.SNAPSHOT
    assert rp.serve(rp.MANIFEST, TOKEN, TOKEN, tmp_path) == tmp_path / rp.MANIFEST
    assert rp.serve(rp.SNAPSHOT, "wrong", TOKEN, tmp_path) is None
    assert rp.serve(rp.SNAPSHOT, "", "", tmp_path) is None  # no token set: nothing
    assert rp.serve("../secrets.env", TOKEN, TOKEN, tmp_path) is None


def test_a_copy_keeps_the_number_its_records_were_made_under(tmp_path: Path) -> None:
    """A host stepping down takes the newer number while its last copy is written."""
    ots, conf, state = host_tree(tmp_path / "host")
    (state / rp.EPOCH).write_text("4\n")

    def dump() -> bytes:
        (state / rp.EPOCH).write_text("5\n")
        return b"PGDMP-example"

    assert rp.export(tmp_path / "out", ots, conf, state, dump=dump)["epoch"] == 4


def _served(tmp_path: Path, tamper: bool = False) -> dict[str, bytes]:
    ots, conf, state = host_tree(tmp_path / "host")
    out = tmp_path / "host-replica"
    rp.export(out, ots, conf, state, dump=lambda: b"PGDMP-example")
    names = [rp.SNAPSHOT, rp.MANIFEST, "uploads.json"]
    names += [f"uploads/{p.name}" for p in (out / "uploads").iterdir()]
    files = {n: (out / n).read_bytes() for n in names}
    if tamper:
        files[rp.SNAPSHOT] += b"!"
    return files


def test_pull_fetches_a_new_copy_and_skips_an_unchanged_one(tmp_path: Path) -> None:
    files = _served(tmp_path)
    asked: list[str] = []

    def fetch(name: str) -> bytes:
        asked.append(name)
        return files[name]

    out = tmp_path / "standby"
    assert rp.pull("https://ots.ftx.lan/setup/replica/", TOKEN, out, fetch).startswith(
        "pulled"
    )
    assert (out / rp.SNAPSHOT).read_bytes() == files[rp.SNAPSHOT]
    asked.clear()
    assert rp.pull("u", TOKEN, out, fetch) == "unchanged"
    assert asked == [rp.MANIFEST]


def test_pull_refuses_a_copy_that_does_not_match_its_hash(tmp_path: Path) -> None:
    files = _served(tmp_path, tamper=True)
    out = tmp_path / "standby"
    got = rp.pull("u", TOKEN, out, files.__getitem__)
    assert got.startswith("refused")
    assert not (out / rp.SNAPSHOT).exists()


def _standby(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    files = _served(tmp_path)
    replica = tmp_path / "standby-replica"
    rp.pull("u", TOKEN, replica, files.__getitem__)
    ask = lambda name: io.BytesIO(files[name])  # noqa: E731
    assert rp.pull_uploads("u", TOKEN, lambda: "wifi", replica, ask) == ""
    ots, conf, state = tmp_path / "s-ots", tmp_path / "s-conf", tmp_path / "s-state"
    (ots / "ca").mkdir(parents=True)
    (ots / "ca" / "ca.pem").write_text("THE STANDBY'S OWN CA")
    (ots / "config.yml").write_text(yaml.safe_dump({"SQLALCHEMY_DATABASE_URI": "x"}))
    conf.mkdir()
    (conf / "ots.env").write_text(f"SQLALCHEMY_DATABASE_URI={STANDBY_URI}\n")
    # The deployment file a client receives when it joins.
    (conf / "deployment.yml").write_text(
        yaml.safe_dump({"domain": "ftx.lan", "lan": {"authority_address": "10.77.0.1"}})
    )
    (conf / "node.yml").write_text(
        yaml.safe_dump(
            {
                "name": "mule-b",
                "role": "access",
                "index": 2,
                "address": "10.77.0.2",
                "authority": "10.77.0.1",
                "ap_interface": "wlan0",
                "uplink_interface": "wlan1",
            }
        )
    )
    state.mkdir()
    return replica, ots, conf, state


@pytest.mark.parametrize(
    "field,value",
    [
        ("epoch", -1),
        ("epoch", True),
        ("epoch", "0"),
        ("created", None),
        ("created", 1.5),
    ],
)
def test_invalid_order_fails_before_database_changes(
    tmp_path: Path, field: str, value: object
) -> None:
    replica, ots, conf, state = _standby(tmp_path)
    path = replica / rp.MANIFEST
    path.write_text(json.dumps({**json.loads(path.read_text()), field: value}))
    commands = []
    with pytest.raises(SystemExit):
        rp.restore(replica, ots, conf, state, run=lambda cmd, _: commands.append(cmd))
    assert not commands


def test_previous_authority_cannot_replace_the_local_database(tmp_path: Path) -> None:
    replica, ots, conf, state = _standby(tmp_path)
    manifest = json.loads((replica / rp.MANIFEST).read_text())
    rp.write_epoch(manifest["epoch"] + 1, state)
    commands = []
    with pytest.raises(SystemExit):
        rp.restore(replica, ots, conf, state, run=lambda cmd, _: commands.append(cmd))
    assert not commands


@pytest.mark.parametrize("contents", ["broken", "-1", ""])
def test_damaged_local_epoch_cannot_reset_authority(
    tmp_path: Path, contents: str
) -> None:
    replica, ots, conf, state = _standby(tmp_path)
    (state / rp.EPOCH).write_text(contents)
    commands = []
    with pytest.raises(SystemExit):
        rp.restore(replica, ots, conf, state, run=lambda cmd, _: commands.append(cmd))
    assert not commands


def test_pull_refuses_rollback_and_ambiguous_replacement(tmp_path: Path) -> None:
    files = _served(tmp_path)
    out = tmp_path / "received"
    manifest = json.loads(files[rp.MANIFEST])
    assert rp.pull("u", TOKEN, out, files.__getitem__).startswith("pulled")
    before = (out / rp.MANIFEST).read_bytes()
    original = (out / rp.SNAPSHOT).read_bytes()
    for changes in (
        {"created": manifest["created"] - 1},
        {"epoch": False},
        {"sha256": hashlib.sha256(b"other").hexdigest()},
    ):
        files[rp.MANIFEST] = json.dumps({**manifest, **changes}).encode()
        files[rp.SNAPSHOT] = b"other"
        assert rp.pull("u", TOKEN, out, files.__getitem__).startswith("refused")
        assert (out / rp.MANIFEST).read_bytes() == before
        assert (out / rp.SNAPSHOT).read_bytes() == original


def test_equal_digest_cannot_hide_new_takeover_or_damaged_copy(tmp_path: Path) -> None:
    files = _served(tmp_path)
    out = tmp_path / "received"
    rp.pull("u", TOKEN, out, files.__getitem__)
    old = json.loads(files[rp.MANIFEST])
    newer = {**old, "epoch": old["epoch"] + 1}
    files[rp.MANIFEST] = json.dumps(newer).encode()
    rp.pull("u", TOKEN, out, files.__getitem__)
    assert json.loads((out / rp.MANIFEST).read_text()) == newer
    (out / rp.SNAPSHOT).write_bytes(b"truncated")
    rp.pull("u", TOKEN, out, files.__getitem__)
    assert (out / rp.SNAPSHOT).read_bytes() == files[rp.SNAPSHOT]
    files[rp.MANIFEST] = json.dumps({**old, "created": old["created"] + 1}).encode()
    assert rp.pull("u", TOKEN, out, files.__getitem__).startswith("refused")


def test_replacement_during_unpack_requires_a_fresh_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replica, ots, conf, state = _standby(tmp_path)
    original = tarfile.TarFile.extractall

    def replace_copy(tar: tarfile.TarFile, *args: object, **kwargs: object) -> None:
        original(tar, *args, **kwargs)
        updated = replica / "replacement"
        updated.write_bytes(b"next archive")
        updated.replace(replica / rp.SNAPSHOT)

    monkeypatch.setattr(tarfile.TarFile, "extractall", replace_copy)
    commands = []
    with pytest.raises(SystemExit, match="changed"):
        rp.restore(replica, ots, conf, state, run=lambda cmd, _: commands.append(cmd))
    assert not commands


def test_restore_brings_the_host_back_on_the_standbys_database(tmp_path: Path) -> None:
    replica, ots, conf, state = _standby(tmp_path)
    ran: list[list[str]] = []
    rp.restore(replica, ots, conf, state, run=lambda cmd, _check: ran.append(cmd))
    # The host's CA replaces the standby's own, so phones' certificates work.
    assert (ots / "ca" / "ca.pem").read_text() == "EXAMPLE CA CERT"
    assert (ots / "ca" / "ca-do-not-share.key").read_text() == "EXAMPLE CA KEY"
    assert (ots / "uploads" / "pin.zip").read_bytes() == b"example upload"
    cfg = yaml.safe_load((ots / "config.yml").read_text())
    # The host's settings, but this node's own database.
    host = yaml.safe_load((tmp_path / "host" / "ots" / "config.yml").read_text())
    for key in ("OTS_CA_PASSWORD", "SECURITY_PASSWORD_SALT"):
        assert cfg[key] == host[key]
    assert cfg["SQLALCHEMY_DATABASE_URI"] == STANDBY_URI
    assert cfg["OTS_ENABLE_EMAIL"] is False
    assert "REPLICA_TOKEN" in (conf / "secrets.env").read_text()
    assert (conf / "ots-admin.env").stat().st_mode & 0o077 == 0
    assert (state / "setup" / "nodes.json").exists()
    commands = [" ".join(c) for c in ran]
    assert any("dropdb --if-exists ots" in c for c in commands)
    assert any("pg_restore --no-owner --role=ots -d ots" in c for c in commands)
    assert any(rp.RESTORE_CHECK in c for c in commands)
    assert not any(rp.ALLOW_SRS_COPY in cmd for cmd in ran)


@pytest.mark.parametrize(
    ("zone", "kept"),
    [("UTC", True), ("America/Denver", True), ("", False), ("x'; DROP", False)],
)
def test_a_takeover_reads_the_hosts_times_as_the_host_did(
    tmp_path: Path, zone: str, kept: bool
) -> None:
    """BB-106: the database is made anew, and pg_dump leaves its time zone out."""
    replica, ots, conf, state = _standby(tmp_path)
    manifest = json.loads((replica / rp.MANIFEST).read_text())
    (replica / rp.MANIFEST).write_text(json.dumps({**manifest, "timezone": zone}))
    ran: list[tuple[list[str], bool]] = []
    rp.restore(replica, ots, conf, state, run=lambda cmd, ck: ran.append((cmd, ck)))
    steps = [" ".join(c) for c, _ in ran]
    set_at = [i for i, s in enumerate(steps) if "SET timezone" in s]
    assert bool(set_at) is kept
    if kept:
        assert f"ALTER DATABASE ots SET timezone TO '{zone}'" in steps[set_at[0]]
        assert "createdb" in steps[set_at[0] - 1]
        assert ran[set_at[0]][1] is False  # it must not stop a takeover


def test_the_copy_names_the_time_zone_of_its_times(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """BB-106: and a database that does not say still gives a copy."""
    ots, conf = tmp_path / "ots", tmp_path / "conf"
    ots.mkdir()
    conf.mkdir()
    monkeypatch.setattr(rp, "pg_dump", lambda: b"dump")

    def answers(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess:
        assert "SHOW timezone" in cmd and cmd[-1] == "ots"
        return subprocess.CompletedProcess(cmd, 0, stdout="UTC\n")

    def silent(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess:
        raise subprocess.TimeoutExpired(cmd, 60)

    for run, zone in ((answers, "UTC"), (silent, "")):
        monkeypatch.setattr(rp.subprocess, "run", run)
        rp.export(tmp_path / "out", ots, conf, tmp_path)
        manifest = json.loads((tmp_path / "out" / rp.MANIFEST).read_text())
        assert manifest["timezone"] == zone


@pytest.mark.parametrize("failed", [False, True])
def test_import_grant_is_never_committed_separately(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failed: bool
) -> None:
    target = "ftx_restore_fixture"
    dump = tmp_path / "archive"
    dump.write_bytes(b"private dump")
    script = b"SET ROLE ots;\n"
    calls = []

    def invoke(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(cmd)
        assert kwargs["check"]
        if "pg_restore" in cmd:
            assert kwargs["stdin"].read() == dump.read_bytes()
            if "--list" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout=b"")
            assert "-d" not in cmd
            assert "--role=ots" in cmd and "--no-owner" in cmd
            kwargs["stdout"].write(script)
            if failed:
                raise subprocess.CalledProcessError(1, cmd)
        else:
            assert "psql" in cmd
            assert cmd[cmd.index("-d") + 1] == target
            assert "--single-transaction" in cmd and "ON_ERROR_STOP=1" in cmd
            assert (
                cmd.index(rp.ALLOW_SRS_COPY) < cmd.index("-f") < cmd.index("RESET ROLE")
            )
            assert cmd.index("RESET ROLE") < cmd.index(rp.END_SRS_COPY)
            assert kwargs["stdin"].read() == script
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(rp.shutil, "chown", lambda *a, **kw: None)
    monkeypatch.setattr(rp.subprocess, "run", invoke)
    cmd = [
        "/usr/sbin/runuser",
        "-u",
        "postgres",
        "--",
        "pg_restore",
        "--no-owner",
        "--role=ots",
        "-d",
        target,
        str(dump),
    ]
    if failed:
        with pytest.raises(subprocess.CalledProcessError):
            rp._run(cmd)
    else:
        rp._run(cmd)
    assert sum("psql" in c for c in calls) == int(not failed)


def test_restore_refuses_sql_errors_before_replacing_files(tmp_path: Path) -> None:
    replica, ots, conf, state = _standby(tmp_path)
    original = (ots / "ca/ca.pem").read_bytes()

    attempted = []

    def fail_sql(cmd: list[str], check: bool) -> None:
        attempted.append(cmd)
        if "pg_restore" in cmd:
            dump = Path(cmd[-1])
            assert dump.parent.stat().st_mode & 0o077 == 0
            assert dump.stat().st_mode & 0o077 == 0
        if "pg_restore" in cmd and check:
            raise subprocess.CalledProcessError(1, cmd)

    with pytest.raises(subprocess.CalledProcessError):
        rp.restore(replica, ots, conf, state, run=fail_sql)
    assert (ots / "ca/ca.pem").read_bytes() == original
    assert "pg_restore" in attempted[-1]


def test_restore_preserves_application_comments() -> None:
    app = b"81; 0 0 COMMENT public TABLE geochat ots\n"
    extension = b"17; 3079 16387 EXTENSION - postgis \n"
    comment = b"82; 0 0 COMMENT - EXTENSION postgis \n"
    assert rp.restore_entries(extension + comment + app) == extension + app


def test_restore_refuses_a_copy_that_changed_on_disk(tmp_path: Path) -> None:
    replica, ots, conf, state = _standby(tmp_path)
    with (replica / rp.SNAPSHOT).open("ab") as f:
        f.write(b"!")
    with pytest.raises(SystemExit):
        rp.restore(replica, ots, conf, state, run=lambda *_: None)
    assert (ots / "ca" / "ca.pem").read_text() == "THE STANDBY'S OWN CA"


def test_promote_makes_the_standby_the_host_at_the_hosts_address(
    tmp_path: Path,
) -> None:
    replica, ots, conf, state = _standby(tmp_path)
    configured: list[bool] = []
    new = rp.promote(
        replica,
        conf,
        state,
        configure=lambda: configured.append(True),
        restore_fn=lambda: rp.restore(
            replica, ots, conf, state, run=lambda _cmd, _check: None
        ),
        expected_epoch=rp.epoch(state),
    )
    node = yaml.safe_load((conf / "node.yml").read_text())
    assert (node["role"], node["index"], node["address"]) == (
        "authority",
        1,
        "10.77.0.1",
    )
    assert (node["name"], node["uplink_interface"]) == ("mule-b", "wlan1")
    assert "authority" not in node
    assert new == 1 and rp.epoch(state) == 1
    assert configured == [True]
    # A retry after losing the first response cannot overwrite the new host.
    with pytest.raises(SystemExit, match="standby"):
        rp.promote(
            replica,
            conf,
            state,
            lambda: pytest.fail("second configuration"),
            lambda: pytest.fail("second restore"),
        )
    assert rp.epoch(state) == new


def test_each_takeover_raises_the_epoch(tmp_path: Path) -> None:
    replica, _ots, conf, state = _standby(tmp_path)
    rp.promote(replica, conf, state, lambda: None, lambda: {"epoch": 4})
    assert rp.epoch(state) == 5


def test_the_standby_trusts_only_the_hosts_ca(tmp_path: Path) -> None:
    import base64
    import ssl

    key, cert = tmp_path / "ca.key", tmp_path / "ca.pem"
    subprocess.run(  # noqa: S603 (fixed argv, a test CA)
        [
            "/usr/bin/openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=example-ca",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    conf = tmp_path / "conf"
    conf.mkdir()
    b64 = base64.b64encode(cert.read_bytes()).decode()
    (conf / "secrets.env").write_text(f"HOST_CA_PEM_B64={b64}\n")
    ctx = rp.host_context(conf)
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname
    assert not ctx.hostname_checks_common_name
    assert [c["subject"] for c in ctx.get_ca_certs()] == [
        ((("commonName", "example-ca"),),)
    ]
    (conf / "secrets.env").write_text("WIFI_PSK=x\n")
    with pytest.raises(SystemExit):
        rp.host_context(conf)

    # Exercise the installer's actual post-CA block in private directories.
    # The former authority keeps secrets.env when it steps down.
    installer = (ROOT / "os/ftx-2027-iec/install.sh").read_text()
    fragment = installer.split("  ots_steps\n", 1)[1].split('  say "browser map', 1)[0]
    (tmp_path / "ca").mkdir()
    (tmp_path / "ca/ca.pem").write_bytes(cert.read_bytes())
    (tmp_path / "ca/ca-do-not-share.key").write_bytes(key.read_bytes())
    (conf / "deployment.yml").write_text("domain: example.test\n")
    (conf / "ots.env").write_text("OTS_CA_PASSWORD=synthetic\n")
    env = {
        "ROLE": "authority",
        "CONF": str(conf),
        "OTS_HOME": str(tmp_path),
        "STATE": str(tmp_path / "state"),
        "HERE": str(ROOT / "os/ftx-2027-iec"),
        "tmp": str(tmp_path),
        "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin",
    }
    helpers = "".join(
        f"{name}() {{"
        + installer.split(f"\n{name}() {{", 1)[1].split("\n}\n", 1)[0]
        + "\n}\n"
        for name in ("keep_line", "swap_in")
    )
    fragment = 'say() { echo "$*"; }\n' + helpers + fragment
    (tmp_path / "state/www").mkdir(parents=True)
    private = conf / "secrets.env"
    private.chmod(0o600)
    for _ in range(2):
        (conf / "join-secrets.env").write_text("")
        subprocess.run(
            ["/bin/sh", "-eu"], input=fragment, text=True, env=env, check=True
        )
    assert rp.host_context(conf).get_ca_certs() == ctx.get_ca_certs()
    assert private.read_text().count("HOST_CA_PEM_B64=") == 1
    assert private.stat().st_mode & 0o077 == 0
    assert rp.read_env(private)["WIFI_PSK"] == "x"
    assert rp.read_env(conf / "join-secrets.env")["HOST_CA_PEM_B64"] == b64
    # A standby that takes over runs this too, so a new ATAK can still join it.
    assert (tmp_path / "state/www/mule.zip").read_bytes().startswith(b"PK")
    # BB-33: the host makes the certificate the standby's copy needs, whose
    # name a client that trusts only the exercise CA accepts.
    leaf = tmp_path / "ca/ftx-browser/server.pem"
    for name, accepted in (("ots.example.test", True), ("opentakserver", False)):
        verify = subprocess.run(  # noqa: S603 (fixed argv, a test CA)
            [
                "/usr/bin/openssl",
                "verify",
                "-CAfile",
                str(cert),
                "-purpose",
                "sslserver",
                "-verify_hostname",
                name,
                str(leaf),
            ],
            check=False,
            capture_output=True,
        )
        assert (verify.returncode == 0) is accepted


def test_disposable_restore_never_targets_the_authority(tmp_path: Path) -> None:
    sys.path.insert(0, str(ROOT / "test/ftx-2027-iec"))
    import replica_smoke as lab

    replica, ots, conf, state = _standby(tmp_path)
    target = "ftx_restore_synthetic"
    commands = []

    def redirect(cmd: list[str], check: bool) -> None:
        if cmd[0] != "/usr/bin/chown":
            mapped = lab.restore_command(cmd, target)
            if mapped:
                commands.append(mapped)
                assert cmd != mapped

    rp.restore(replica, ots, conf, state, run=redirect)
    assert commands[0][-1] == target
    assert all("dropdb" not in cmd for cmd in commands)
    assert any("pg_restore" in cmd for cmd in commands)
    for cmd in commands[1:]:
        assert cmd[cmd.index("-d") + 1] == target
    with pytest.raises(ValueError):
        lab.restore_command(commands[0], "ots")


def test_restore_preserves_browser_leaf_and_account_blocklist(tmp_path: Path) -> None:
    host_ots, host_conf, host_state = host_tree(tmp_path / "authority")
    ca = host_ots / "ca"
    helper = ROOT / "os" / "ftx-2027-iec" / "ftx-browser-tls.sh"
    subprocess.run(  # noqa: S603 (disposable test CA)
        [
            "/usr/bin/openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-noenc",
            "-days",
            "100",
            "-subj",
            "/CN=synthetic-recovery-ca",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign",
            "-keyout",
            str(ca / "ca-do-not-share.key"),
            "-out",
            str(ca / "ca.pem"),
        ],
        check=True,
        capture_output=True,
    )
    host = "ots.ftx.lan"
    subprocess.run(  # noqa: S603 (fixed helper and synthetic inputs)
        ["/bin/sh", str(helper), "issue", str(ca), host],
        check=True,
        capture_output=True,
    )
    blocked = b"# synthetic blocked account map\n"
    (host_conf / "blocked-users.map").write_bytes(blocked)
    replica, ots, conf, state = _standby(tmp_path / "receiver")
    rp.export(
        replica,
        host_ots,
        host_conf,
        host_state,
        dump=lambda: b"PGDMP-synthetic",
    )
    (conf / "blocked-users.map").write_text("# stale local map")
    rp.restore(replica, ots, conf, state, run=lambda *_: None)
    restored = ots / "ca"
    for name in ("ca.pem", "ftx-browser/server.pem", "ftx-browser/server.key"):
        assert (restored / name).read_bytes() == (ca / name).read_bytes()
    assert (restored / "ftx-browser/server.key").stat().st_mode & 0o077 == 0
    assert (conf / "blocked-users.map").read_bytes() == blocked
    expected_admin = (host_conf / "ots-admin.env").read_bytes()
    assert (conf / "ots-admin.env").read_bytes() == expected_admin
    # The existing selection utility must accept the restored pair offline.
    result = subprocess.run(  # noqa: S603 (fixed helper and synthetic inputs)
        ["/bin/sh", str(helper), "select", str(restored), host],
        check=True,
        capture_output=True,
        text=True,
    )
    assert str(restored / "ftx-browser/server.pem") in result.stdout


def test_restore_does_not_retain_standby_only_browser_leaf(tmp_path: Path) -> None:
    replica, ots, conf, state = _standby(tmp_path)
    pair = ots / "ca" / "ftx-browser"
    pair.mkdir()
    (pair / "server.pem").write_text("not the authority certificate")
    rp.restore(replica, ots, conf, state, run=lambda *_: None)
    assert not pair.exists()


def test_standby_refuses_source_and_remote_database() -> None:
    sys.path.insert(0, str(ROOT / "test/ftx-2027-iec"))
    import replica_smoke as lab

    target = "ftx_restore_synthetic"
    source = "postgresql+psycopg://ots:fake@127.0.0.1/ots"
    assert lab.target_uri(source, target) == source.removesuffix("ots") + target
    for uri, name in (
        (source, "ots"),
        (source.replace("127.0.0.1", "example.invalid"), target),
        (source + "?dbname=ots", target),
        (source, target + "/ots"),
    ):
        with pytest.raises(ValueError):
            lab.target_uri(uri, name)


def test_radio_refusals_survive_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "os" / "ftx-2027-iec"))
    import ftx_setup as setup

    replica, ots, conf, state = _standby(tmp_path)
    source = tmp_path / "host"
    setup.write_refused(source / "conf", ["!0000beef"])
    rp.export(
        replica,
        source / "ots",
        source / "conf",
        source / "state",
        dump=lambda: b"PGDMP-example",
    )
    rp.restore(replica, ots, conf, state, run=lambda *_: None)
    assert setup.refused_radios(conf) == setup.refused_radios(source / "conf")


def test_standby_filters_radio_before_takeover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Feed the actual wizard output through export, pull and the gateway."""
    import os
    from types import SimpleNamespace

    monkeypatch.syspath_prepend(str(ROOT / "os" / "ftx-2027-iec"))
    import ftx_setup as setup

    spec = importlib.util.spec_from_file_location(
        "radio_trial", ROOT / "test/bench/fml-lora-gw.py"
    )
    assert spec and spec.loader
    gw = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, gw)
    spec.loader.exec_module(gw)
    ots, conf, state = host_tree(tmp_path / "host")
    remote, local, dest = tmp_path / "remote", tmp_path / "local", tmp_path / "dest"
    dest.mkdir()
    room = "EXAMPLE"
    blocked, allowed = "!0000beef", "!0000feed"
    gateway = gw.Gateway(
        SimpleNamespace(
            uid="example",
            room=[room],
            lora_format="tak",
            pli_interval=60.0,
            refused_radios=str(dest / setup.REFUSED_RADIOS),
        )
    )

    def fetch(name: str) -> bytes:
        return (remote / name).read_bytes()

    def send(node: str) -> object:
        gateway.load_refused()
        (action,) = gateway.tr.from_lora(
            gw.LoraIn("chat", node, "EXAMPLE", to=room, text=node)
        )
        return action

    setup.write_refused(conf, [blocked])
    rp.export(remote, ots, conf, state, dump=lambda: b"PGDMP-example", now=lambda: 1)
    assert rp.pull("u", TOKEN, local, fetch, conf=dest).startswith("pulled")
    assert isinstance(send(blocked), gw.Refused)
    assert isinstance(send(allowed), gw.TakOut)
    policy = dest / setup.REFUSED_RADIOS
    policy.unlink()
    assert isinstance(send(blocked), gw.Refused)
    assert rp.pull("u", TOKEN, local, fetch, conf=dest) == "unchanged"
    assert setup.refused_radios(dest) == {blocked}
    original = policy.stat()
    gateway.load_refused()
    setup.write_refused(conf, [])
    rp.export(remote, ots, conf, state, dump=lambda: b"PGDMP-example", now=lambda: 2)
    intact = fetch(rp.SNAPSHOT)
    (remote / rp.SNAPSHOT).write_bytes(intact + b"!")
    assert rp.pull("u", TOKEN, local, fetch, conf=dest).startswith("refused")
    assert isinstance(send(blocked), gw.Refused)
    (remote / rp.SNAPSHOT).write_bytes(intact)
    assert rp.pull("u", TOKEN, local, fetch, conf=dest).startswith("pulled")
    # A quick replacement can share the old timestamp.
    os.utime(policy, ns=(original.st_atime_ns, original.st_mtime_ns))
    assert isinstance(send(blocked), gw.TakOut)


@pytest.mark.parametrize("fault", ["invalid", "link", "older", "legacy", "during_pull"])
def test_bad_radio_update_keeps_existing_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    monkeypatch.syspath_prepend(str(ROOT / "os" / "ftx-2027-iec"))
    import ftx_setup as setup

    ots, conf, state = host_tree(tmp_path / "host")
    remote, dest = tmp_path / "remote", tmp_path / "dest"
    local = tmp_path / "local" / "replica"
    dest.mkdir()
    setup.write_refused(dest, ["!0000beef"])
    old = (dest / setup.REFUSED_RADIOS).read_bytes()
    policy = conf / setup.REFUSED_RADIOS
    if fault == "invalid":
        policy.write_text("unreadable entry")
    elif fault == "link":
        policy.symlink_to("secrets.env")
    elif fault != "legacy":
        setup.write_refused(conf, [])
    rp.export(remote, ots, conf, state, dump=lambda: b"PGDMP-example")
    if fault == "older":
        rp.write_epoch(1, local.parent)

    def fetch(name: str) -> bytes:
        if fault == "during_pull" and name == rp.SNAPSHOT:
            rp.write_epoch(1, local.parent)
        return (remote / name).read_bytes()

    got = rp.pull("u", TOKEN, local, fetch, conf=dest)
    if fault == "legacy":
        assert got.startswith("pulled")
    else:
        assert got.startswith("refused")
        assert not (local / rp.MANIFEST).exists()
    assert (dest / setup.REFUSED_RADIOS).read_bytes() == old


def test_promotion_retains_radio_replaced_during_restore(tmp_path: Path) -> None:
    import ftx_radio

    replica, _, conf, state = _standby(tmp_path)
    record = conf / "node.yml"
    old = str(tmp_path / "first")
    new = str(tmp_path / "second")
    ftx_radio.set_lora_device(conf, old)
    own = yaml.safe_load(record.read_text())
    dep = yaml.safe_load((conf / "deployment.yml").read_text())

    def restore() -> dict[str, int]:
        ftx_radio.set_lora_device(conf, new)
        return {"epoch": rp.epoch(state)}

    rp.promote(replica, conf, state, lambda: None, restore)
    expected = rp.host_node(own, dep)
    assert yaml.safe_load(record.read_text()) == {**expected, "lora_device": new}
    assert (conf / rp.ROLE_PENDING).exists()


@pytest.mark.parametrize("writer", ["role", "radio"])
def test_node_writers_exclude_each_other_before_read_and_through_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, writer: str
) -> None:
    import fcntl
    import os

    import ftx_radio

    _, _, conf, state = _standby(tmp_path)
    record = conf / "node.yml"
    target = yaml.safe_load(record.read_text())
    original_read = Path.read_text
    original_replace = os.replace
    checks = []

    def locked(step: str) -> None:
        fd = os.open(conf, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            checks.append(step)
        finally:
            os.close(fd)

    def read(path: Path) -> str:
        if path == record:
            locked("read")
        return original_read(path)

    def replace(src: Path, dest: Path) -> None:
        if dest == record:
            locked("replace")
        original_replace(src, dest)

    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(os, "replace", replace)
    if writer == "role":
        rp.begin_role(conf)
        rp.stage_role(conf, state, target, rp.epoch(state))
    else:
        ftx_radio.set_lora_device(conf, str(tmp_path / "replacement"))
    assert checks == ["read", "replace"]


def test_promotion_excludes_concurrent_replica_publication(tmp_path: Path) -> None:
    import fcntl
    import os

    replica, _, conf, state = _standby(tmp_path)

    def restore() -> dict[str, int]:
        fd = os.open(replica, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)
        return {"epoch": rp.epoch(state)}

    rp.promote(replica, conf, state, lambda: None, restore)


def test_unreadable_retained_order_cannot_be_ignored(tmp_path: Path) -> None:
    files = _served(tmp_path)
    local = tmp_path / "local"
    local.mkdir()
    (local / rp.MANIFEST).write_text("null")
    assert rp.pull("u", TOKEN, local, files.__getitem__).startswith("refused")
    assert not (local / rp.SNAPSHOT).exists()


def test_number_rechecked_before_restore(tmp_path: Path) -> None:
    replica, _, conf, state = _standby(tmp_path)
    expected = rp.epoch(state)
    (replica / rp.MANIFEST).write_text(
        json.dumps({"epoch": expected + 1, "created": 0})
    )
    with pytest.raises(SystemExit, match="takeover number"):
        rp.promote(
            replica,
            conf,
            state,
            lambda: pytest.fail("configure"),
            lambda: pytest.fail("restore"),
            expected_epoch=expected,
        )
    assert rp.epoch(state) == expected


def test_lab_refuses_a_stale_or_incomplete_transfer(tmp_path: Path) -> None:
    sys.path.insert(0, str(ROOT / "test/ftx-2027-iec"))
    import replica_smoke as lab

    files = _served(tmp_path)
    copy = tmp_path / "receiver"
    expected = json.loads(files[rp.MANIFEST])
    rp.pull("u", TOKEN, copy, files.__getitem__)
    lab.require_transfer(copy, expected)
    with pytest.raises(RuntimeError):
        lab.require_transfer(copy, {**expected, "created": expected["created"] + 1})
    (copy / rp.SNAPSHOT).write_bytes(b"short")
    with pytest.raises(RuntimeError):
        lab.require_transfer(copy, expected)


def test_lab_refuses_existing_export_directory(tmp_path: Path) -> None:
    sys.path.insert(0, str(ROOT / "test/ftx-2027-iec"))
    import replica_smoke as lab

    retained = tmp_path / rp.SNAPSHOT
    retained.write_bytes(b"retained")
    with pytest.raises(FileExistsError), lab.publication(tmp_path):
        pytest.fail("lab took ownership of existing directory")
    assert retained.read_bytes() == b"retained"
    fresh = tmp_path / "fresh"
    with pytest.raises(RuntimeError), lab.publication(fresh):
        (fresh / rp.MANIFEST).write_text("{}")
        (fresh / rp.SNAPSHOT).write_bytes(b"example")
        raise RuntimeError("stop")
    assert not fresh.exists()


@pytest.mark.parametrize(
    "status, body, cache",
    [
        (200, b"", "no-store"),
        (403, b"example", "no-store"),
        (403, b"", None),
        (500, b"", "no-store"),
    ],
)
def test_lab_requires_explicit_private_replica_refusal(
    status: int, body: bytes, cache: str | None
) -> None:
    from unittest.mock import Mock

    sys.path.insert(0, str(ROOT / "test/ftx-2027-iec"))
    import replica_smoke as lab

    client = Mock()
    response = client.getresponse.return_value
    response.status = status
    response.read.return_value = body
    response.getheader.return_value = cache
    with pytest.raises(RuntimeError):
        lab.check_replica_denial(client)


@pytest.mark.parametrize(
    "case", ["match", "wrong-name", "common-name-only", "redirect"]
)
def test_backup_request_requires_trusted_service_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    """Observe HTTP only after a real loopback TLS handshake."""
    import base64
    import http.server
    import ssl
    import threading
    import urllib.error

    monkeypatch.syspath_prepend(str(ROOT / "os/ftx-2027-iec"))
    files = _served(tmp_path)
    key, cert = tmp_path / "key.pem", tmp_path / "cert.pem"
    host = "localhost"
    name = "other.example" if case == "wrong-name" else host
    san = (
        [] if case == "common-name-only" else ["-addext", f"subjectAltName=DNS:{name}"]
    )
    subprocess.run(  # noqa: S603 (fixed command and disposable test material)
        [
            "/usr/bin/openssl",
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-nodes",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-days",
            "1",
            "-subj",
            f"/CN={host}",
            *san,
        ],
        check=True,
        capture_output=True,
    )
    trusted = base64.b64encode(cert.read_bytes()).decode()
    monkeypatch.setattr(rp, "read_env", lambda _: {"HOST_CA_PEM_B64": trusted})
    received = []

    class Backup(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            received.append((self.path, self.headers.get(rp.TOKEN_HEADER) == TOKEN))
            if case == "redirect":
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(files[Path(self.path).name])

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    out = tmp_path / "receiver"
    with http.server.HTTPServer(("127.0.0.1", 0), Backup) as server:
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        prefix = "/setup/replica/"
        base = f"https://{host}:{server.server_port}{prefix}"
        try:
            if case == "match":
                rp.pull(base, TOKEN, out)
                assert (out / rp.SNAPSHOT).read_bytes() == files[rp.SNAPSHOT]
                assert received == [
                    (prefix + n, True) for n in (rp.MANIFEST, rp.SNAPSHOT)
                ]
            elif case == "redirect":
                with pytest.raises(urllib.error.HTTPError) as redirect:
                    rp.pull(base, TOKEN, out)
                assert redirect.value.code == 302
                assert received == [(prefix + rp.MANIFEST, True)]
            else:
                with pytest.raises(urllib.error.URLError) as error:
                    rp.pull(base, TOKEN, out)
                assert isinstance(error.value.reason, ssl.SSLCertVerificationError)
                assert not received
                assert not out.exists()
        finally:
            server.shutdown()
            thread.join()


def test_export_interval_is_not_a_recovery_bound() -> None:
    """Catch the retired B-26 loss estimate in operator guidance and timers."""
    import re

    docs = ROOT / "docs/experiments/ftx-2027-iec"
    units = ROOT / "os/ftx-2027-iec/templates/units"
    bound = re.compile(
        r"\b(?:up to|at most|no more than) (?:about )?(?:5|five)[ -]minutes?\b",
        re.IGNORECASE,
    )
    offenders = []
    for path in [*docs.glob("*.md"), *units.glob("ftx-replica-*.timer")]:
        for block in re.split(r"\n(?:\n|(?=\|))", path.read_text()):
            if re.search(
                r"takeover|standby|replica", block, re.IGNORECASE
            ) and bound.search(" ".join(block.replace("\n# ", " ").split())):
                offenders.append(path.name)
    assert not offenders


@pytest.mark.parametrize("after_manifest", [False, True])
def test_cut_during_standby_replacement_keeps_a_verified_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, after_manifest: bool
) -> None:
    replica, ots, conf, state = _standby(tmp_path)
    original = (replica / rp.SNAPSHOT).read_bytes()
    previous = json.loads((replica / rp.MANIFEST).read_text())
    remote = tmp_path / "later"
    next_manifest = rp.export(
        remote,
        ots,
        conf,
        state,
        dump=lambda: b"PGDMP-second",
        now=lambda: previous["created"] + 1,
    )
    replacement = (remote / rp.SNAPSHOT).read_bytes()
    assert original != replacement
    replace = rp.os.replace

    def interrupt(src: Path, dst: Path) -> None:
        if dst == replica / rp.MANIFEST and not after_manifest:
            raise SystemExit("before manifest")
        replace(src, dst)
        if dst == replica / rp.MANIFEST:
            raise SystemExit("after manifest")

    with monkeypatch.context() as cut:
        cut.setattr(rp.os, "replace", interrupt)
        with pytest.raises(SystemExit, match="manifest"):
            rp.pull("u", TOKEN, replica, lambda name: (remote / name).read_bytes())
    assert (replica / rp.SNAPSHOT).read_bytes() == original
    expected = next_manifest if after_manifest else previous

    def check_copy() -> dict:
        assert (replica / rp.SNAPSHOT).read_bytes() == (
            replacement if after_manifest else original
        )
        assert rp.sha256(replica / rp.SNAPSHOT) == expected["sha256"]
        assert json.loads((replica / rp.MANIFEST).read_text()) == expected
        raise SystemExit("verified pair")

    with pytest.raises(SystemExit, match="verified pair"):
        rp.promote(replica, conf, state, lambda: None, check_copy)


def test_standby_storage_failure_does_not_acknowledge_or_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = _served(tmp_path)
    out = tmp_path / "copy"
    rp.pull("u", TOKEN, out, files.__getitem__)
    original = (out / rp.SNAPSHOT).read_bytes()
    before = (out / rp.MANIFEST).read_bytes()
    next_copy = json.loads(before)
    next_copy["created"] += 1
    files[rp.SNAPSHOT] += b"synthetic change"
    next_copy["sha256"] = hashlib.sha256(files[rp.SNAPSHOT]).hexdigest()
    files[rp.MANIFEST] = json.dumps(next_copy).encode()

    def fail(fd: int) -> None:
        raise OSError("media error")

    monkeypatch.setattr(rp.os, "fsync", fail)
    with pytest.raises(OSError, match="media error"):
        rp.pull("u", TOKEN, out, files.__getitem__)
    assert (out / rp.SNAPSHOT).read_bytes() == original
    assert (out / rp.MANIFEST).read_bytes() == before


@pytest.mark.parametrize("fault", ["before", "after", "corrupt", "older", "legacy"])
def test_gateway_reconciles_only_a_committed_local_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    import ftx_setup as setup

    ots, source, state = host_tree(tmp_path / "host")
    remote, local = tmp_path / "remote", tmp_path / "standby"
    dest = tmp_path / "conf"
    dest.mkdir()
    from ftx_render import STANDBY_INDEX

    (dest / "node.yml").write_text(
        yaml.safe_dump({"role": "access", "index": STANDBY_INDEX})
    )
    old, new = "!0000beef", "!0000cafe"
    setup.write_refused(dest, [old])
    if fault != "legacy":
        setup.write_refused(source, [new])
    rp.export(remote, ots, source, state, dump=lambda: b"PGDMP-example")
    local.mkdir()
    (local / rp.INTERRUPTED).touch()
    candidate = local / rp.PENDING
    candidate.write_bytes((remote / rp.SNAPSHOT).read_bytes())
    if fault != "before":
        (local / rp.MANIFEST).write_bytes((remote / rp.MANIFEST).read_bytes())
    if fault == "corrupt":
        candidate.write_bytes(b"damaged")
    if fault == "older":
        rp.write_epoch(1, local.parent)
    monkeypatch.setattr(rp, "REPLICA", local)
    monkeypatch.setattr(rp, "CONF", dest)
    if fault in {"corrupt", "older", "before"}:
        for _ in range(2):
            with pytest.raises(ValueError, match="standby"):
                rp.main(["recover"])
        assert (local / rp.INTERRUPTED).exists()
    else:
        assert rp.main(["recover"]) == 0
        assert rp.main(["recover"]) == 0
        assert not (local / rp.INTERRUPTED).exists()
    assert setup.refused_radios(dest) == ({new} if fault == "after" else {old})


def test_unrelated_damage_does_not_gate_an_ordinary_boot(tmp_path: Path) -> None:
    replica, _, conf, _ = _standby(tmp_path)
    (replica / rp.SNAPSHOT).write_bytes(b"unrelated damage")
    rp.recover_gateway(replica, conf)


def test_gateway_waits_for_repair_after_failed_refusal_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import ftx_setup as setup

    ots, source, state = host_tree(tmp_path / "host")
    remote, local = tmp_path / "remote", tmp_path / "standby"
    dest = tmp_path / "conf"
    dest.mkdir()
    blocked = "!0000cafe"
    setup.write_refused(source, [blocked])
    rp.export(remote, ots, source, state, dump=lambda: b"PGDMP-example")

    def fail(*args: object) -> None:
        raise OSError("media error")

    def fetch(name: str) -> bytes:
        return (remote / name).read_bytes()

    with monkeypatch.context() as bad:
        bad.setattr(setup, "write_refused", fail)
        with pytest.raises(OSError, match="media error"):
            rp.pull("u", TOKEN, local, fetch, conf=dest)
    assert (local / rp.INTERRUPTED).exists()
    (local / rp.SNAPSHOT).write_bytes(b"damaged")
    with pytest.raises(ValueError, match="standby"):
        rp.recover_gateway(local, dest)
    assert (local / rp.INTERRUPTED).exists()
    assert rp.pull("u", TOKEN, local, fetch, conf=dest).startswith("pulled")
    assert not (local / rp.INTERRUPTED).exists()
    assert setup.refused_radios(dest) == {blocked}


@pytest.mark.parametrize("automatic", [True, False])
def test_transfer_gate_is_rechecked_under_the_promotion_lock(
    tmp_path: Path, automatic: bool
) -> None:
    replica, _, conf, state = _standby(tmp_path)
    (replica / rp.INTERRUPTED).touch()
    with pytest.raises(SystemExit, match="transfer"):
        rp.promote(
            replica,
            conf,
            state,
            lambda: pytest.fail("configure"),
            lambda: pytest.fail("restore"),
            expected_epoch=rp.epoch(state) if automatic else None,
        )
    assert (replica / rp.INTERRUPTED).exists()


@pytest.mark.parametrize("automatic", [True, False])
@pytest.mark.parametrize("role", ["authority", "other access", "missing", "fractional"])
def test_only_current_standby_can_begin_restore(
    tmp_path: Path, automatic: bool, role: str
) -> None:
    replica, _, conf, state = _standby(tmp_path)
    path = conf / "node.yml"
    node = yaml.safe_load(path.read_text())
    if role == "authority":
        node = rp.host_node(node, yaml.safe_load((conf / "deployment.yml").read_text()))
    elif role == "other access":
        node["index"] += 1
    elif role == "fractional":
        node["index"] = float(node["index"])
    else:
        node = None
    path.write_text(yaml.safe_dump(node))
    original = path.read_bytes()
    number = rp.epoch(state)
    with pytest.raises(SystemExit, match="standby"):
        rp.promote(
            replica,
            conf,
            state,
            lambda: pytest.fail("configured wrong node"),
            lambda: pytest.fail("restored over wrong node"),
            expected_epoch=number if automatic else None,
        )
    assert path.read_bytes() == original
    assert rp.epoch(state) == number


@pytest.mark.parametrize(
    "failure", ["upload", "ca", "config", "blocklist", "registry", "directory"]
)
def test_restore_sync_error_stops_before_role_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    replica, ots, conf, state = _standby(tmp_path)
    role = (conf / "node.yml").read_bytes()
    number = rp.epoch(state)
    # Add a blocked user to the synthetic export.
    (tmp_path / "host" / "conf" / "blocked-users.map").write_text("example 1;\n")
    rp.export(
        replica,
        tmp_path / "host" / "ots",
        tmp_path / "host" / "conf",
        tmp_path / "host" / "state",
        dump=lambda: b"synthetic",
    )
    target = {
        "upload": ots / "uploads" / "pin.zip",
        "ca": ots / "ca" / "ca.pem",
        "config": ots / "config.yml",
        "blocklist": conf / "blocked-users.map",
        "registry": state / "setup" / "nodes.json",
        "directory": ots / "uploads",
    }[failure]
    real = rp.os.fsync

    def inject(fd: int) -> None:
        if Path(f"/proc/self/fd/{fd}").resolve() == target.resolve():
            raise OSError("simulated restore flush failure")
        real(fd)

    monkeypatch.setattr(rp.os, "fsync", inject)
    with pytest.raises(OSError, match="restore flush"):
        rp.promote(
            replica,
            conf,
            state,
            lambda: pytest.fail("configured"),
            lambda: rp.restore(replica, ots, conf, state, run=lambda *_: None),
        )
    assert (conf / "node.yml").read_bytes() == role
    assert rp.epoch(state) == number


def test_power_cut_before_epoch_holds_both_promotion_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replica, _, conf, state = _standby(tmp_path)
    prior = rp.epoch(state)

    def cut(number: int, folder: Path) -> None:
        assert number > prior and folder == state
        raise OSError("power cut")

    monkeypatch.setattr(rp, "write_epoch", cut)
    with pytest.raises(OSError, match="power cut"):
        rp.promote(
            replica,
            conf,
            state,
            lambda: pytest.fail("configured"),
            lambda: {"epoch": prior},
        )
    assert rp.epoch(state) == prior
    assert (conf / "role.pending").exists()
    with pytest.raises(SystemExit):
        rp.check_role(conf, state)


@pytest.mark.parametrize("role", ["authority", "access"])
def test_release_only_after_consistent_install_and_new_boot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str
) -> None:
    _, _, conf, state = _standby(tmp_path)
    dep = yaml.safe_load((conf / "deployment.yml").read_text())
    node = yaml.safe_load((conf / "node.yml").read_text())
    if role == "authority":
        node = rp.host_node(node, dep)
    marker = conf / rp.ROLE_PENDING
    rp.check_role(conf, state)
    rp.begin_role(conf)
    with pytest.raises(SystemExit):
        rp.begin_role(conf)
    number = rp.epoch(state) + 1
    rp.stage_role(conf, state, node, number)
    rendered = dict(
        node=node["name"],
        role=role,
        address=node["address"],
        authority=dep["lan"]["authority_address"],
    )
    manifest = conf / "node.json"
    manifest.write_text(json.dumps({**rendered, "role": "wrong"}))
    with pytest.raises(SystemExit, match="installed role"):
        rp.check_role(conf, state, installed=True)
    manifest.write_text(json.dumps(rendered))
    monkeypatch.setattr(rp, "_boot_id", lambda: "first")
    with pytest.raises(SystemExit, match="installation"):
        rp.check_role(conf, state)
    rp.check_role(conf, state, installed=True)
    with pytest.raises(SystemExit, match="reboot"):
        rp.check_role(conf, state)
    monkeypatch.setattr(rp, "_boot_id", lambda: "second")
    monkeypatch.setattr(rp, "_bridge_addresses", set)
    with pytest.raises(SystemExit, match="bridge"):
        rp.check_role(conf, state)
    monkeypatch.setattr(rp, "_bridge_addresses", lambda: {node["address"]})
    rp.write_epoch(number + 1, state)
    with pytest.raises(SystemExit, match="inconsistent"):
        rp.check_role(conf, state)
    assert marker.exists()
    rp.write_epoch(number, state)
    rp.check_role(conf, state)
    assert not marker.exists()


def test_unknown_bridge_never_confirms_an_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable(cmd: list[str]) -> bytes:
        raise OSError("no bridge")

    monkeypatch.setattr(rp.subprocess, "check_output", unavailable)
    assert rp._bridge_addresses() is None


def test_refreshed_lab_promotion_uses_disposable_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sys.path.insert(0, str(ROOT / "test/ftx-2027-iec"))
    import replica_smoke as lab

    replica, ots, conf, state = _standby(tmp_path)
    source = tmp_path / "host" / "conf"
    deployment = yaml.safe_load((source / "deployment.yml").read_text())
    deployment["lan"]["prefix"] = "10.77.0.0/16"
    (source / "deployment.yml").write_text(yaml.safe_dump(deployment))
    host = rp.host_node(yaml.safe_load((conf / "node.yml").read_text()), deployment)
    (source / "node.yml").write_text(yaml.safe_dump(host))
    (source / "node.json").write_text(
        json.dumps(
            dict(
                node=host["name"],
                role=host["role"],
                address=host["address"],
                authority=deployment["lan"]["authority_address"],
            )
        )
    )
    monkeypatch.setattr(lab.replica, "CONF", source)
    monkeypatch.setattr(lab.replica, "_bridge_addresses", lambda: {host["address"]})
    prior = {p.name: p.read_bytes() for p in source.iterdir() if p.is_file()}

    def restore() -> dict:
        assert (conf / rp.ROLE_PENDING).exists()
        return rp.restore(replica, ots, conf, state, run=lambda *_: None)

    number = rp.snapshot_epoch(replica)
    lab.promote_refreshed(replica, conf, state, number, restore)
    assert rp.epoch(state) == number + 1
    assert not (conf / rp.ROLE_PENDING).exists()
    assert prior == {p.name: p.read_bytes() for p in source.iterdir() if p.is_file()}


def test_promotion_lab_refuses_an_installed_destination(tmp_path: Path) -> None:
    sys.path.insert(0, str(ROOT / "test/ftx-2027-iec"))
    import replica_smoke as lab

    with pytest.raises(RuntimeError, match="disposable"):
        lab.promote_refreshed(
            tmp_path, lab.replica.CONF, tmp_path, 0, lambda: pytest.fail("restore")
        )


def test_the_copy_names_the_blocklist_it_was_made_with(tmp_path: Path) -> None:
    """The standby compares this with the host's heartbeat (2026-12-18)."""
    import hashlib

    conf = tmp_path / "conf"
    conf.mkdir()
    out = tmp_path / "replica"
    empty = hashlib.sha256(b"").hexdigest()[: rp.BLOCKED_DIGEST_HEX]
    manifest = rp.export(
        out=out, ots_home=tmp_path / "ots", conf=conf, state=tmp_path, dump=lambda: b""
    )
    assert manifest["blocked"] == empty == rp.snapshot_blocked(out)
    (conf / rp.BLOCKED_MAP).write_text('"alpha" 1;\n')
    manifest = rp.export(
        out=out, ots_home=tmp_path / "ots", conf=conf, state=tmp_path, dump=lambda: b""
    )
    want = hashlib.sha256(b'"alpha" 1;\n').hexdigest()[: rp.BLOCKED_DIGEST_HEX]
    assert manifest["blocked"] == want == rp.snapshot_blocked(out)
    assert rp.snapshot_blocked(tmp_path / "nowhere") is None


# --- bench bugs of 2026-12-18 ------------------------------------------------------


def test_a_host_whose_clock_went_back_still_updates_its_standby(
    tmp_path: Path,
) -> None:
    """BB-17: the new copies looked older and were refused."""
    ots, conf, state = host_tree(tmp_path)
    out, standby = tmp_path / "out", tmp_path / "standby"

    def copy(at: float) -> str:
        rp.export(out, ots, conf, state, lambda: str(at).encode(), lambda: at)
        return rp.pull("u", TOKEN, standby, lambda name: (out / name).read_bytes())

    assert copy(2_000_000.0).startswith("pulled")
    assert copy(1_985_000.0).startswith("pulled")  # four hours back
    assert copy(1_985_300.0).startswith("pulled")
    assert (standby / rp.SNAPSHOT).read_bytes() == (out / rp.SNAPSHOT).read_bytes()


def test_a_takeover_whose_restore_fails_can_run_again(tmp_path: Path) -> None:
    """BB-18: role.pending stayed, and every later check stopped there."""
    replica, _, conf, state = _standby(tmp_path)
    marker = conf / rp.ROLE_PENDING

    def fails() -> dict:
        raise subprocess.CalledProcessError(1, "pg_restore")

    with pytest.raises(subprocess.CalledProcessError):
        rp.promote(replica, conf, state, lambda: None, fails)
    assert not marker.exists()
    # A power cut in the restore leaves the hold; the next check releases it.
    rp.begin_role(conf, rp.takeover_hold(0))
    assert rp.release_failed_restore(replica, conf)
    assert not marker.exists()
    # A step down, or a takeover whose role is already written, is not undone.
    rp.begin_role(conf)
    assert not rp.release_failed_restore(replica, conf)
    assert marker.exists()


def test_a_standby_that_took_over_stops_every_timer_that_copies_the_host() -> None:
    """BB-49: it kept asking itself for maps, and the service read as failed."""
    text = (ROOT / "os/ftx-2027-iec/install.sh").read_text("utf-8")
    host = text.split("# A standby that took over as host")[1].split("\nfi\n")[0]
    for timer in ("ftx-map-sync", "ftx-ap-sync", "ftx-replica-pull"):
        assert f"units_off {timer}.timer" in host


def test_a_node_without_a_cable_still_asks_the_host_for_the_time() -> None:
    """BB-51: chrony's network script left the only time source offline."""
    text = (ROOT / "os/ftx-2027-iec/install.sh").read_text("utf-8")
    script = "/etc/NetworkManager/dispatcher.d/20-chrony-onoffline"
    host, node = text.split("# A standby that took over as host")[1].split(
        'if [ "$ROLE" != authority ]; then', 1
    )
    assert f"rm -f {script}" in host  # the host keeps chrony's own behaviour
    assert f"ln -sfn /dev/null {script}" in node


def test_a_link_in_the_gateways_folder_is_never_followed(tmp_path: Path) -> None:
    """gw/ belongs to the gateway's user; the copy is made and restored as root."""
    ots, conf, state = host_tree(tmp_path)
    (state / "gw").mkdir(parents=True, exist_ok=True)
    secret = tmp_path / "root-only"
    secret.write_text("private")
    (state / "gw/places.json").symlink_to(secret)
    out = tmp_path / "out"
    rp.export(out, ots, conf, state, dump=lambda: b"")
    with tarfile.open(out / rp.SNAPSHOT) as tar:
        assert "state/gw/places.json" not in tar.getnames()


def test_a_copy_over_50_mb_waits_while_halow_is_the_way(tmp_path: Path) -> None:
    """Program Owner, 2026-12-22: over 50 MB only by the Wi-Fi mesh or a cable."""
    files = _served(tmp_path)
    manifest = json.loads(files[rp.MANIFEST])
    asked: list[str] = []

    def fetch(name: str) -> bytes:
        asked.append(name)
        return json.dumps(manifest).encode() if name == rp.MANIFEST else files[name]

    out = tmp_path / "standby"
    manifest["size"] = rp.ftx_uploads.HALOW_MAX_BYTES + 1
    got = rp.pull("u", TOKEN, out, fetch, route=lambda: "halow")
    assert got.startswith("refused: 50 MB is too large for HaLow")
    assert asked == [rp.MANIFEST] and not out.exists()
    for n, bearer in enumerate(("wifi", "cable", None)):
        to = tmp_path / str(n)
        assert rp.pull("u", TOKEN, to, fetch, route=lambda b=bearer: b).startswith(
            "pulled"
        )
    manifest["size"] = rp.ftx_uploads.HALOW_MAX_BYTES
    assert rp.pull("u", TOKEN, out, fetch, route=lambda: "halow").startswith("pulled")


def test_the_administrators_own_package_is_offered_again_after_a_takeover(
    tmp_path: Path,
) -> None:
    """Program Owner, 2026-12-30: it is copied to the standby (ftx_own_package)."""
    import zipfile

    op = rp.ftx_own_package
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        z.writestr("MANIFEST/manifest.xml", "<MissionPackageManifest version='2'/>")
    ots, conf, state = host_tree(tmp_path / "host")
    told = op.save(data.getvalue(), "Overlays.zip", state / rp.OWN_PACKAGE)
    out = tmp_path / "host-replica"
    rp.export(out, ots, conf, state, dump=lambda: b"PGDMP-example")
    listed = {e["path"] for e in json.loads((out / "uploads.json").read_text())}
    assert op.PREFIX + op.FILE in listed
    names = [rp.SNAPSHOT, rp.MANIFEST, "uploads.json"]
    names += [f"uploads/{p.name}" for p in (out / "uploads").iterdir()]
    files = {n: (out / n).read_bytes() for n in names}
    replica = tmp_path / "standby-replica"
    rp.pull("u", TOKEN, replica, files.__getitem__)
    ask = lambda name: io.BytesIO(files[name])  # noqa: E731
    assert rp.pull_uploads("u", TOKEN, lambda: "wifi", replica, ask) == ""
    _, s_ots, s_conf, s_state = _standby(tmp_path / "s")
    rp.restore(replica, s_ots, s_conf, s_state, run=lambda _c, _k: None)
    offered = op.offer(s_state / rp.OWN_PACKAGE)
    assert offered and offered["href"].endswith(f"{told['sha256']}.zip")
    # The TAK server's own folder holds its uploads, not this package.
    assert (s_ots / "uploads" / "pin.zip").exists()
    assert not (s_ots / "uploads" / "ftx-own-package").exists()
