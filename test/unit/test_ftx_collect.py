"""Tests for the one-command test report (os/ftx-2027-iec/ftx_collect.py)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tarfile
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "ftx_collect", ROOT / "os" / "ftx-2027-iec" / "ftx_collect.py"
)
assert spec is not None and spec.loader is not None
fc = importlib.util.module_from_spec(spec)
sys.modules["ftx_collect"] = fc
spec.loader.exec_module(fc)

PSK = "example-wifi-passphrase"  # fakes for the test
SAE = "example-mesh-key"


def node_files(tmp: Path) -> tuple[Path, Path]:
    conf, state = tmp / "conf", tmp / "state"
    conf.mkdir()
    state.mkdir()
    (conf / "secrets.env").write_text(f"WIFI_PSK={PSK}\nMESH_SAE={SAE}\nX=ab\n")
    (conf / "ots-admin.env").write_text("OTS_ADMIN_PASSWORD=example-admin\n")
    (conf / "deployment.yml").write_text("name: Example\n")
    (conf / "node.json").write_text('{"node": "mule-2"}\n')
    (state / "epoch").write_text("1\n")
    return conf, state


def fake_run(cmd: list[str]) -> str:
    if cmd[0] == "journalctl":
        return (
            '{"ev": "lora->tak", "kind": "chat", "sender": "EXAMPLE-1", "to": "All"}\n'
            f"hostapd: passphrase {PSK} printed by mistake\n"
        )
    return " ".join(cmd) + "\n"


def test_the_report_holds_no_secret_and_no_callsign(tmp_path: Path) -> None:
    conf, state = node_files(tmp_path)
    files = fc.gather(run=fake_run, conf=conf, state=state)
    text = "".join(files.values())
    assert PSK not in text and SAE not in text
    assert "example-admin" not in text  # ots-admin.env is never read
    assert "EXAMPLE-1" not in text and '"sender": "[callsign]"' in text
    assert "[secret]" in files["journal.txt"]
    assert "conf/secrets.env" not in files and "conf/ots-admin.env" not in files
    assert files["conf/deployment.yml"] == "name: Example\n"
    assert files["state/epoch"] == "1\n"
    # A value too short to recognise is not treated as a secret.
    assert fc.secret_values(conf) == [PSK, SAE]


def test_the_report_file_is_root_only_and_named_for_the_node(tmp_path: Path) -> None:
    conf, state = node_files(tmp_path)
    path = fc.write(
        fc.gather(run=fake_run, conf=conf, state=state),
        tmp_path / "out",
        fc.node_name(conf),
        "20270123T1000",
    )
    assert path.name == "ftx-report-mule-2-20270123T1000.tar.gz"
    assert path.stat().st_mode & 0o077 == 0
    with tarfile.open(path) as tar:
        names = tar.getnames()
    assert "ftx-report-mule-2-20270123T1000/journal.txt" in names


def test_a_missing_tool_is_recorded_not_fatal() -> None:
    assert "not installed" in fc.run_cmd(["ftx-no-such-tool-anywhere"])


def test_since_is_checked() -> None:
    assert fc.main(["--since", "yesterday; rm"]) == 2


def test_archive_is_private_at_creation_and_does_not_replace_existing(
    tmp_path: Path,
) -> None:
    original = tarfile.open

    def inspect_open(*args: object, **kwargs: object) -> tarfile.TarFile:
        path = tmp_path / "ftx-report-example-run.tar.gz"
        assert path.stat().st_mode & 0o077 == 0
        return original(*args, **kwargs)

    with patch.object(fc.tarfile, "open", side_effect=inspect_open):
        path = fc.write({"journal.txt": "synthetic"}, tmp_path, "example", "run")
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        fc.write({"journal.txt": "replacement"}, tmp_path, "example", "run")
    assert path.read_bytes() == before


def test_smoke_summary_does_not_copy_free_text() -> None:
    raw = {
        "tier": "SIMULATED",
        "results": [
            {"check": "example-private-map", "ok": True, "detail": PSK},
            {"check": "example-identity", "ok": False, "detail": SAE},
        ],
        "journal": PSK,
    }
    summary = fc.evidence_summary(raw, "smoke", "a" * 40)
    assert summary == {
        "schema": 1,
        "tier": "SIMULATED",
        "source_commit": "a" * 40,
        "scenario": "smoke",
        "checks": 2,
        "passed": 1,
        "failed": 1,
        "ok": False,
        "wan_denial_recorded": False,
    }


def test_workload_summary_excludes_unknown_fields() -> None:
    raw = {
        "tier": "SIMULATED",
        "scenario": "native chat fan-out with position background traffic",
        "clients": 2,
        "rounds": 1,
        "window_seconds": 10,
        "results": [
            {
                "expected": 2,
                "delivered": 1,
                "missing": 1,
                "duplicates": 0,
                "closed_streams": 0,
                "elapsed_seconds": 10.1,
                "payload": PSK,
            }
        ],
        "ok": False,
    }
    summary = fc.evidence_summary(raw, "native-workload", "b" * 40)
    assert summary["results"] == [
        {
            "expected": 2,
            "delivered": 1,
            "missing": 1,
            "duplicates": 0,
            "closed_streams": 0,
            "elapsed_seconds": 10.1,
        }
    ]
    assert not summary["ok"]
    raw["results"][0]["delivered"] = 2
    with pytest.raises(ValueError, match="inconsistent workload counts"):
        fc.evidence_summary(raw, "native-workload", "b" * 40)


@pytest.mark.parametrize("value", [True, -1, "2", 2.5])
def test_integer_metrics_reject_invalid_values(value: object) -> None:
    with pytest.raises(ValueError):
        fc.nonnegative_int(value)


@pytest.mark.parametrize("value", [True, -1, "2", float("nan"), float("inf")])
def test_duration_metrics_reject_invalid_values(value: object) -> None:
    with pytest.raises(ValueError):
        fc.finite_seconds(value)


def test_summary_rejects_unverified_or_empty_input() -> None:
    with pytest.raises(ValueError):
        fc.evidence_summary({"tier": "HARDWARE-VERIFIED"}, "smoke", "a" * 40)
    with pytest.raises(ValueError):
        fc.evidence_summary({"tier": "SIMULATED", "results": []}, "smoke", "a" * 40)
    with pytest.raises(ValueError):
        fc.evidence_summary(
            {"tier": "SIMULATED", "results": [{"ok": True}]}, "smoke", PSK
        )


def test_extended_round_cannot_hide_missing_positions() -> None:
    row = {
        "expected": 2,
        "delivered": 2,
        "missing": 0,
        "duplicates": 0,
        "closed_streams": 0,
        "elapsed_seconds": 1,
        "positions": 1,
        "maps_ok": True,
        "client_cpu_seconds": 0.2,
        "client_peak_kib": 123,
    }
    raw = {
        "tier": "SIMULATED",
        "scenario": "native chat fan-out with position background traffic",
        "clients": 2,
        "rounds": 1,
        "window_seconds": 1,
        "results": [row],
        "ok": True,
    }
    with pytest.raises(ValueError, match="verdict"):
        fc.evidence_summary(raw, "native-workload", "a" * 40)
    row["positions"] = row["expected"]
    assert fc.evidence_summary(raw, "native-workload", "a" * 40)["results"] == [row]
    row["maps_ok"] = False
    with pytest.raises(ValueError, match="verdict"):
        fc.evidence_summary(raw, "native-workload", "a" * 40)


def test_report_ignores_outage_from_an_earlier_boot(tmp_path: Path) -> None:
    conf, state = node_files(tmp_path)
    stale = state / "failover.json"
    stale.write_text("previous boot")
    current = tmp_path / "outage"
    assert "state/failover.json" not in fc.gather(
        fake_run, conf, state, outage_file=current
    )
    current.write_text("current boot")
    assert (
        fc.gather(fake_run, conf, state, outage_file=current)["state/failover.json"]
        == current.read_text()
    )


def gateway_line(ev: str, **kw: object) -> str:
    """One log line as fml-lora-gw.py log() prints it, after journald's prefix."""
    return "2027-01-23T10:00:00+0000 mule-2 python3[99]: " + json.dumps(
        {"ev": ev, "t": 1.0, **kw}
    )


