#!/bin/bash
# mule.local and the bridge rules (templates/bridge-filter.nft, avahi-daemon.conf;
# backlog B-25), on two stand-in nodes. For a Linux VM or machine with nftables,
# network namespaces and avahi-daemon; not CI.
#
# Usage: sudo test/ftx-2027-iec/bridge-filter.sh [OUT.json]
#   AVAHI=/path/to/avahi-daemon    another avahi-daemon (default: the one on PATH)
#   PYTHON=/path/to/python3        a Python with PyYAML, for the renderer
#
# Four network namespaces: two nodes, each a bridge br0 with its access point
# port and its mesh port bat0, the two bat0 ports cabled to each other as the
# mesh would join them, and a phone on each access point. Each node gets the
# rendered bridge-filter.nft, avahi-daemon.conf and avahi-hosts of the example
# mule-a or mule-b. The checks run twice: first without the rules, where a node
# answers the other's phones, then with them. WHAT A PASS SHOWS: each phone is
# answered for mule.local by its own node only, always with the TAK host's
# address (B-115), ordinary multicast still crosses the mesh, and a phone that gives
# itself an address in the node join range, or the administration cable's,
# reaches nothing. `SIMULATED`: veth
# pairs, not a radio; no batman-adv; no real phone's resolver.

set -eu
OUT=${1:-/tmp/bridge-filter.json}
AVAHI=${AVAHI:-avahi-daemon}
PYTHON=${PYTHON:-python3}
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
results=""
check() {
  name=$1
  shift
  if "$@" >/dev/null 2>&1; then r=true; else r=false; fi
  printf '%-72s %s\n' "$name" "$r"
  results="$results\"$name\": $r,"
}
[ "$(id -u)" -eq 0 ] || {
  echo "run as root" >&2
  exit 1
}
work=$(mktemp -d)
cleanup() {
  for p in "$work"/*.pid; do
    if [ -e "$p" ]; then kill "$(cat "$p")" 2>/dev/null || true; fi
  done
  for ns in ftxna ftxnb ftxpa ftxpb; do ip netns del "$ns" 2>/dev/null || true; done
  rm -rf "$work"
}
trap cleanup EXIT
for ns in ftxna ftxnb ftxpa ftxpb; do ip netns del "$ns" 2>/dev/null || true; done

# The renderer's own files for the two example nodes.
printf 'WIFI_PSK=example-only-passphrase\n' >"$work/secrets.env"
chmod 600 "$work/secrets.env"
for n in a b; do
  "$PYTHON" "$ROOT/os/ftx-2027-iec/ftx_render.py" render \
    --deployment "$ROOT/os/ftx-2027-iec/examples/deployment.yml" \
    --node "$ROOT/os/ftx-2027-iec/examples/nodes/mule-$n.yml" \
    --secrets "$work/secrets.env" --out "$work/mule-$n" >/dev/null
done
ap=$("$PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1]))["ap_interface"])' "$work/mule-a/etc/fml-ftx/node.json")
join=$(sed -n 's/.*ip saddr \([0-9./]*\) drop.*/\1/p' "$work/mule-a/etc/fml-ftx/bridge-filter.nft" | head -n 1)
joiner=${join%.0/24}.9

ip netns add ftxna
ip netns add ftxnb
ip netns add ftxpa
ip netns add ftxpb
ip link add bat0 netns ftxna type veth peer name bat0 netns ftxnb
ip link add "$ap" netns ftxna type veth peer name eth0 netns ftxpa
ip link add "$ap" netns ftxnb type veth peer name eth0 netns ftxpb
i=1
for n in ftxna ftxnb; do
  ip -n "$n" link add br0 type bridge
  ip -n "$n" link set br0 address "02:00:00:00:00:0$i"
  ip -n "$n" link set bat0 master br0
  ip -n "$n" link set "$ap" master br0
  ip -n "$n" link set lo up
  for l in bat0 "$ap" br0; do ip -n "$n" link set "$l" up; done
  ip -n "$n" addr add "10.77.0.$i/16" dev br0
  # Or the kernel's own source check may drop what the bridge rule should.
  for c in all br0; do ip netns exec "$n" sysctl -qw "net.ipv4.conf.$c.rp_filter=0"; done
  i=$((i + 1))
done
ip -n ftxpa link set lo up
ip -n ftxpb link set lo up
ip -n ftxpa link set eth0 up
ip -n ftxpb link set eth0 up
ip -n ftxpa addr add 10.77.1.10/16 dev eth0
ip -n ftxpb addr add 10.77.2.10/16 dev eth0
sleep 1

avahi_start() { # node letter
  conf="$work/avahi-$1.conf"
  # Only what a namespace without D-Bus needs: the rendered file, and no D-Bus.
  sed 's/^\[server\]$/[server]\nenable-dbus=no/' "$work/mule-$1/etc/fml-ftx/avahi-daemon.conf" >"$conf"
  ip netns exec "ftxn$1" unshare -m sh -c \
    'mount --bind "$2" /etc/avahi/hosts && { mount -t tmpfs none /run/avahi-daemon 2>/dev/null || { mkdir -p /run/avahi-daemon && mount -t tmpfs none /run/avahi-daemon; }; } && exec "$0" --no-drop-root --no-chroot --no-rlimits -f "$1"' \
    "$AVAHI" "$conf" "$work/mule-$1/etc/fml-ftx/avahi-hosts" >"$work/avahi-$1.log" 2>&1 &
  echo $! >"$work/avahi-$1.pid"
  # It asks whether the name is taken before it answers: wait until it says so.
  for _ in $(seq 20); do
    if grep -q 'mule.local" successfully established' "$work/avahi-$1.log"; then break; fi
    sleep 1
  done
  sleep 2
}
avahi_stop() {
  for n in a b; do
    if [ -e "$work/avahi-$n.pid" ]; then kill "$(cat "$work/avahi-$n.pid")" 2>/dev/null || true; fi
    rm -f "$work/avahi-$n.pid"
  done
  sleep 1
}
ask() { # phone namespace, own address, expected answer
  got=$(ip netns exec "$1" "$PYTHON" "$HERE/mdns_ask.py" mule.local "$2" 3 | tr '\n' ' ')
  printf '    %s asked mule.local: %s\n' "$1" "${got:-nothing}" >&2
  [ "$got" = "$3 " ]
}
hears() { # phone namespace, own address: is the name answered at all
  [ -n "$(ip netns exec "$1" "$PYTHON" "$HERE/mdns_ask.py" mule.local "$2" 3)" ]
}
crosses() { # from namespace, from address, to namespace, group, to address
  ip netns exec "$3" "$PYTHON" -c 'import socket,struct,sys
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
s.bind(("",6969)); s.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton(sys.argv[1])+socket.inet_aton(sys.argv[2]))
s.settimeout(4); s.recvfrom(100)' "$4" "$5" &
  l=$!
  sleep 1
  ip netns exec "$1" "$PYTHON" -c 'import socket,sys
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
s.setsockopt(socket.IPPROTO_IP,socket.IP_MULTICAST_IF,socket.inet_aton(sys.argv[1]))
[s.sendto(b"sa",(sys.argv[2],6969)) for _ in range(3)]' "$2" "$4"
  wait "$l"
}
reaches() { # from namespace, source address, to namespace, to address
  ip netns exec "$3" "$PYTHON" -c 'import socket,sys
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind((sys.argv[1],9999)); s.settimeout(3); s.recvfrom(100)' "$4" &
  l=$!
  sleep 1
  ip netns exec "$1" "$PYTHON" -c 'import socket,sys
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind((sys.argv[1],0))
[s.sendto(b"x",(sys.argv[2],9999)) for _ in range(3)]' "$2" "$4"
  wait "$l"
}
not() { ! "$@"; }

