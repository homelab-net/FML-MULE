#!/bin/bash
# The TAK host's start-up gate against the machine's own systemd-networkd
# (BB-37): the drop-in in /run, `networkctl reload` over the system bus and
# Duplicate Address Detection, which mesh-hwsim.sh cannot reach from inside
# its namespaces. For a disposable Linux VM whose network systemd-networkd
# manages; not CI, and never a node.
#
# Usage: sudo test/ftx-2027-iec/host-gate-networkd.sh [OUT.json]
#
# It installs the host's rendered br0 files (ftx_render.py, the example
# host), runs the gate's own code (ftx_failover.run_gate) with its real
# probe, drop-in path and reload, and removes everything afterwards:
#   1. no other host: the gate waits for br0's carrier, serves, and networkd
#      gives br0 the address;
#   2. another host holds the address on a veth port of br0: the gate steps
#      down and br0 gets no address;
#   3. the gate's drop-in is written while the other host holds the address:
#      networkd's Duplicate Address Detection refuses it, the gate asks again
#      and steps down (the address race);
#   4. an old host comes back while this one serves and claims the address twice:
#      networkd drops it for good, and once the old host has stepped down the 15 s
#      check (ftx_failover.keep_address) takes it back (BB-104).
# `SIMULATED`: no Pi, no mesh, no radio.

set -eu
OUT=${1:-/tmp/host-gate-networkd.json}
SRC=$(cd "$(dirname "$0")/../.." && pwd)
WORK=$(mktemp -d /tmp/ftx-gate.XXXXXX)
NET=/etc/systemd/network
results=""
check() {
  name=$1
  shift
  if "$@" >/dev/null 2>&1; then r=true; else r=false; fi
  printf '%-70s %s\n' "$name" "$r"
  results="$results\"$name\": $r,"
}
[ "$(id -u)" -eq 0 ] || {
  echo "run as root" >&2
  exit 1
}
[ ! -e /sys/class/net/br0 ] || {
  echo "this machine already has a br0: not touching it" >&2
  exit 1
}
cleanup() {
  ip netns del ftxother 2>/dev/null || true
  rm -f "$NET/10-ftx-br0.netdev" "$NET/11-ftx-br0.network"
  rm -rf /run/systemd/network/11-ftx-br0.network.d
  networkctl reload 2>/dev/null || true
  ip link del br0 2>/dev/null || true
}
trap cleanup EXIT

python3 - "$SRC" "$WORK" <<'PY'
import os, sys
from pathlib import Path
src, work = sys.argv[1], Path(sys.argv[2])
sys.path.insert(0, f"{src}/os/ftx-2027-iec")
import ftx_render as r, yaml
ex = Path(src) / "os/ftx-2027-iec/examples"
(work / "secrets.env").write_text("WIFI_PSK=example-only-passphrase\n")
os.chmod(work / "secrets.env", 0o600)
r.render(yaml.safe_load((ex / "deployment.yml").read_text()),
         yaml.safe_load((ex / "nodes/mule-a.yml").read_text()),
         r.read_secrets(work / "secrets.env"), work / "root")
PY
install -m 0644 "$WORK/root$NET/10-ftx-br0.netdev" "$WORK/root$NET/11-ftx-br0.network" "$NET/"
networkctl reload
for _ in $(seq 20); do
  [ -e /sys/class/net/br0 ] && break
  sleep 0.5
done
check "networkd builds br0 from the host's files, with no address" sh -c '[ -e /sys/class/net/br0 ] && ! ip -4 -br addr show br0 | grep -q 10.77'

gate() {
  # $1 case name: run the gate's own code, as ftx-host-gate.service does.
  python3 - "$SRC" "$WORK" "$1" <<'PY'
import json, subprocess, sys
from pathlib import Path
src, work, case = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, f"{src}/os/ftx-2027-iec")
import ftx_failover as fo, yaml
ex = Path(src) / "os/ftx-2027-iec/examples"
here = work / case
here.mkdir()
(here / "nodes.json").write_text(json.dumps({"nodes": {}}))
got = fo.run_gate(
    yaml.safe_load((ex / "nodes/mule-a.yml").read_text()),
    yaml.safe_load((ex / "deployment.yml").read_text()),
    0, 2,
    answered=lambda a: fo.arp_answered(fo.BRIDGE, a),
    has_address=fo.bridge_has,
    link_up=lambda: fo.has_carrier(fo.BRIDGE),
    reload=lambda: subprocess.run(["networkctl", "reload"], check=True),
    registry=here / "nodes.json",
    heartbeat_file=here / "heartbeat.json",
    gate_file=here / "gate.json",
)
print(json.dumps(got))
(here / "result.json").write_text(json.dumps(got))
PY
}
action() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["action"])' "$WORK/$1/result.json"; }