def test_a_callsign_inside_a_uid_is_not_reported() -> None:
    # The gateway mints FMLR-<node>-<callsign> for an EUD behind another node
    # (fml-lora-gw.py mesh_uid) and logs it as uid, and as via when a proxy
    # fills up; a direct send logs to_uid.
    minted = "FMLR-a1b2c3d4-EXAMPLE_4"
    text = "\n".join(
        [
            gateway_line("proxy open", uid=minted, callsign="EXAMPLE 4"),
            gateway_line("tak->lora", kind="cot", uid=minted, packets=3),
            gateway_line("proxy cap reached", via=minted),
            gateway_line("direct send failed", to_uid=minted),
        ]
    )
    out = fc.redact(text, [])
    assert "EXAMPLE" not in out
    assert out.count(fc.UID_MARK) == 4
    assert '"packets": 3' in out


def test_an_escaped_quote_does_not_end_the_redaction() -> None:
    # json.dumps writes a quote inside a value as \" (RFC 8259 section 7).
    text = gateway_line("lora->tak", kind="chat", sender='EXAMPLE "5" X', to=None)
    out = fc.redact(text, [])
    assert "EXAMPLE" not in out and "X" not in out.split('"sender"')[1]
    assert json.loads(out.split(": ", 1)[1])["sender"] == fc.CALLSIGN_MARK
    uid = gateway_line("proxy open", uid='FMLR-a1b2c3d4-EX\\"6"_X~0', callsign="z")
    assert "EX" not in fc.redact(uid, [])


