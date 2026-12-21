#!/bin/bash
# B-6: the TAK host's web front end stays closed until OpenTAKServer's
# published default administrator password is replaced, through a real boot
# with systemd as PID 1. For a machine with Docker that can run a privileged
# container; not CI, and never a node.
#
# Usage: test/ftx-2027-iec/bootstrap-cold-boot.sh [OUT.json]
#
# It renders the example host (ftx_render.py, mule-a) and boots an Ubuntu
# 24.04 container holding the host's rendered nginx drop-in and bootstrap unit,
# the real ots_bootstrap.py, and nginx. OpenTAKServer itself is a stand-in on
# 127.0.0.1:8081, where ots_config.py puts it (nginx is its only front end).
# Each case is a fresh boot:
#   1. the bootstrap fails (no administrator secret): nginx stays down and
#      nothing listens on port 80, and starting nginx by hand is refused;
#   2. OpenTAKServer fails to start: the bootstrap never runs and nginx stays
#      down;
#   3. the bootstrap succeeds: nginx starts, after it, and serves;
#   4. on that running host the bootstrap is restarted and fails (a live
#      change gone wrong): nginx stops and stays down.
# `SIMULATED`: no Pi, no Debian 13, no real OpenTAKServer.

set -eu
OUT=${1:-/tmp/bootstrap-cold-boot.json}
SRC=$(cd "$(dirname "$0")/../.." && pwd)
WORK=$(mktemp -d /tmp/ftx-cold-boot.XXXXXX)
IMAGE=ftx-bootstrap-cold-boot
BOX=""
results=""
check() {
  name=$1
  shift
  if "$@" >/dev/null 2>&1; then r=true; else r=false; fi
  printf '%-72s %s\n' "$name" "$r"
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
(work / "secrets.env").write_text("WIFI_PSK=example-only-passphrase\n")
os.chmod(work / "secrets.env", 0o600)
r.render(yaml.safe_load((ex / "deployment.yml").read_text()),
         yaml.safe_load((ex / "nodes/mule-a.yml").read_text()),
         r.read_secrets(work / "secrets.env"), work / "root")
PY

ctx=$WORK/image
mkdir -p "$ctx/etc/systemd/system/nginx.service.d" "$ctx/repo"
cp "$WORK/root/etc/systemd/system/nginx.service.d/ftx-bootstrap.conf" \
  "$ctx/etc/systemd/system/nginx.service.d/"
cp "$WORK/root/etc/systemd/system/ftx-ots-bootstrap.service" "$ctx/etc/systemd/system/"
cp "$SRC/os/ftx-2027-iec/ots_bootstrap.py" "$ctx/repo/"
# The stand-in answers on OpenTAKServer's address unless told to fail.
cat >"$ctx/etc/systemd/system/opentakserver.service" <<'EOF'
[Unit]
Description=OpenTAKServer stand-in for the cold boot test
[Service]
ExecStartPre=/bin/sh -c '! test -e /etc/ftx-test/ots-fails'
ExecStart=/usr/bin/python3 -m http.server --bind 127.0.0.1 8081
[Install]
WantedBy=multi-user.target
EOF
cat >"$ctx/Dockerfile" <<'EOF'
FROM docker.io/library/ubuntu@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09
RUN apt-get update -qq \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
    systemd systemd-sysv nginx-light python3 curl iproute2 >/dev/null \
 && apt-get clean \
 && sed -i '/listen \[::\]/d' /etc/nginx/sites-available/default
COPY etc/ /etc/
COPY repo/ots_bootstrap.py /opt/fml-ftx/repo/os/ftx-2027-iec/ots_bootstrap.py
RUN systemctl enable opentakserver.service ftx-ots-bootstrap.service nginx.service
CMD ["/sbin/init"]
EOF
docker build -q -t "$IMAGE" "$ctx" >/dev/null

boot() {
  # $1: a shell line run in the stopped container's files before it boots.
  BOX=$(docker create --privileged --cgroupns=host \
    -v /sys/fs/cgroup:/sys/fs/cgroup:rw --tmpfs /run --tmpfs /run/lock "$IMAGE")
  mkdir -p "$WORK/case"
  rm -rf "$WORK/case"/*
  sh -c "$1"
  docker cp "$WORK/case/." "$BOX:/" >/dev/null
  docker start "$BOX" >/dev/null
  for _ in $(seq 60); do
    docker exec "$BOX" systemctl is-system-running 2>/dev/null |
      grep -qE '^(running|degraded)$' && break
    sleep 1
  done
}
in_box() { docker exec "$BOX" "$@"; }
not() { ! "$@"; }
listens() { in_box sh -c "ss -Hltn 'sport = :80' | grep -q ."; }
state() { in_box systemctl show -P ActiveState "$1"; }
stop_box() {
  docker rm -f "$BOX" >/dev/null
  BOX=""
}

# 1. The bootstrap fails: the host has no administrator secret yet.
boot ":"
check "bootstrap fails: the bootstrap unit failed" test "$(state ftx-ots-bootstrap)" = failed
check "bootstrap fails: nginx is not running" test "$(state nginx)" != active
check "bootstrap fails: nothing listens on port 80" not listens
check "bootstrap fails: starting nginx by hand is refused" not in_box systemctl start nginx
check "bootstrap fails: still nothing listens on port 80" not listens
stop_box

# 2. OpenTAKServer does not start.
boot "mkdir -p '$WORK/case/etc/ftx-test' && touch '$WORK/case/etc/ftx-test/ots-fails'"
check "server fails: the server unit failed" test "$(state opentakserver)" = failed
check "server fails: the bootstrap never ran" test "$(state ftx-ots-bootstrap)" = inactive
check "server fails: nginx is not running" test "$(state nginx)" != active
check "server fails: nothing listens on port 80" not listens
stop_box

# 3. The bootstrap succeeds (its work stood in for by true).
d=$WORK/case/etc/systemd/system/ftx-ots-bootstrap.service.d
boot "mkdir -p '$d' && printf '[Service]\nExecStart=\nExecStart=/bin/true\n' >'$d/test.conf'"
check "bootstrap succeeds: the bootstrap unit is active" test "$(state ftx-ots-bootstrap)" = active
check "bootstrap succeeds: nginx is running" test "$(state nginx)" = active
check "bootstrap succeeds: port 80 answers" in_box curl -fsS -o /dev/null http://127.0.0.1/
boot_done=$(in_box systemctl show -P ActiveEnterTimestampMonotonic ftx-ots-bootstrap)
nginx_up=$(in_box systemctl show -P ExecMainStartTimestampMonotonic nginx)
check "bootstrap succeeds: nginx started after the bootstrap finished" test "$nginx_up" -ge "$boot_done"

# 4. On that host, the bootstrap is changed and restarted, and fails.
in_box rm -rf /etc/systemd/system/ftx-ots-bootstrap.service.d
in_box systemctl daemon-reload
in_box systemctl restart ftx-ots-bootstrap >/dev/null 2>&1 || true
check "live failure: the bootstrap unit failed" test "$(state ftx-ots-bootstrap)" = failed
check "live failure: nginx stopped" test "$(state nginx)" != active
check "live failure: nothing listens on port 80" not listens
systemd_version=$(in_box systemctl --version | head -1)
stop_box

printf '{"tier": "SIMULATED", "when": "%s", "script": "test/ftx-2027-iec/bootstrap-cold-boot.sh", "systemd": "%s", "results": {%s}}\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$systemd_version" "${results%,}" >"$OUT"
case "$results" in
  *false*) echo "SOME FAILED: $OUT" && exit 1 ;;
  *) echo "ALL PASS: $OUT" ;;
esac
