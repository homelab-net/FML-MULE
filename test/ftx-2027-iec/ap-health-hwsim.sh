#!/bin/bash
# The access point check (os/ftx-2027-iec/ftx_ap_health.py) against a real
# hostapd on mac80211_hwsim, with a phone stand-in that tries to join. For a
# Linux VM with the wireless modules; not CI, never a node.
#
# Usage: sudo test/ftx-2027-iec/ap-health-hwsim.sh [OUT.json]
#
# Two simulated radios: an access point run by hostapd with the control
# socket templates/hostapd.conf sets, and a phone, in its own network
# namespace, that joins with wpa_supplicant. For each state the check is read
# and the phone tries to join, so the check's verdict is held against whether a
# phone really gets on: running; hostapd hung (SIGSTOP); the access point
# disabled in hostapd; the radio's interface down. `SIMULATED`: no Pi, no
# Broadcom or USB driver, and none of these is known to be the 2026-12-19
# bench fault.

set -eu
OUT=${1:-/tmp/ap-health-hwsim.json}
SRC=$(cd "$(dirname "$0")/../.." && pwd)
WORK=$(mktemp -d /tmp/ftx-ap.XXXXXX)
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
  if [ -f "$WORK/hostapd.pid" ]; then
    kill -CONT "$(cat "$WORK/hostapd.pid")" 2>/dev/null || true
    kill "$(cat "$WORK/hostapd.pid")" 2>/dev/null || true
  fi
  ip netns pids ftxapphone 2>/dev/null | xargs -r kill 2>/dev/null || true
  ip netns del ftxapphone 2>/dev/null || true
  modprobe -r mac80211_hwsim 2>/dev/null || true
}
trap cleanup EXIT
modprobe -r mac80211_hwsim 2>/dev/null || true
modprobe mac80211_hwsim radios=2
mapfile -t phys < <(find /sys/class/ieee80211 -mindepth 1 -maxdepth 1 -printf '%f\n' | sort -V | tail -2)
ap=$(basename /sys/class/ieee80211/"${phys[0]}"/device/net/*)
ip netns add ftxapphone
iw phy "${phys[1]}" set netns name ftxapphone
phone=$(ip netns exec ftxapphone ls /sys/class/net | grep -v lo | head -1)

# The access point is open. The check asks whether hostapd is up and taking
# stations, which does not depend on the cipher, and an open network keeps a
# passphrase, even an example one, out of the repository (the secret scan's
# fml-wpa-passphrase rule).
cat >"$WORK/hostapd.conf" <<EOF
interface=$ap
driver=nl80211
ssid=FTX-AP-CHECK
hw_mode=g
channel=6
ctrl_interface=$WORK/ctrl
EOF
cat >"$WORK/phone.conf" <<'EOF'
network={
	ssid="FTX-AP-CHECK"
	key_mgmt=NONE
}
EOF
hostapd -B -P "$WORK/hostapd.pid" -f "$WORK/hostapd.log" "$WORK/hostapd.conf"
sleep 2

verdict() {
  # Prints ok or bad: the check's own code, against this hostapd.
  python3 - "$SRC" "$ap" "$WORK/ctrl" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, f"{sys.argv[1]}/os/ftx-2027-iec")
import ftx_ap_health as h
ok, why = h.check(sys.argv[2], Path(sys.argv[3]))
print("ok" if ok else "bad", why, file=sys.stderr)
print("ok" if ok else "bad")
PY
}
phone_joins() {
  # Whether the phone stand-in gets on within 15 s, from a fresh start.
  ip netns pids ftxapphone | xargs -r kill 2>/dev/null || true
  sleep 1
  ip netns exec ftxapphone wpa_supplicant -B -D nl80211 -i "$phone" \
    -c "$WORK/phone.conf" -f "$WORK/phone.log"
  for _ in $(seq 15); do
    if ip netns exec ftxapphone iw dev "$phone" link | grep -q Connected; then
      ip netns pids ftxapphone | xargs -r kill 2>/dev/null || true
      return 0
    fi
    sleep 1
  done
  ip netns pids ftxapphone | xargs -r kill 2>/dev/null || true
  return 1
}

phone_refused() { ! phone_joins; }

check "running: the check says the access point takes phones" test "$(verdict)" = ok
check "running: a phone joins" phone_joins

pid=$(cat "$WORK/hostapd.pid")
kill -STOP "$pid"
check "hostapd hung: the check says it does not take phones" test "$(verdict)" = bad
check "hostapd hung: a phone cannot join" phone_refused
kill -CONT "$pid"
sleep 2
check "hostapd resumed: the check says ok again" test "$(verdict)" = ok

hostapd_cli -p "$WORK/ctrl" -i "$ap" disable
sleep 1
check "access point disabled: the check says it does not take phones" test "$(verdict)" = bad
check "access point disabled: a phone cannot join" phone_refused
hostapd_cli -p "$WORK/ctrl" -i "$ap" enable
sleep 2

ip link set "$ap" down
sleep 1
check "radio interface down: the check says it does not take phones" test "$(verdict)" = bad

printf '{"tier": "SIMULATED", "when": "%s", "script": "test/ftx-2027-iec/ap-health-hwsim.sh", "hostapd": "%s", "results": {%s}}\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(hostapd -v 2>&1 | head -1)" "${results%,}" >"$OUT"
case "$results" in
  *false*) echo "SOME FAILED: $WORK" && exit 1 ;;
  *) echo "ALL PASS: $OUT" ;;
esac
