#!/bin/bash
# Which radio batman-adv uses between two nodes when both links are up: the ALFA
# Wi-Fi link while it is sound, HaLow once it loses much, and back again.
# For a Linux VM with batman-adv, as root; not CI. About four minutes.
#
# Usage: sudo test/ftx-2027-iec/radio-preference.sh [OUT.json]
#
# Two network namespaces joined by two veth pairs named as the node's radios,
# with the penalties ftx_mesh.py itself sets. netem drops messages on the Wi-Fi
# stand-in. `SIMULATED`: no radio, and a real link loses in bursts, so the loss
# at which a real pair of nodes changes over is not known from this.

set -eu
OUT=${1:-/tmp/radio-preference.json}
WINDOW=20 # seconds: 64 messages at five a second, and some more
SRC=$(cd "$(dirname "$0")/../.." && pwd)
[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2 && exit 1; }
modprobe batman_adv
cleanup() { for n in a b; do ip netns del "pref$n" 2>/dev/null || true; done; }
trap cleanup EXIT
cleanup
in_node() {
  n=$1
  shift
  ip netns exec "pref$n" "$@"
}
for n in a b; do ip netns add "pref$n"; done
for radio in halow0 wmesh0; do # HaLow first, as a tie would favour it
  ip link add "$radio" netns prefa type veth peer name "$radio" netns prefb
done
for n in a b; do
  in_node "$n" ip link add bat0 type batadv
  in_node "$n" batctl meshif bat0 bridge_loop_avoidance 0 # FML-ADR-056
  # The node's own first member (templates/anchor.netdev): its address is the
  # originator, whichever radio carries the traffic.
  in_node "$n" ip link add bat0anchor mtu 1560 type dummy
  in_node "$n" ip link set bat0anchor up
  in_node "$n" ip link set bat0anchor master bat0
  for radio in halow0 wmesh0; do
    in_node "$n" ip link set "$radio" mtu 1560 up
    in_node "$n" ip link set "$radio" master bat0
  done
  # BATMAN_IV scores a link over its last 64 messages, one a second on a node.
  # Five a second here, so each step below can wait for a whole window.
  in_node "$n" batctl meshif bat0 orig_interval 200
  in_node "$n" ip link set bat0 up
done
penalties() { # $1: "set", or "off" for the run without them
  for n in a b; do
    in_node "$n" python3 - "$SRC/os/ftx-2027-iec/ftx_mesh.py" "$1" <<'PY'
import runpy, sys
m = runpy.run_path(sys.argv[1])
node = {"mesh_links": ["wmesh0", "halow0"],
        "mesh_drivers": {"wmesh0": "mt76x2u", "halow0": "morse"}}
want = m["radio_penalties"](node)
if sys.argv[2] == "off":
    want = dict.fromkeys(want, 0)
sys.exit(1 if m["prefer_faster"](want, m["inventory"]()) else 0)
PY
  done
}
loss() {
  for n in a b; do in_node "$n" tc qdisc replace dev wmesh0 root netem loss "$1%"; done
}
peer=$(in_node b cat /sys/class/net/bat0anchor/address)
count() { # looks in $1 seconds that found node a's best route on the Wi-Fi link
  wifi=0
  for _ in $(seq "$1"); do
    best=$(in_node a batctl meshif bat0 originators | grep "^ \* $peer" || true)
    case "$best" in
      *wmesh0]) wifi=$((wifi + 1)) ;;
      *halow0]) ;;
      *) echo "no route between the nodes: nothing measured" >&2 && exit 1 ;;
    esac
    sleep 1
  done
  echo $wifi
}
rows=""
note() {
  printf '%-52s Wi-Fi in %s of 10 looks\n' "$1" "$2"
  rows="$rows\"$1\": $2,"
}
penalties off
loss 10
sleep "$WINDOW"
off=$(count 10)
note "Wi-Fi losing 10%, no penalties" "$off"
loss 0
penalties set
sleep "$WINDOW"
clean=$(count 10)
note "both links clean" "$clean"
for pct in 10 20 30 40; do
  loss "$pct"
  sleep "$WINDOW"
  looks=$(count 10)
  note "Wi-Fi losing $pct%" "$looks"
done
loss 60
sleep "$WINDOW"
bad=$(count 10)
note "Wi-Fi losing 60%" "$bad"
loss 0
sleep "$WINDOW"
back=$(count 10)
note "Wi-Fi clean again" "$back"
printf '{"tier": "SIMULATED", "when": "%s", "script": "test/ftx-2027-iec/radio-preference.sh", "looks_in_10_on_the_wifi_link": {%s}, "messages_a_second": 5, "seconds_waited_after_each_change": %s}\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${rows%,}" "$WINDOW" >"$OUT"
if [ "$off" -lt 10 ] && [ "$clean" -eq 10 ] && [ "$bad" -eq 0 ] && [ "$back" -eq 10 ]; then
  echo "PASS: $OUT"
else
  echo "FAIL: $OUT" && exit 1
fi
