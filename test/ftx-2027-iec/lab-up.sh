#!/bin/bash
# Start an FTX 2027 lab install's services by hand, without systemd as PID 1.
#
# Usage: sudo test/ftx-2027-iec/lab-up.sh [ADDRESS/PREFIX] [DOMAIN]
#        defaults: 10.77.0.1/16 ftx.lan (the example deployment)
#
# For a machine where `install.sh --lab` was run: a cloud container or a laptop.
# It creates a bridge br0 holding the node address, names the services in
# /etc/hosts, and starts PostgreSQL, RabbitMQ, the four OpenTAKServer processes,
# Martin, the setup wizard and nginx with the same commands the rendered units carry. The
# plain-TCP eud_handler is not started: the node does not install it. A field node
# uses the units instead; nothing here is used there.

set -eu

ADDR=${1:-10.77.0.1/16}
DOMAIN=${2:-ftx.lan}
IP=${ADDR%/*}
LOG=/var/log/fml-ftx-lab
mkdir -p "$LOG"

# The two isolated runners start us from PID 1 in a private mount
# namespace. The runner host name can already resolve to an address
# outside the lab. Match install.sh's loopback-only Erlang bindings.
if [ "${FTX_PRIVATE_HOSTS:-}" = 1 ]; then
  [ "$PPID" = 1 ] || exit 1
  hosts=$(mktemp)
  printf '127.0.0.1 localhost\n127.0.0.1 %s %s\n::1 localhost\n' \
    "$(hostname)" "$(hostname -s)" >"$hosts"
  chmod 0644 "$hosts"
  mount --bind "$hosts" /etc/hosts
  rm -f "$hosts"

  # Disposable native HTTPS trial. As for /etc/hosts above, only this
  # mount namespace sees the replacement. Never edit the installed site.
  site=/etc/nginx/sites-available/ftx-ots
  selection=$(mktemp)
  python3 - "$(dirname "$0")" "$site" >"$selection" <<'PYTHON'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from lab_smoke import lab_https_site
sys.stdout.write(lab_https_site(Path(sys.argv[2]).read_text()))
PYTHON
  chmod 0644 "$selection"
  mount --bind "$selection" "$site"
  rm -f "$selection"
  echo "LAB ONLY: 8443 and 8446 use the exercise HTTPS certificate"
fi

if ! ip link show br0 >/dev/null 2>&1; then
  # A bridge, as on the node; a dummy device is not available in every kernel.
  ip link add br0 type bridge
  ip addr add "$ADDR" dev br0
  ip link set br0 up
fi
for name in ots enroll maps status; do
  grep -q " $name.$DOMAIN\$" /etc/hosts || printf '%s %s.%s\n' "$IP" "$name" "$DOMAIN" >>/etc/hosts
done

# pg_ctlcluster(1), --skip-systemctl-redirect: "When running as root,
# pg_ctlcluster redirects actions to systemctl so running clusters are
# properly supervised by systemd." Without this option the isolated PID
# namespace sees the host's /run/systemd but has no usable service manager.
pg_lsclusters -h | grep -q online || pg_ctlcluster --skip-systemctl-redirect "$(pg_lsclusters -h | awk '{print $1; exit}')" main start
# As its own user, the way the distribution unit runs it; started as root in the
# first laboratory run it kept no log and its channels failed with 541.

pgrep -x beam.smp >/dev/null || runuser -u rabbitmq -- rabbitmq-server -detached
broker_ready=false
for _ in $(seq 1 30); do
  if rabbitmqctl -q status >/dev/null 2>&1; then
    broker_ready=true
    break
  fi
  sleep 2
done
if [ "$broker_ready" != true ]; then
  echo "RabbitMQ did not become ready inside the lab namespace" >&2
  for port in 4369 5672 25672; do
    if ss -Hntl "sport = :$port" | grep -q .; then
      echo "Local listener on $port" >&2
    fi
  done
  if ! getent ahostsv4 "$(hostname -s)" | grep -q '^127\.0\.0\.1 '; then
    echo "Local Erlang name does not resolve to the configured loopback" >&2
  fi
  exit 1
fi

ots() {
  # $1 log name, rest: the command the rendered unit's ExecStart runs
  name=$1
  shift
  pgrep -f "/opt/fml-ftx/ots-venv/bin/$*\$" >/dev/null && return 0
  (cd /var/lib/ots && runuser -u ots -- sh -c \
    'set -a; . /etc/fml-ftx/ots.env; set +a; exec "$@"' sh "/opt/fml-ftx/ots-venv/bin/$1" "${@:2}" \
    >>"$LOG/$name.log" 2>&1 &)
}
ots opentakserver opentakserver
api_ready=false
for _ in $(seq 1 60); do
  if curl -s -o /dev/null http://127.0.0.1:8081/api/health; then
    api_ready=true
    break
  fi
  sleep 2
done
if [ "$api_ready" != true ]; then
  echo "OpenTAKServer did not answer after RabbitMQ startup" >&2
  exit 1
fi
ots cot_parser cot_parser
# Only the disposable workload runner owns a restartable child group.
# All other startup paths keep the ordinary listener.
if [ "${FTX_MANAGED_LISTENER:-}" != 1 ] || [ "$PPID" != 1 ] || [ "${FTX_PRIVATE_HOSTS:-}" != 1 ]; then
  ots eud_handler_ssl eud_handler --ssl
  # The smoke test connects to 8089 at once; on 2026-12-18 one CI run
  # (#297, Offline FTX history) reached it before the listener had bound
  # and failed with "Connection refused". Wait for it, as for the API above.
  listener_ready=false
  for _ in $(seq 1 60); do
    if (exec 3<>/dev/tcp/127.0.0.1/8089) 2>/dev/null; then
      listener_ready=true
      break
    fi
    sleep 1
  done
  if [ "$listener_ready" != true ]; then
    echo "The TAK CoT listener did not open 8089" >&2
    exit 1
  fi
fi

# ftx-start-points.path and its service, without systemd: share the starting
# points each time the list changes.
if [ -f /etc/systemd/system/ftx-start-points.path ] &&
  ! pgrep -f "ftx-start-points-lab" >/dev/null; then
  # shellcheck disable=SC2016  # expanded by the inner shell
  (cd /var/lib/ots && runuser -u ots -- bash -c '
    set -a; . /etc/fml-ftx/ots.env; set +a
    list=/var/lib/fml-ftx/start/points.json shared=
    while sleep 1; do
      now=$(stat -c %i.%Y "$list" 2>/dev/null)
      [ "$now" != "$shared" ] || continue
      /opt/fml-ftx/ots-venv/bin/python -m opentakserver.ftx_start_points && shared=$now
    done' ftx-start-points-lab >>"$LOG/start-points.log" 2>&1 &)
fi

pgrep -f "/opt/fml-ftx/bin/martin" >/dev/null ||
  (runuser -u nobody -- /opt/fml-ftx/bin/martin --config /etc/fml-ftx/martin.yaml \
    >>"$LOG/martin.log" 2>&1 &)

# Close-up map views, with the limits its unit has.
pgrep -f "ftx_closeup.py" >/dev/null || {
  closeup=$(sed -n 's/^ExecStart=//p' /etc/systemd/system/ftx-closeup.service)
  # shellcheck disable=SC2086 # a command and its arguments
  (runuser -u nobody -- $closeup >>"$LOG/closeup.log" 2>&1 &)
}

# The setup wizard, as its unit runs it. No systemd here, so the root map
# install its path unit would start is run by hand (ftx_setup.py apply).
if [ -f /etc/systemd/system/ftx-setup.service ] &&
  ! pgrep -f "ftx_setup.py serve" >/dev/null; then
  (runuser -u ftx-setup -- /usr/bin/python3 \
    /opt/fml-ftx/repo/os/ftx-2027-iec/ftx_setup.py serve \
    --tools /opt/fml-ftx/repo/tools >>"$LOG/setup.log" 2>&1 &)
fi

if [ -f /etc/systemd/system/ftx-ots-bootstrap.service ]; then
  python3 /opt/fml-ftx/repo/os/ftx-2027-iec/ots_bootstrap.py \
    --secrets /etc/fml-ftx/ots-admin.env --previous /etc/fml-ftx/ots-admin.previous
fi
nginx -t -q
if pgrep -x nginx >/dev/null; then nginx -s reload; else nginx; fi

python3 /opt/fml-ftx/ftx_status.py --node /etc/fml-ftx/node.json --out /var/lib/fml-ftx/www
printf 'lab services started; logs in %s\n' "$LOG"
