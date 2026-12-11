"""Private, reversible recovery trial for TBR-HA-01 / FML-ADR-035.

Experimental bench settings; no production policy or trade closure asserted.
Uses native systemd supervision, not an original service controller.
"""
import json
import os
import subprocess
from pathlib import Path

os.umask(0o077)
services = ("opentakserver", "eud-handler", "cot-parser", "postgresql", "rabbitmq", "martin")
systemd = Path.home() / ".config/systemd/user"
quadlets = Path.home() / ".config/containers/systemd"
manifest = Path.home() / "mule-prototype/recovery-trial-manifest.json"
existing = json.loads(manifest.read_text()) if manifest.exists() else None
recovery = """# Experimental TBR-HA-01 bench values, not mission timing requirements.
# Native systemd v257 source:
# https://raw.githubusercontent.com/systemd/systemd/v257/man/systemd.service.xml
# Restart default quote: "the service will not be restarted."
# Omitting Restart returns to no automatic recovery.
# RestartSec default quote: "Defaults to 100ms."
# Omitting RestartSec returns to that short manager default.
# RestartMode quote: "Dependent units are not notified of these temporary failures."
# Omitting RestartMode returns to normal failed/inactive transitions.
# https://raw.githubusercontent.com/systemd/systemd/v257/man/systemd.unit.xml
# infinity quote: "limit the total number of start attempts"
# Omitting the limit uses this node's measured manager defaults: 10s, 5 starts.
# Five starts total is an experimental cap, including manual starts;
# reset-failed is the explicit administrative recovery after exhaustion.
[Unit]
StartLimitIntervalSec=infinity
StartLimitBurst=5
[Service]
Restart=always
RestartSec=10s
RestartMode=direct
"""
health = """# TBR-HA-01 prototype trial: existing checks become supervised failures.
# https://raw.githubusercontent.com/containers/podman/v5.4.2/docs/source/markdown/podman-systemd.unit.5.md
# Quote: 'The "kill" action in combination integrates best with systemd.'
# The default action is none; omission records unhealthy without killing.
[Container]
HealthOnFailure=kill
"""
broker = """# TBR-HA-01: an Erlang VM ping is weaker than application readiness.
# https://www.rabbitmq.com/docs/man/rabbitmq-diagnostics.8
# check_running quote: "if the RabbitMQ application is not running on the target node."
# Original/omitted override uses docker-entrypoint.sh rabbitmq-diagnostics -q ping.
# This checks the application, not client authentication or message delivery.
HealthCmd=docker-entrypoint.sh rabbitmq-diagnostics -q check_running
"""
planned = {}
for name in services:
    unit_file = quadlets / (name + ".container")
    assert unit_file.is_file(), name
    service_dropin = systemd / (name + ".service.d/90-prototype-recovery.conf")
    assert not service_dropin.exists() or (existing and service_dropin.read_text() == recovery), service_dropin
    planned[service_dropin] = recovery
    if "HealthCmd=" in unit_file.read_text():
        container_dropin = quadlets / (name + ".container.d/90-prototype-recovery.conf")
        assert not container_dropin.exists() or (existing and container_dropin.read_text() == health + (broker if name == "rabbitmq" else "")), container_dropin
        planned[container_dropin] = health + (broker if name == "rabbitmq" else "")
created = []
try:
    for path, content in planned.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(content)
            created.append(str(path))
except Exception:
    for path in created:
        Path(path).unlink()
    raise
manifest.write_text(json.dumps({"trade": "TBR-HA-01", "files_created": [str(p) for p in planned],
                               "scope": "prototype only", "trial_restart_delay_s": 10,
                               "trial_total_start_limit": 5}, indent=2) + "\n")
subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
verify_env = dict(os.environ)
runtime = Path(os.environ["XDG_RUNTIME_DIR"]) / "systemd"
verify_env["SYSTEMD_UNIT_PATH"] = ":".join(str(runtime / p) for p in ("generator", "generator.early", "generator.late")) + ":"
subprocess.run(["systemd-analyze", "--user", "verify", *(name + ".service" for name in services)], check=True, env=verify_env)
subprocess.run(["systemctl", "--user", "reset-failed", *(name + ".service" for name in services)], check=True)
print(json.dumps({"configured_services": list(services), "prototype_only": True}), flush=True)
subprocess.run(["systemctl", "--user", "show", *(name + ".service" for name in services),
                "-p", "Id", "-p", "Restart", "-p", "RestartUSec", "-p", "RestartMode",
                "-p", "StartLimitIntervalUSec", "-p", "StartLimitBurst"], check=True)
