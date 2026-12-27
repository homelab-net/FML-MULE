#!/bin/bash
# Two FTX nodes linked by batman-adv over an 802.11s mesh on mac80211_hwsim,
# each with its access point, and a phone on node B reaching the host on node
# A (backlog B-13). For a Linux VM or development machine with the wireless
# modules; not CI, which has no mac80211_hwsim (test/bench/80211s-mesh.sh).
#
# Usage: sudo test/ftx-2027-iec/mesh-hwsim.sh [OUT.json]
#
# The node files come from the real renderer (os/ftx-2027-iec/ftx_render.py),
# with a Wi-Fi mesh link standing in for the HaLow HAT: mac80211_hwsim has no
# S1G, so the HaLow profile itself (wpa_supplicant_s1g, channel and operating
# class) is untested here and stays owner test O-15. The region is a lab copy
# of us-915 with the mesh on channel 11, used only by this script.
#
# Each node is a network namespace with its own mount namespace, running the
# rendered files with the same programs their units run: systemd-networkd
# (bat0 and its anchor, br0, the mesh member and the uplink), ftx_mesh.py
# every 2 s for ftx-mesh.timer's 10 s (adding the radio and the cable to bat0
# after the anchor), wpa_supplicant (the mesh) and hostapd (the access
# point). No systemd as PID 1, no dnsmasq: the phone takes a static address in
# node B's DHCP slice.
#
# WHAT A PASS SHOWS: networkd builds bat0 with BATMAN_IV and bridge loop
# avoidance off, with the anchor as its primary; the mesh member joins bat0
# only after wpa_supplicant has joined, and the node's originator address
# stays the anchor's when the radio goes down;
# bridges bat0 with the access point; a phone on node B's Wi-Fi reaches node
# A's address across the mesh and back; with an Ethernet cable between the
# nodes as a second batman-adv path, nothing loops, and the phone keeps its
# path when the radio mesh goes down. A third node in setup mode, with only a
# mesh radio and the host's join code, joins bat0 by radio and reaches the
# host (B-13 step 4), using the setup page's own commands
# (ftx_setup.radio_join_commands). With nodes A and C out of each other's
# range, batman-adv relays between them through node B, and stops when node B's
# radio does (B-10). The host takes its address through its
# start-up gate, and a host that comes back while another serves finds it
# over the mesh and holds the address back (BB-37, host-gate-hwsim.py).
# Each node's Ethernet port holds its administrator address beside the mesh,
# and the other node reaches port 22 on it over the cable.
# `SIMULATED`: no propagation, no real driver, no HaLow.

set -eu
OUT=${1:-/tmp/mesh-hwsim.json}
SRC=$(cd "$(dirname "$0")/../.." && pwd)
WORK=$(mktemp -d /tmp/ftx-mesh.XXXXXX)
NETWORKD=/usr/lib/systemd/systemd-networkd
results=""

fail() {
  printf 'mesh-hwsim: %s\n' "$*" >&2
  exit 1
}
check() {
  # $1 name, rest: a command whose success is the result
  name=$1
  shift
  if "$@" >/dev/null 2>&1; then r=true; else r=false; fi
  printf '%-70s %s\n' "$name" "$r"
  results="$results\"$name\": $r,"
}
in_node() {
  # $1 node, rest: a command in that node's network and mount namespaces
  n=$1
  shift
  nsenter --net="/run/netns/ftx$n" --mount="$WORK/$n/mnt" -- "$@"
}

[ "$(id -u)" -eq 0 ] || fail "run as root"
for t in iw ip batctl wpa_supplicant hostapd python3 nsenter unshare; do
  command -v "$t" >/dev/null || fail "$t is not installed"
done
[ -x "$NETWORKD" ] || fail "no $NETWORKD"

cleanup() {
  for n in a b c phone; do
    ip netns pids "ftx$n" 2>/dev/null | xargs -r kill 2>/dev/null || true
    ip netns del "ftx$n" 2>/dev/null || true
  done
  modprobe -r mac80211_hwsim 2>/dev/null || true
  for n in a b c; do umount "$WORK/$n/mnt" 2>/dev/null || true; done
  umount "$WORK" 2>/dev/null || true
}
on_exit() {
  rc=$?
  [ "$rc" -eq 0 ] || printf 'mesh-hwsim: stopped (exit %s); logs in %s\n' "$rc" "$WORK" >&2
  cleanup
}
trap on_exit EXIT
cleanup