# 1. No other host. br0 gets carrier from a port with nobody behind it, as
# a node's br0 gets it from bat0; networkd adds no static address before.
ip netns add ftxother
ip link add ftxport type veth peer name eth0 netns ftxother
ip link set ftxport master br0
ip link set ftxport up
ip -n ftxother link set eth0 up
gate alone
check "alone: the gate serves" test "$(action alone)" = serve
check "alone: networkd gives br0 the host address" sh -c 'ip -4 -br addr show br0 | grep -q "10.77.0.1/16"'
rm -f /run/systemd/network/11-ftx-br0.network.d/50-ftx-host-address.conf
networkctl reload
sleep 2
ip addr del 10.77.0.1/16 dev br0 2>/dev/null || true

# 2. Another host holds the address behind that port.
ip -n ftxother addr add 10.77.0.1/16 dev eth0
sleep 1
gate taken
check "another host: the gate steps down" test "$(action taken)" = step_down
check "another host: br0 gets no host address" sh -c '! ip -4 -br addr show br0 | grep -q "10.77.0.1"'

# 3. The address race: the gate asked while nobody held it, and the other
# host took it before networkd's Duplicate Address Detection ran.
ip -n ftxother addr del 10.77.0.1/16 dev eth0
ip neigh flush dev br0
python3 - "$SRC" "$WORK" <<'PY' &
import sys, time
from pathlib import Path
src, work = sys.argv[1], Path(sys.argv[2])
sys.path.insert(0, f"{src}/os/ftx-2027-iec")
import ftx_failover as fo
# Wake the other host the moment the gate writes its drop-in.
while not fo.HOST_ADDRESS_DROPIN.exists():
    time.sleep(0.05)
import subprocess
subprocess.run(
    ["ip", "-n", "ftxother", "addr", "add", "10.77.0.1/16", "dev", "eth0"], check=True
)
PY
gate race
wait
check "race: networkd's address check refuses it and the gate steps down" test "$(action race)" = step_down
check "race: br0 gets no host address" sh -c '! ip -4 -br addr show br0 | grep -q "10.77.0.1"'

# 4. The old host is back, says twice that the address is its own, steps down.
ip -n ftxother addr del 10.77.0.1/16 dev eth0
ip neigh flush dev br0
gate serving
check "old host back: this one had the address" sh -c 'ip -4 -br addr show br0 | grep -q "10.77.0.1/16"'
ip netns exec ftxother python3 - "$SRC" <<'PY'
import socket, sys, time
from pathlib import Path
sys.path.insert(0, f"{sys.argv[1]}/os/ftx-2027-iec")
import ftx_failover as fo
mac = bytes.fromhex(Path("/sys/class/net/eth0/address").read_text().strip().replace(":", ""))
address = socket.inet_aton("10.77.0.1")
frame = bytearray(fo.arp_frame(mac, address))
frame[28:32] = address  # the sender's address: an announcement, RFC 5227 section 2.3
with socket.socket(socket.AF_PACKET, socket.SOCK_RAW) as s:
    s.bind(("eth0", 0))
    for _ in range(3):
        s.send(bytes(frame))
        time.sleep(1)
PY
sleep 1
check "old host back: networkd drops the address" sh -c '! ip -4 -br addr show br0 | grep -q "10.77.0.1"'
sleep 20
check "old host gone: networkd does not take the address back" sh -c '! ip -4 -br addr show br0 | grep -q "10.77.0.1"'
python3 - "$SRC" "$WORK" <<'PY'
import json, subprocess, sys
from pathlib import Path
src, work = sys.argv[1], Path(sys.argv[2])
sys.path.insert(0, f"{src}/os/ftx-2027-iec")
import ftx_failover as fo, yaml
ex = Path(src) / "os/ftx-2027-iec/examples"
here = work / "back"
here.mkdir()
(here / "nodes.json").write_text(json.dumps({"nodes": {}}))
deployment = yaml.safe_load((ex / "deployment.yml").read_text())
got = fo.keep_address(
    deployment["lan"]["authority_address"],
    lambda: fo.run_gate(
        yaml.safe_load((ex / "nodes/mule-a.yml").read_text()),
        deployment, 0, 2,
        answered=lambda a: fo.arp_answered(fo.BRIDGE, a),
        has_address=fo.bridge_has,
        link_up=lambda: fo.has_carrier(fo.BRIDGE),
        reload=lambda: subprocess.run(["networkctl", "reload"], check=True),
        registry=here / "nodes.json",
        heartbeat_file=here / "heartbeat.json",
        gate_file=here / "gate.json",
    ),
    passed=lambda: True,
    failed_file=here / "failed",
    gate_file=here / "gate.json",
)
(here / "result.json").write_text(json.dumps(got))
PY
check "the 15 s check: this host serves again" test "$(action back)" = serve
check "the 15 s check: br0 has the host address again" sh -c 'ip -4 -br addr show br0 | grep -q "10.77.0.1/16"'

printf '{"tier": "SIMULATED", "when": "%s", "script": "test/ftx-2027-iec/host-gate-networkd.sh", "systemd": "%s", "results": {%s}}\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(systemctl --version | head -1)" "${results%,}" >"$OUT"
for c in alone taken race serving back; do printf '%s: %s\n' "$c" "$(cat "$WORK/$c/result.json")"; done
case "$results" in
  *false*) echo "SOME FAILED: $WORK" && exit 1 ;;
  *) echo "ALL PASS: $OUT" ;;
esac
