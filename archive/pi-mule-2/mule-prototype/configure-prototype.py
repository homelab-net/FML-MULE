"""Install the existing rootless service texts as an explicitly LAN-only trial."""
import base64
import json
import os
import secrets
import sqlite3
import subprocess
from pathlib import Path

home = Path.home()
trial = home / "mule-prototype"
source = trial / "source-f898983"
quadlets = home / ".config/containers/systemd"
units = home / ".config/systemd/user"
state = trial / "state"
env = trial / "secrets"
for folder in (quadlets, units, state / "ots", state / "postgresql", state / "maps", env):
    folder.mkdir(parents=True, exist_ok=True)
env.chmod(0o700)

def run(*command):
    return subprocess.check_output(command, text=True).strip()

iidfile = trial / "ots-image-id"
if not iidfile.exists():
    subprocess.run(["podman", "build", "--iidfile", str(iidfile),
                    "-f", str(source / "services/tak/Containerfile"),
                    str(source / "services/tak")], check=True)
image = iidfile.read_text().strip()
if not image.startswith("sha256:"):
    raise RuntimeError("built image has no immutable content identity")
units_source = source / "services/quadlets"
images = {}
overrides = json.loads((trial / "arm-image-pins.json").read_text())
for filename in ("postgresql.container.disabled", "rabbitmq.container.disabled", "martin.container"):
    text = (units_source / filename).read_text()
    reference = next(line[6:] for line in text.splitlines() if line.startswith("Image="))
    name = filename.split(".")[0]
    reference = overrides.get(name, reference)
    subprocess.run(["podman", "pull", reference], check=True)
    architecture = run("podman", "image", "inspect", "--format", "{{.Architecture}}", reference)
    if architecture != "arm64":
        raise RuntimeError(f"{name} image is {architecture}, expected arm64")
    images[name] = reference

if not (env / "postgresql.env").exists():
    password = secrets.token_hex(24)
    files = {"postgresql.env": f"POSTGRES_USER=fmlots\nPOSTGRES_PASSWORD={password}\nPOSTGRES_DB=ots\n",
             "rabbitmq.env": f"RABBITMQ_DEFAULT_USER=fmlots\nRABBITMQ_DEFAULT_PASS={password}\n",
             "ots.env": f"SQLALCHEMY_DATABASE_URI=postgresql+psycopg://fmlots:{password}@postgresql/ots\nOTS_RABBITMQ_USERNAME=fmlots\nOTS_RABBITMQ_PASSWORD={password}\n"}
    for filename, content in files.items():
        path = env / filename
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as target:
            target.write(content)

for filename in ("postgresql.container", "rabbitmq.container", "opentakserver.container",
                 "eud-handler.container", "cot-parser.container", "ots.network"):
    text = (units_source / (filename + ".disabled")).read_text()
    text = text.replace("Image=TBD", "Image=" + image)
    name = filename.split(".")[0]
    if name in images:
        text = "\n".join("Image=" + images[name] if line.startswith("Image=") else line for line in text.splitlines()) + "\n"
    text = text.replace("systemd-networkd-wait-online@TBD.service", "fml-prototype-lan.service")
    text = text.replace("/var/lib/fml/ots", str(state / "ots"))
    text = text.replace("/var/lib/fml/postgresql", str(state / "postgresql"))
    text = text.replace("/run/fml/", str(env) + "/")
    (quadlets / filename).write_text(text)
    (quadlets / filename).chmod(0o600)
(units / "opentakserver.target").write_text((units_source / "opentakserver.target.disabled").read_text()
    .replace("WantedBy=multi-user.target", "WantedBy=default.target"))
(units / "fml-prototype-lan.service").write_text("""[Unit]
Description=Prototype Ethernet readiness; this is not a mesh gate
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'until grep -qx up /sys/class/net/eth0/operstate; do sleep 1; done'
""")
tile = state / "maps/mission.mbtiles"
if not tile.exists():
    # The one synthetic tile from test/bench/ingress-name-routing.sh.
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+M8AAAMBAQDJ/pLvAAAAAElFTkSuQmCC")
    with sqlite3.connect(tile) as db:
        db.execute("CREATE TABLE metadata (name text, value text)")
        db.execute("CREATE TABLE tiles (zoom_level integer, tile_column integer, tile_row integer, tile_data blob)")
        db.executemany("INSERT INTO metadata VALUES (?, ?)", [("name", "fml-synthetic"), ("format", "png"), ("minzoom", "0"), ("maxzoom", "0"), ("bounds", "-180,-85,180,85")])
        db.execute("INSERT INTO tiles VALUES (0, 0, 0, ?)", (png,))
martin = (units_source / "martin.container").read_text().replace("/var/lib/fml/maps/mission.mbtiles", str(tile))
martin += "\n[Install]\nWantedBy=default.target\n"
(quadlets / "martin.container").write_text(martin)
(quadlets / "martin.container").chmod(0o600)
(units / "fml-prototype-status.service").write_text(f"""[Unit]
Description=MULE prototype operator readout; no production readiness assertion
[Service]
WorkingDirectory={source}
Environment=PYTHONPATH={source}
ExecStart={source}/.venv/bin/python {source}/test/bench/operator-view.py --port 8090
[Install]
WantedBy=default.target
""")
manifest = {"source_revision": (source / "DEPLOYED_REVISION").read_text().strip(),
            "ots_image": image, "images": images,
            "article": "Pi 4 LAN service trial", "deviations": [
                "Ethernet readiness replaces unresolved production mesh gate",
                "Prototype state and environment files use the login account home",
                "microSD hosts prototype database state; ADR-050 excludes it as the production baseline",
                "PostgreSQL 16.15 and RabbitMQ 3.13.7-management use separately resolved ARM-capable candidate digests; production pins are unchanged",
                "No RF settings, mesh, EUD AP, authentication ingress or automatic recovery are claimed",
                "Synthetic map tile only; operator readout is the existing bench increment"]}
(trial / "deployment.json").write_text(json.dumps(manifest, indent=2) + "\n")
run("systemctl", "--user", "daemon-reload")
subprocess.run(["systemctl", "--user", "reset-failed"], check=True)
run("systemctl", "--user", "enable", "opentakserver.target", "fml-prototype-status.service")
subprocess.run(["systemctl", "--user", "start", "opentakserver.target", "martin.service", "fml-prototype-status.service"], check=True)
print(json.dumps(manifest))
print(run("systemctl", "--user", "is-active", "opentakserver.target", "opentakserver", "eud-handler", "cot-parser", "postgresql", "rabbitmq", "martin", "fml-prototype-status"))