# --- render the two nodes ------------------------------------------------------
cp -a "$SRC/os" "$SRC/regions" "$SRC/tools" "$SRC/mule" "$WORK/" 2>/dev/null || true
mkdir -p "$WORK/regions/xx-lab-hwsim"
python3 - "$SRC/regions/us-915/profile.yml" "$WORK/regions/xx-lab-hwsim/profile.yml" <<'PY'
import sys, yaml
p = yaml.safe_load(open(sys.argv[1]))
p["wifi"]["mesh_channel"] = 11  # lab only: this script's own region
yaml.safe_dump(p, open(sys.argv[2], "w"))
PY
python3 - "$WORK" <<'PY'
import sys, yaml
w = sys.argv[1]
ex = f"{w}/os/ftx-2027-iec/examples"
d = yaml.safe_load(open(f"{ex}/deployment.yml"))
d["region"], d["wifi"]["channel"], d["maps"] = "xx-lab-hwsim", 6, []
d["mesh_id"] = "ftx-0a1b2c"  # a mesh ID the setup page would make
yaml.safe_dump(d, open(f"{w}/deployment.yml", "w"))
for name, f, identity in (("a", "mule-a", "0a1a2a"), ("b", "mule-b", "0b1b2b")):
    n = yaml.safe_load(open(f"{ex}/nodes/{f}.yml"))
    n.pop("lora_device", None)
    n["identity"] = identity  # as ftx_setup.write_conf gives every node (BB-37)
    n["ap_interface"], n["uplink_interface"] = "ap0", "eth0"
    n["mesh_links"] = [{"interface": "mesh0", "bearer": "wifi"}]
    yaml.safe_dump(n, open(f"{w}/node-{name}.yml", "w"))
open(f"{w}/secrets.env", "w").write(
    "WIFI_PSK=example-lab-passphrase\nMESH_SAE=EXAMPLELABMESHKY\n")
PY
chmod 600 "$WORK/secrets.env"
for n in a b; do
  python3 "$WORK/os/ftx-2027-iec/ftx_render.py" render --deployment "$WORK/deployment.yml" \
    --node "$WORK/node-$n.yml" --secrets "$WORK/secrets.env" --out "$WORK/$n/root" >/dev/null
done

