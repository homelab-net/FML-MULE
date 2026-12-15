"""Tests for the one-command test report (os/ftx-2027-iec/ftx_collect.py)."""

from __future__ import annotations

import importlib.util
import sys
import tarfile
from pathlib import Path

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
