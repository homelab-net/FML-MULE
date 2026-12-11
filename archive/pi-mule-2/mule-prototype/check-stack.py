"""Exercise the deployed Pi services with one synthetic CoT and one tile."""
import hashlib
import json
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

trial = Path.home() / "mule-prototype"
manifest = json.loads((trial / "deployment.json").read_text())

def run(*command):
    return subprocess.check_output(command, text=True).strip()

names = ["opentakserver.target", "opentakserver", "eud-handler", "cot-parser", "postgresql", "rabbitmq", "martin", "fml-prototype-status"]
for name in names:
    if run("systemctl", "--user", "is-active", name) != "active":
        raise RuntimeError(name + " is not active")
for image in [manifest["ots_image"], *manifest["images"].values()]:
    if run("podman", "image", "inspect", "--format", "{{.Architecture}}", image) != "arm64":
        raise RuntimeError("dependency architecture mismatch")

with urllib.request.urlopen("http://127.0.0.1:8090/status.json", timeout=10) as response:
    status = json.load(response)
(trial / "operator-status.json").write_text(json.dumps(status, indent=2) + "\n")
with urllib.request.urlopen("http://127.0.0.1:3000/catalog", timeout=10) as response:
    catalog = json.load(response)
tile_url = "http://127.0.0.1:3000/mission/0/0/0"
with urllib.request.urlopen(tile_url, timeout=10) as response:
    tile = response.read()
import sqlite3
with sqlite3.connect(trial / "state/maps/mission.mbtiles") as database:
    expected_tile = database.execute("SELECT tile_data FROM tiles WHERE zoom_level=0 AND tile_column=0 AND tile_row=0").fetchone()[0]
if tile != expected_tile:
    raise RuntimeError("served tile differs from synthetic MBTiles")

uid = "fml-prototype-" + uuid.uuid4().hex
source = trial / "source-f898983/test/topology/cases/tak/send_cot.py"
sender = trial / "send-smoke-cot.py"
sender.write_text(source.read_text().replace('UID = "fml-topology-pli"', 'UID = "' + uid + '"'))
network = run("podman", "inspect", "--format", "{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{end}}", "eud-handler")

def count():
    return int(run("podman", "exec", "postgresql", "psql", "-U", "fmlots", "-d", "ots", "-tAc", "select count(*) from cot where uid = '" + uid + "'"))

if count() != 0:
    raise RuntimeError("synthetic UID already present before transmission")
subprocess.run(["podman", "run", "--rm", "--network", network, "-v", str(sender) + ":/send_cot.py:ro", manifest["ots_image"], "python", "/send_cot.py"], check=True)
deadline = time.monotonic() + 90
while count() < 1:
    if time.monotonic() > deadline:
        raise RuntimeError("synthetic CoT did not reach SQL")
    time.sleep(1)
before = count()
# Controlled stop/start is a recovery test, not an automatic restart policy.
subprocess.run(["systemctl", "--user", "stop", "opentakserver.target"], check=True)
subprocess.run(["systemctl", "--user", "start", "opentakserver.target"], check=True)
if count() != before:
    raise RuntimeError("synthetic CoT rows changed across target stop/start")
result = {"source_revision": manifest["source_revision"], "platform": "arm64", "units_active": names,
          "operator_http": "passed", "synthetic_tile_sha256": hashlib.sha256(tile).hexdigest(),
          "cot_uid": uid, "cot_rows_before_send": 0, "cot_rows_after_send": before,
          "cot_rows_after_stop_start": count(), "test_scope": "LAN service integration; no RF or EUD enrollment claim"}
(trial / "smoke-result.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result))
