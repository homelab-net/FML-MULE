#!/bin/bash
# A laptop cabled to a node's Ethernet port reaches SSH on the node's
# administrator address while the port is a batman-adv hard interface
# (Program Owner, 2026-12-19: "SSH with the device credentials is acceptable
# over any means"; templates/uplink.network). For a Linux VM or machine with
# the batman-adv module; not CI.
#
# Usage: sudo test/ftx-2027-iec/admin-cable.sh [OUT.json]
#
# Two network namespaces joined by a veth pair: the node, whose eth0 is a
# member of bat0 after its anchor (as ftx_mesh.py adds it) and holds
# 169.254.77.1/16, and a laptop that runs no batman-adv and holds the kind of
# address a laptop takes for itself when no DHCP server answers. A stand-in
# listener on port 22 answers for sshd. WHAT A PASS SHOWS: IPv4 to and from
# an address on a batman-adv hard interface still works, so the address does
# not take the port from the mesh. `SIMULATED`: no Pi, no real cable, no sshd.

set -eu
OUT=${1:-/tmp/admin-cable.json}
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
cleanup() {
  ip netns del ftxnode 2>/dev/null || true
  ip netns del ftxlaptop 2>/dev/null || true
}
trap cleanup EXIT
cleanup
modprobe batman-adv
ip netns add ftxnode
ip netns add ftxlaptop
ip link add eth0 netns ftxnode type veth peer name eth0 netns ftxlaptop
ip -n ftxnode link add bat0anchor type dummy
ip -n ftxnode link add bat0 type batadv
ip netns exec ftxnode batctl meshif bat0 interface add bat0anchor
# FML-ADR-056: bridge loop avoidance off, as every FTX node has it.
ip netns exec ftxnode batctl meshif bat0 bridge_loop_avoidance 0
ip netns exec ftxnode batctl meshif bat0 interface add eth0
ip -n ftxnode link set bat0anchor up
ip -n ftxnode link set bat0 up
ip -n ftxnode link set eth0 up
ip -n ftxnode addr add 169.254.77.1/16 dev eth0
ip -n ftxlaptop link set eth0 up
ip -n ftxlaptop addr add 169.254.31.7/16 dev eth0
sleep 2
check "the node's Ethernet port is an active batman-adv hard interface" ip netns exec ftxnode sh -c 'batctl meshif bat0 interface | grep -q "eth0: active"'
ip netns exec ftxnode python3 -c 'import socket; s = socket.socket(); s.settimeout(20); s.bind(("169.254.77.1", 22)); s.listen(); c, _ = s.accept(); c.close()' &
sleep 1
check "a laptop without batman-adv reaches port 22 on the administrator address" ip netns exec ftxlaptop python3 -c 'import socket; socket.create_connection(("169.254.77.1", 22), 5).close()'
wait
check "the port is still a batman-adv hard interface afterwards" ip netns exec ftxnode sh -c 'batctl meshif bat0 interface | grep -q "eth0: active"'
printf '{"tier": "SIMULATED", "when": "%s", "script": "test/ftx-2027-iec/admin-cable.sh", "results": {%s}}\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${results%,}" >"$OUT"
case "$results" in
  *false*) echo "SOME FAILED" && exit 1 ;;
  *) echo "ALL PASS: $OUT" ;;
esac