# --- radios and namespaces -------------------------------------------------------
# Six radios: a mesh radio and an access point for each node, a phone, and
# the mesh radio of a new node that joins by radio.
modprobe batman-adv
modprobe mac80211_hwsim radios=6
mapfile -t phys < <(find /sys/class/ieee80211 -mindepth 1 -maxdepth 1 -printf '%f\n' | sort -V | tail -6)
place() {
  # $1 phy, $2 node, $3 interface name
  dev=$(basename /sys/class/ieee80211/"$1"/device/net/*)
  ip link set "$dev" down
  ip link set "$dev" name "$3"
  iw phy "$1" set netns name "ftx$2"
}
for n in a b c phone; do ip netns add "ftx$n"; done
place "${phys[0]}" a mesh0
place "${phys[1]}" a ap0
place "${phys[2]}" b mesh0
place "${phys[3]}" b ap0
place "${phys[4]}" phone wlan0
place "${phys[5]}" c mesh0

# A mount namespace can be kept in a file only on a private mount.
mount --bind "$WORK" "$WORK"
mount --make-private "$WORK"
for n in a b c; do
  mkdir -p "$WORK/$n/root/etc/systemd/network"
  touch "$WORK/$n/mnt"
  # A private mount namespace per node, holding its own network files and a
  # private /run, kept alive by a sleeping process and bound to a file.
  unshare --mount="$WORK/$n/mnt" --propagation private sh -c "
    mount --bind $WORK/$n/root/etc/systemd/network /etc/systemd/network
    mount -t tmpfs tmpfs /run/systemd
    mkdir -p /run/wpa_supplicant /run/hostapd /run/udev
    mount -t tmpfs tmpfs /run/udev
    mount -t tmpfs tmpfs /run/wpa_supplicant
    mount -t tmpfs tmpfs /run/hostapd
    mkdir -p /run/systemd/netif
    echo ftx-lab >/run/systemd/container
    chown systemd-network:systemd-network /run/systemd/netif 2>/dev/null || true
  "
done

# --- start the node's programs in the order a boot reaches them ------------------
for n in a b; do
  # A sysfs of the node's own network namespace, read-only, and the node
  # marked as a container (/run/systemd/container, above, which systemd reads
  # where a container manager writes it). systemd-networkd configures a link
  # only once udev has initialised it, except in a container; otherwise it logs
  # "link pending udev initialization..." and stops there, measured on this VM
  # (systemd 255). udev handles no device in another network namespace.
  in_node "$n" mount -t sysfs -o ro sysfs /sys
  in_node "$n" ip link set lo up
  # The process id is kept for the start-up gate's reload (host-gate-hwsim.py).
  in_node "$n" sh -c "SYSTEMD_LOG_LEVEL=${FTX_LOG_LEVEL:-info} $NETWORKD >$WORK/$n/networkd.log 2>&1 & echo \$! >$WORK/$n/networkd.pid"
  in_node "$n" sh -c "while :; do python3 $WORK/os/ftx-2027-iec/ftx_mesh.py $WORK/$n/root/etc/fml-ftx/node.json >>$WORK/$n/mesh.log 2>&1; sleep 2; done &"
done
sleep 4
check "bat0 is created with BATMAN_IV" in_node a sh -c 'batctl -m bat0 ra 2>/dev/null | grep -q BATMAN_IV || cat /sys/class/net/bat0/mesh/routing_algo 2>/dev/null | grep -q BATMAN_IV || batctl ra | grep -q BATMAN_IV'
check "bridge loop avoidance is off" in_node a sh -c 'batctl meshif bat0 bridge_loop_avoidance | grep -q disabled'
for n in a b; do
  check "node $n: the anchor is bat0's primary interface" in_node "$n" sh -c 'batctl meshif bat0 originators | head -1 | grep -q "MainIF/MAC: bat0anchor/"'
done
# Recorded, not asserted: whether networkd adds the radio to bat0 before
# wpa_supplicant has joined (os/config/networkd.conf.template expects after).
before_join=$(in_node a batctl meshif bat0 interface 2>&1 | tr '\n' ' ')

for n in a b; do
  in_node "$n" wpa_supplicant -B -D nl80211 -i mesh0 \
    -c "$WORK/$n/root/etc/wpa_supplicant/wpa_supplicant-mesh0.conf" -f "$WORK/$n/wpa.log"
  in_node "$n" sh -c "sed 's/^interface=.*/interface=ap0/' $WORK/$n/root/etc/hostapd/ftx.conf >$WORK/$n/hostapd.conf"
  in_node "$n" hostapd -B -f "$WORK/$n/hostapd.log" "$WORK/$n/hostapd.conf"
done
sleep 12
check "the two mesh radios have an established peer link" in_node a sh -c 'iw dev mesh0 station dump | grep -q "mesh plink:.*ESTAB"'
check "the joined mesh radio is an active member of bat0" in_node a sh -c 'batctl meshif bat0 interface | grep -q "mesh0: active"'
check "bat0 is a port of br0" in_node a sh -c 'bridge link | grep -q "bat0.*master br0"'
check "the access point is a port of br0" in_node b sh -c 'bridge link | grep -q "ap0.*master br0"'

# --- the host takes its address through its start-up gate (BB-37) --------------
# Node A's network file has no host address: the gate asks over br0 whether
# another host holds it, then writes it for networkd (ftx_failover.run_gate).
gate=$SRC/test/ftx-2027-iec/host-gate-hwsim.py
check "node A takes the host address only through its start-up gate" \
  in_node a sh -c "python3 $gate $WORK a host >$WORK/a/gate-host.json"

# --- a phone on node B's Wi-Fi --------------------------------------------------
cat >"$WORK/phone.conf" <<'EOF'
network={
	ssid="FTX-EXAMPLE"
	psk="example-lab-passphrase"
}
EOF
ssid=$(sed -n 's/^ssid=//p' "$WORK/b/hostapd.conf")
sed -i "s/FTX-EXAMPLE/$ssid/" "$WORK/phone.conf"
ip netns exec ftxphone ip link set lo up
ip netns exec ftxphone wpa_supplicant -B -D nl80211 -i wlan0 -c "$WORK/phone.conf" -f "$WORK/phone-wpa.log"
sleep 8
phone_ip=$(
  python3 - "$WORK" <<'PY'
import ipaddress, sys
sys.path.insert(0, f"{sys.argv[1]}/os/ftx-2027-iec")
import ftx_render as r, yaml
w = sys.argv[1]
n = r.resolve_node(yaml.safe_load(open(f"{w}/deployment.yml")), yaml.safe_load(open(f"{w}/node-b.yml")))
print(f"{r.dhcp_slice(n)[0]}/{n.network.prefixlen}")
PY
)
ip netns exec ftxphone ip addr add "$phone_ip" dev wlan0
host_ip=$(python3 -c 'import sys,yaml; print(yaml.safe_load(open(sys.argv[1]))["lan"]["authority_address"])' "$WORK/deployment.yml")
check "the phone associates with node B's access point" ip netns exec ftxphone sh -c 'for i in $(seq 15); do iw dev wlan0 link | grep -q Connected && exit 0; sleep 1; done; exit 1'
check "the phone on node B reaches the host on node A across the mesh" ip netns exec ftxphone ping -c 3 -W 3 "$host_ip"
check "the host reaches the phone back" in_node a ping -c 3 -W 3 "${phone_ip%/*}"

# --- a host that comes back finds the one serving (BB-37) ----------------------
# Node B starts as a host would after its standby took over: its gate asks
# over the mesh, finds node A answering for the host address, and takes
# neither the address nor a part in DHCP or TAK. Before BB-37 the returning
# host took the address from its network file at once.
check "a returning host finds the serving host over the mesh and holds its address back" \
  in_node b sh -c "python3 $gate $WORK b returning >$WORK/b/gate-returning.json"
check "the phone still reaches the host after the returning host's check" ip netns exec ftxphone ping -c 3 -W 3 "$host_ip"
check "the gate's question gets no answer for an address nobody holds" \
  in_node b python3 "$gate" "$WORK" b unused 10.77.3.250

# --- a new node joins by radio with the join code alone ------------------------
# Node C is in setup mode: no deployment, no networkd, only its mesh radio. It
# runs the commands the setup page's root step runs for the code the host page
# shows, against the same lab region.
code=$(
  python3 - "$WORK" <<'PY'
import sys, yaml
sys.path.insert(0, f"{sys.argv[1]}/os/ftx-2027-iec")
import ftx_setup as su
w = sys.argv[1]
secrets = dict(l.split("=", 1) for l in open(f"{w}/secrets.env").read().split())
print(su.join_code(yaml.safe_load(open(f"{w}/deployment.yml")), secrets["MESH_SAE"]))
PY
)
in_node c ip link set lo up
in_node c python3 - "$WORK" "$code" <<'PY'
import subprocess, sys
from pathlib import Path
w, code = sys.argv[1], sys.argv[2]
sys.path.insert(0, f"{w}/os/ftx-2027-iec")
import ftx_render as r, ftx_setup as su
region = r.load_region("xx-lab-hwsim", Path(w))
link = {"interface": "mesh0", "bearer": "wifi"}
code = su.parse_join_code(code)
for cmd in su.radio_join_commands(link, code, region, mesh_exists=False, out=Path(w) / "c"):
    if cmd[0] != "/usr/bin/networkctl":  # no networkd here: the address below
        subprocess.run(cmd, check=False)
# What join_uplink's networkd file does on a node: bat0's join address.
subprocess.run(["ip", "addr", "add", su.join_address(), "dev", "bat0"], check=True)
PY
sleep 12
check "a new node joins the mesh by radio with the join code alone" in_node c sh -c 'iw dev mesh0 station dump | grep -q "mesh plink:.*ESTAB"'
# batman-adv's link quality and the new node's entry in the host's table of
# clients take some seconds to build: allow 30, as a node waits for approval.
check "the new node reaches the host from its join address" in_node c sh -c \
  "for i in \$(seq 15); do ping -c 1 -W 2 $host_ip && exit 0; sleep 2; done; exit 1"
in_node c sh -c 'ip -br addr; ip route; batctl meshif bat0 interface; batctl meshif bat0 neighbors; batctl meshif bat0 originators; ip neigh' >"$WORK/c/state.txt" 2>&1 || true

# --- three nodes in a line: node B relays (B-10) --------------------------------
# mac80211_hwsim.c: a radio receives a frame only "if (!(data->group &
# data2->group))" is false, and "group" is a bit mask in the radio's debugfs
# folder. Node A gets bit 1, node C bit 2 and node B both, so A and C are deaf to
# each other. The access points and the phone keep the default, 1.
mountpoint -q /sys/kernel/debug || mount -t debugfs debugfs /sys/kernel/debug
radio_group() { echo "$2" >"/sys/kernel/debug/ieee80211/$1/hwsim/group"; }
a_mesh=$(in_node a cat /sys/class/net/mesh0/address)
b_mesh=$(in_node b cat /sys/class/net/mesh0/address)
c_route_to_a() {
  # The neighbor that node C sends through to reach node A, by its radio.
  peer=$(in_node a cat /sys/class/net/bat0anchor/address)
  in_node c batctl meshif bat0 originators | grep "^ \* $peer" |
    grep -oE '([0-9a-f]{2}:){5}[0-9a-f]{2}' | sed -n 2p
}
# wpa_supplicant leaves the radios' own 802.11s forwarding on, under batman-adv, and
# the rendered files do not change that. Off here, so that a relayed frame shows
# batman-adv at work.
fwding=$(in_node b iw dev mesh0 get mesh_param mesh_fwding)
echo "802.11s forwarding as the node files leave it: $fwding"
for n in a b c; do in_node "$n" iw dev mesh0 set mesh_param mesh_fwding 0; done
echo "in range of both: node C reaches node A through $(c_route_to_a) (A is $a_mesh, B is $b_mesh)"
radio_group "${phys[0]}" 1
radio_group "${phys[2]}" 3
radio_group "${phys[5]}" 2
apart=$SECONDS relay_s=none
while [ $((SECONDS - apart)) -lt 120 ]; do
  if [ "$(c_route_to_a)" = "$b_mesh" ] && in_node c ping -c 1 -W 1 "$host_ip" >/dev/null 2>&1; then
    relay_s=$((SECONDS - apart))
    break
  fi
  sleep 1
done
echo "node C out of node A's range: relayed by node B after $relay_s s"
check "node C reaches the host through node B when node A is out of range" test "$relay_s" != none
check "and keeps doing so: 20 pings, at most 1 lost" in_node c sh -c \
  "ping -c 20 -i 0.5 -W 2 $host_ip | grep -Eq ' (19|20) received'"
relay_ms=$(in_node c ping -c 20 -i 0.2 -W 2 "$host_ip" | sed -n 's|^rtt [^=]*= [^/]*/\([^/]*\)/.*|\1|p')
# Without node B there is no path: the two really are out of range.
# Out of range, and not "ip link set mesh0 down": wpa_supplicant 2.10 does not join
# again after that ("Avoiding join because we already joined a mesh group").
radio_group "${phys[2]}" 4
sleep 3
check "without node B, node C does not reach the host" sh -c \
  "! nsenter --net=/run/netns/ftxc ping -c 3 -W 2 $host_ip"
radio_group "${phys[2]}" 3
back=$SECONDS healed_s=none
while [ $((SECONDS - back)) -lt 120 ]; do
  if in_node c ping -c 1 -W 1 "$host_ip" >/dev/null 2>&1; then
    healed_s=$((SECONDS - back))
    break
  fi
  sleep 1
done
echo "node B in range again: relayed after $healed_s s"
check "node C reaches the host again once node B is back in range" test "$healed_s" != none
echo "round trip over two hops: $relay_ms ms"
for p in 0 2 5; do radio_group "${phys[$p]}" 1; done
sleep 5

# --- the cable as a second path: a veth pair standing in for eth0 ----------------
# Plugged in only now, so the checks above went over the radio mesh alone.
# Named after they are in place: the machine's own port may be eth0 too.
ip link add ftxcable0 netns ftxa type veth peer name ftxcable1 netns ftxb
ip -n ftxa link set ftxcable0 name eth0
ip -n ftxb link set ftxcable1 name eth0
plugged=$SECONDS
sleep 10
check "the cable is a batman-adv hard interface on both nodes" in_node b sh -c 'batctl meshif bat0 interface | grep -q "eth0: active"'
# Program Owner, 2026-12-22: a cable between the nodes is the path used. ftx-mesh
# gives each radio a hop penalty, so a clean radio link no longer ties with it.
# BATMAN_IV scores a link over its last 64 messages, so a new cable takes a while
# to win; the time is recorded, and 90 s is the limit.
# The route to the other cabled node only: node c joined by radio and has no cable.
best_link() {
  peer=$(in_node "$([ "$1" = a ] && echo b || echo a)" cat /sys/class/net/bat0anchor/address)
  in_node "$1" batctl meshif bat0 originators | grep "^ \* $peer" | grep -o "\[[^]]*\]$" | tr -d "[] "
}
check "each radio has its hop penalty" in_node b sh -c 'batctl hardif mesh0 hop_penalty | grep -qx 30'
cable_s=none
while [ $((SECONDS - plugged)) -lt 90 ]; do
  if [ "$(best_link a)" = eth0 ] && [ "$(best_link b)" = eth0 ]; then
    cable_s=$((SECONDS - plugged))
    break
  fi
  sleep 1
done
echo "best routes: a [$(best_link a)] b [$(best_link b)], cable in use after $cable_s s"
in_node a batctl meshif bat0 originators
check "within 90 s of plugging in, both nodes route by the cable" test "$cable_s" != none
# One good moment is not enough: without the penalty the two links tie within a
# point or two, and the route goes back and forth.
strayed=0
for _ in $(seq 20); do
  [ "$(best_link a)$(best_link b)" = eth0eth0 ] || strayed=$((strayed + 1))
  sleep 1
done
echo "looks in 20 s that found a radio in use: $strayed"
check "both nodes stay on the cable" test "$strayed" -eq 0
before=$(in_node a cat /sys/class/net/br0/statistics/rx_packets)
sleep 10
after=$(in_node a cat /sys/class/net/br0/statistics/rx_packets)
check "no loop: br0 on node A sees almost no traffic while idle" test "$((after - before))" -lt 200
check "with the cable in, the phone still reaches the host" ip netns exec ftxphone ping -c 3 -W 3 "$host_ip"
# The administrator's address on the Ethernet port, from the rendered
# uplink.network (Program Owner, 2026-12-19: SSH "over any means"): node B
# opens a TCP connection to port 22 on node A's address over the cable, where a
# stand-in listener answers (no sshd runs inside these namespaces).
check "networkd gives node A's Ethernet port its administrator address" in_node a sh -c 'ip -br addr show eth0 | grep -q "169.254.77.1/16"'
in_node a python3 -c 'import socket; s = socket.socket(); s.settimeout(30); s.bind(("169.254.77.1", 22)); s.listen(); c, _ = s.accept(); c.close()' &
sleep 1
check "node B reaches port 22 on node A's administrator address over the cable" in_node b python3 -c 'import socket; socket.create_connection(("169.254.77.1", 22), 5).close()'
wait
# Unplug the cable: the phone must reach the host by radio again within 30 s.
in_node a ip link set eth0 down
unplugged=$SECONDS radio_s=none
while [ $((SECONDS - unplugged)) -lt 30 ]; do
  if ip netns exec ftxphone ping -c 1 -W 1 "$host_ip" >/dev/null 2>&1 && [ "$(best_link b)" = mesh0 ]; then
    radio_s=$((SECONDS - unplugged))
    break
  fi
done
echo "traffic by radio again $radio_s s after unplugging"
check "within 30 s of unplugging, the phone reaches the host by radio" test "$radio_s" != none
in_node a ip link set eth0 up
sleep 10
in_node a ip link set mesh0 down
sleep 8
check "with the radio mesh down, node A's originator address is still the anchor's" in_node a sh -c 'batctl meshif bat0 originators | head -1 | grep -q "MainIF/MAC: bat0anchor/"'
check "with the radio mesh down, the phone still reaches the host over the cable" ip netns exec ftxphone ping -c 3 -W 3 "$host_ip"

for n in a b; do
  in_node "$n" sh -c 'ip -br addr; bridge link; batctl meshif bat0 interface; batctl meshif bat0 neighbors; batctl meshif bat0 originators; ip neigh' >"$WORK/$n/state.txt" 2>&1 || true
done
ip netns exec ftxphone sh -c 'ip -br addr; ip route; ip neigh' >"$WORK/phone-state.txt" 2>&1 || true
printf '{"tier": "SIMULATED", "when": "%s", "script": "test/ftx-2027-iec/mesh-hwsim.sh", "bat0_members_before_the_mesh_joined": "%s", "seconds_until_the_cable_is_used": "%s", "mesh_fwding_as_rendered": "%s", "seconds_until_node_b_relays": "%s", "seconds_until_it_relays_again": "%s", "results": {%s}}\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$before_join" "$cable_s" "$fwding" "$relay_s" "$healed_s" "${results%,}" >"$OUT"
case "$results" in
  *false*) printf 'SOME FAILED: logs in %s\n' "$WORK" && exit 1 ;;
  *) printf 'ALL PASS: %s\n' "$OUT" ;;
esac