@pytest.mark.parametrize(
    "subject",
    [
        "subject=C=WW, ST=XX, L=YY, O=ZZ, OU=OpenTAKServer, CN=EXAMPLE 7",
        "subject=C = WW, ST = XX, OU = OpenTAKServer, CN = EXAMPLE 7",
        "subject=/C=WW/ST=XX/OU=OpenTAKServer/CN=EXAMPLE 7",
    ],
)
def test_a_new_persons_certificate_does_not_name_them(subject: str) -> None:
    # What a bench host's journal held for each person who joined (2026-12-26).
    start = "2027-01-23T10:00:00+0000 mule-2 opentakserver[99]: "
    after = f"{start}Certificate request self-signature ok"
    out = fc.redact(f"{start}{subject}\n{after}\n", [])
    assert "EXAMPLE" not in out
    assert out.splitlines()[0].endswith(fc.CALLSIGN_MARK)
    assert out.splitlines()[1] == after


# dnsmasq(8) logs every lease with the phone's MAC address and, on DHCPACK,
# the host name it sent (dnsmasq rfc2131.c log_packet()); hostapd logs each
# station's MAC address. All made up.
PHONE_MAC = "02:00:5e:10:00:01"
PHONE_NAME = "Example-Phone-7"
DHCP = "2027-01-23T10:00:00+0000 mule-2 dnsmasq-dhcp[812]: "
AP = "2027-01-23T10:00:00+0000 mule-2 hostapd[640]: wlan0: "
PHONE_LINES = "".join(
    line + "\n"
    for line in (
        f"{DHCP}DHCPDISCOVER(br0) {PHONE_MAC}",
        f"{DHCP}DHCPOFFER(br0) 10.0.0.50 {PHONE_MAC}",
        f"{DHCP}DHCPACK(br0) 10.0.0.50 {PHONE_MAC} {PHONE_NAME}",
        f"{DHCP}DHCPNAK(br0) 10.0.0.51 {PHONE_MAC} wrong address",
        f"{DHCP}not giving name {PHONE_NAME} to the DHCP lease of 10.0.0.50 "
        "because the name exists in config with address 10.0.0.1",
        f"{AP}STA {PHONE_MAC.upper()} IEEE 802.11: associated",
        f"{AP}AP-STA-CONNECTED {PHONE_MAC}",
    )
)


def test_dhcp_and_access_point_logs_do_not_name_a_phone(tmp_path: Path) -> None:
    conf, state = node_files(tmp_path)

    def run(cmd: list[str]) -> str:
        return PHONE_LINES if cmd[0] == "journalctl" else ""

    journal = fc.gather(run=run, conf=conf, state=state)["journal.txt"]
    assert PHONE_MAC not in journal.lower() and PHONE_NAME not in journal
    assert journal.count(fc.MAC_MARK) == len(PHONE_LINES.splitlines()) - 1
    # What a test reads them for stays: the kind, the address, the reason.
    assert "DHCPACK(br0) 10.0.0.50" in journal and "wrong address" in journal
    assert "AP-STA-CONNECTED" in journal


def test_mesh_addresses_outside_the_phone_logs_stay(tmp_path: Path) -> None:
    # A batman-adv neighbour is another node, needed to read the mesh.
    line = f"[  12.0] batman_adv: bat0: Adding interface: wlan1 {PHONE_MAC}"
    assert fc.redact(line, []) == line