echo "without the bridge rules:"
avahi_start a
check "without the rules, node A answers the phone on node B" ask ftxpb 10.77.2.10 10.77.0.1
ip -n ftxpa addr add "$joiner/16" dev eth0
check "without the rules, a phone with a join-range address reaches its node" reaches ftxpa "$joiner" ftxna 10.77.0.1
ip -n ftxpa addr del "$joiner/16" dev eth0
ip -n ftxpa addr add 169.254.31.7/16 dev eth0
check "without the rules, a phone with a cable address reaches its node" reaches ftxpa 169.254.31.7 ftxna 10.77.0.1
ip -n ftxpa addr del 169.254.31.7/16 dev eth0
avahi_stop

echo "with the bridge rules:"
for n in a b; do
  ip netns exec "ftxn$n" nft -f "$work/mule-$n/etc/fml-ftx/bridge-filter.nft"
done
check "the rules load a second time over themselves" ip netns exec ftxna nft -f "$work/mule-a/etc/fml-ftx/bridge-filter.nft"
avahi_start a
check "the phone on node A is answered with the TAK host's address" ask ftxpa 10.77.1.10 10.77.0.1
check "node A does not answer the phone on node B" not hears ftxpb 10.77.2.10
avahi_start b
check "node B answers its own phone, with the TAK host's address too" ask ftxpb 10.77.2.10 10.77.0.1
check "both answering, the phone on node A still gets that one address" ask ftxpa 10.77.1.10 10.77.0.1
check "ordinary multicast (TAK's 239.2.3.1) still crosses the mesh" crosses ftxpa 10.77.1.10 ftxpb 239.2.3.1 10.77.2.10
check "a phone still reaches the other node" reaches ftxpa 10.77.1.10 ftxnb 10.77.0.2
ip -n ftxpa addr add "$joiner/16" dev eth0
check "a phone with a join-range address reaches nothing on its own node" not reaches ftxpa "$joiner" ftxna 10.77.0.1
check "nor the other node" not reaches ftxpa "$joiner" ftxnb 10.77.0.2
ip -n ftxpa addr del "$joiner/16" dev eth0
ip -n ftxpa addr add 169.254.31.7/16 dev eth0
check "a phone with an administration cable address reaches nothing (B-39)" not reaches ftxpa 169.254.31.7 ftxna 10.77.0.1
ip -n ftxpa addr del 169.254.31.7/16 dev eth0
ip -n ftxnb addr add "$joiner/16" dev br0
check "a node joining with a join-range address from the mesh side still reaches the host" reaches ftxnb "$joiner" ftxna 10.77.0.1
avahi_stop

printf '{%s "simulated": true}\n' "$results" >"$OUT"
echo "results: $OUT"
case "$results" in *": false"*) exit 1 ;; esac
