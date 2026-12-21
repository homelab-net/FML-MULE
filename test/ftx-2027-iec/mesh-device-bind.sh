#!/bin/bash
# PR #296's finding, kept: a mesh radio's wpa_supplicant@ stops when the radio
# is unplugged, and starts again when it is plugged back in. For a machine with
# Docker that can run a privileged container; not CI, and never a node.
#
# Usage: test/ftx-2027-iec/mesh-device-bind.sh [OUT.json] [--without-device-conf|--without-wants]
#
# It renders a node with a Wi-Fi mesh link (ftx_render.py) and boots an Ubuntu
# 24.04 container with systemd 255 and udev, holding the rendered
# wpa_supplicant@wmesh0 drop-ins and the device link install.sh makes (its own
# loop lines, run for wmesh0). A veth named wmesh0 stands in for the radio:
# adding it is a plug, deleting it an unplug. The supplicant is a stand-in too
# (a real one needs a radio): by default it exits when its interface goes, as
# the worst case racing the stop; case 6 uses one that never notices.
#   1. plugged: the supplicant starts by itself;
#   2. unplugged: it stops, and is not restarted in a loop;
#   3. plugged again: it starts by itself;
#   4. killed: ftx-restart.conf's Restart=always starts it again;
#   5. stopped by hand: it stays stopped;
#   6. a supplicant that outlives its radio is stopped all the same.
# --without-device-conf and --without-wants leave one half out, to show what
# each half does. Container only: systemd tracks devices once re-executed after
# udev is up (`systemctl daemon-reexec`); a node boots with udev.
# `SIMULATED`: no radio, no Pi, no Debian 13, no real wpa_supplicant.

set -eu
OUT=${1:-/tmp/mesh-device-bind.json}
WITHOUT=${2:-}
SRC=$(cd "$(dirname "$0")/../.." && pwd)
WORK=$(mktemp -d /tmp/ftx-device-bind.XXXXXX)
IMAGE=ftx-mesh-device-bind
BOX=""
results=""
check() {
  name=$1
  shift
  if "$@" >/dev/null 2>&1; then r=true; else r=false; fi
  printf '%-64s %s\n' "$name" "$r"
  results="$results\"$name\": $r,"
}
finish() {
  [ -z "$BOX" ] || docker rm -f "$BOX" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap finish EXIT

python3 - "$SRC" "$WORK" <<'PY'
import os, sys
from pathlib import Path
src, work = sys.argv[1], Path(sys.argv[2])
sys.path.insert(0, f"{src}/os/ftx-2027-iec")
import ftx_render as r, yaml
ex = Path(src) / "os/ftx-2027-iec/examples"
(work / "secrets.env").write_text(
    "WIFI_PSK=example-only-passphrase\nMESH_SAE=example-mesh-pass\n"
)
os.chmod(work / "secrets.env", 0o600)
node = yaml.safe_load((ex / "nodes/mule-b.yml").read_text())
node["mesh_links"] = [{"interface": r.MESH_NAMES["wifi"], "bearer": "wifi"}]
r.render(yaml.safe_load((ex / "deployment.yml").read_text()), node,
         r.read_secrets(work / "secrets.env"), work / "root")
PY

drop=etc/systemd/system/wpa_supplicant@wmesh0.service.d
ctx=$WORK/image
mkdir -p "$ctx/$drop"
cp "$WORK/root/$drop/ftx-restart.conf" "$ctx/$drop/"
[ "$WITHOUT" = --without-device-conf ] || cp "$WORK/root/$drop/ftx-device.conf" "$ctx/$drop/"
# install.sh's own lines for each mesh link, run for wmesh0 in the image.
awk '/^for m in \$mesh_links; do$/ {on = 1; next} on && /^done$/ {exit} on' \
  "$SRC/os/ftx-2027-iec/install.sh" >"$ctx/mesh-loop.sh"
grep -q 'device.wants' "$ctx/mesh-loop.sh"
cat >"$ctx/Dockerfile" <<'EOF'
FROM docker.io/library/ubuntu@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
RUN apt-get update -qq \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
    systemd systemd-sysv udev wpasupplicant iproute2 >/dev/null \
 && apt-get clean
COPY etc/ /etc/
COPY mesh-loop.sh /root/mesh-loop.sh
RUN m=wmesh0 units="" sh -eu /root/mesh-loop.sh
CMD ["/sbin/init"]
EOF
if [ "$WITHOUT" = --without-wants ]; then
  echo 'RUN unlink /etc/systemd/system/sys-subsystem-net-devices-wmesh0.device.wants/wpa_supplicant@wmesh0.service' >>"$ctx/Dockerfile"
fi
docker build -q -t "$IMAGE" "$ctx" >/dev/null

in_box() { docker exec "$BOX" "$@"; }
not() { ! "$@"; }
state() { in_box systemctl show -P ActiveState wpa_supplicant@wmesh0.service; }
is() { test "$(state)" = "$1"; }
plug() { in_box ip link add wmesh0 type veth peer name wpeer0; }
unplug() { in_box ip link del wmesh0; }
# Wait up to $2 s for the supplicant to reach state $1.
becomes() {
  for _ in $(seq "$(($2 * 5))"); do
    is "$1" && return 0
    sleep 0.2
  done
  is "$1"
}
stand_in() {
  # $1: the stand-in's command line.
  printf '[Service]\nExecStart=\nExecStart=%s\n' "$1" >"$WORK/zz-test.conf"
  docker cp "$WORK/zz-test.conf" "$BOX:/$drop/zz-test.conf" >/dev/null
  in_box systemctl daemon-reload
}

BOX=$(docker run -d --privileged --cgroupns=host \
  -v /sys/fs/cgroup:/sys/fs/cgroup:rw --tmpfs /run --tmpfs /run/lock "$IMAGE")
for _ in $(seq 60); do
  in_box systemctl is-system-running 2>/dev/null | grep -qE '^(running|degraded)$' && break
  sleep 1
done
in_box systemctl daemon-reexec
sleep 2
stand_in '/bin/sh -c "while [ -e /sys/class/net/%I ]; do sleep 0.2; done; exit 1"'

check "before any radio: the supplicant is not running" not is active
plug
check "1. plugged: the supplicant starts by itself" becomes active 5
unplug
check "2. unplugged: the supplicant stops" becomes inactive 5
sleep 8
check "2. unplugged: no restart loop after 8 s (RestartSec=5)" is inactive
plug
check "3. plugged again: the supplicant starts by itself" becomes active 5
in_box systemctl kill -s KILL wpa_supplicant@wmesh0.service || true
sleep 1
check "4. killed: Restart=always starts it again" becomes active 8
in_box systemctl stop wpa_supplicant@wmesh0.service
sleep 8
check "5. stopped by hand: it stays stopped" is inactive
stand_in '/bin/sleep infinity'
in_box systemctl start wpa_supplicant@wmesh0.service
check "6. a supplicant that outlives its radio: running" becomes active 5
unplug
check "6. a supplicant that outlives its radio: stopped on unplug" becomes inactive 5
systemd_version=$(in_box systemctl --version | head -1)

printf '{"tier": "SIMULATED", "when": "%s", "script": "test/ftx-2027-iec/mesh-device-bind.sh", "variant": "%s", "systemd": "%s", "results": {%s}}\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${WITHOUT:-as rendered}" "$systemd_version" "${results%,}" >"$OUT"
case "$results" in
  *false*) echo "SOME FAILED: $OUT" && exit 1 ;;
  *) echo "ALL PASS: $OUT" ;;
esac
