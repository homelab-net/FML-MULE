"""Deploy an exact Git source bundle and its locally built wheel on a lab node."""
import hashlib
import json
import subprocess
from pathlib import Path

revision = "326239026b609693bb10f16291cc8e904094cd64"
trial = Path.home() / "mule-prototype"
old = trial / "source-f898983"
source = trial / ("source-" + revision[:7])
wheel = trial / "fml_mule-0.0.1-py3-none-any.whl"
expected_wheel = "15adae7e895779b98b82dc40ed9d94360ca16d4677c9032158121865cae7c573"
assert hashlib.sha256(wheel.read_bytes()).hexdigest() == expected_wheel
def run(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()
if not source.exists():
    run("git", "clone", "--quiet", str(trial / "github-main-3262390.bundle"), str(source))
assert run("git", "rev-parse", "HEAD", cwd=source) == revision
assert not run("git", "status", "--porcelain", cwd=source)
run("git", "remote", "set-url", "origin", "https://github.com/homelab-net/FML-MULE.git", cwd=source)
run("git", "switch", "-C", "main", revision, cwd=source)
venv = old / ".venv"
run(str(venv / "bin/python"), "-m", "pip", "install", "--no-deps", "--force-reinstall", str(wheel))
if not (source / ".venv").exists():
    (source / ".venv").symlink_to(venv, target_is_directory=True)
unit = Path.home() / ".config/systemd/user/fml-prototype-status.service"
text = unit.read_text()
if str(old) in text:
    backup = unit.with_suffix(".service.before-main-sync")
    if not backup.exists():
        backup.write_text(text)
    unit.write_text(text.replace(str(old), str(source)))
run("systemctl", "--user", "daemon-reload")
run("systemctl", "--user", "restart", "fml-prototype-status.service")
assert run("systemctl", "--user", "is-active", "fml-prototype-status.service") == "active"
for path in (source / "mule").glob("*.py"):
    installed = venv / "lib" / "python3.13" / "site-packages/mule" / path.name
    assert installed.read_bytes() == path.read_bytes(), path.name
pointer = trial / "source"
assert not pointer.exists() or pointer.is_symlink()
pointer.unlink(missing_ok=True)
pointer.symlink_to(source, target_is_directory=True)
deployment = trial / "deployment.json"
if deployment.exists():
    info = json.loads(deployment.read_text())
    info["source_revision"] = revision
    deployment.write_text(json.dumps(info, indent=2) + "\n")
result = {"github_main": revision, "source": str(source), "installed_module_bytes_match": True,
          "wheel_sha256": expected_wheel, "operator_unit_active": True}
(trial / "github-main-deployment.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result))
