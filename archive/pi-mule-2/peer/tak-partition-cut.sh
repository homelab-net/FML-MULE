#!/bin/bash
# Make this node's TAK server unreachable to its clients, and restore it.
#
#   tak-partition-cut.sh on [minutes] | off | status    (default 10 minutes)
#
# The TBR-HA-01 option A prototype: with the server cut, do real clients carry
# on peer-to-peer (multicast SA and GeoChat), and does each resume its server
# stream when the cut is lifted? The cut DROPS, rather than rejects, every TCP
# segment to or from the TAK ports on any interface but loopback, so a client
# sees a silent partition, not a refused connection. The server keeps running,
# and multicast is untouched.
#
# The cut lives in its own nftables table and expires on its own after the
# given minutes, through a transient systemd timer, so a lost session cannot
# leave the node cut. `off` removes the table and the timer. Runs as root.
set -eu

MODE="${1:-status}"
MINUTES="${2:-10}"
TABLE="fml_partition_cut"
PORTS="8089, 8443, 8446"
UNIT="fml-partition-cut-expire"

case "$MINUTES" in
  '' | *[!0-9]*)
    echo "minutes must be a whole number" >&2
    exit 64
    ;;
esac

stamp() { date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }

cut_off() {
  nft delete table inet "$TABLE" 2>/dev/null || true
  systemctl stop "$UNIT.timer" 2>/dev/null || true
  echo "$(stamp) cut off"
}

cut_on() {
  if nft list table inet "$TABLE" >/dev/null 2>&1; then
    echo "already cut; run off first" >&2
    exit 1
  fi
  nft -f - <<NFT
table inet $TABLE {
  chain input {
    type filter hook input priority -10; policy accept;
    iifname != "lo" tcp dport { $PORTS } counter drop
  }
  chain output {
    type filter hook output priority -10; policy accept;
    oifname != "lo" tcp sport { $PORTS } counter drop
  }
}
NFT
  systemd-run --quiet --unit "$UNIT" --on-active="${MINUTES}min" \
    "$(readlink -f "$0")" off
  echo "$(stamp) cut on, expires in ${MINUTES} min"
}

case "$MODE" in
  on) cut_on ;;
  off) cut_off ;;
  status)
    if nft list table inet "$TABLE" 2>/dev/null; then
      systemctl list-timers "$UNIT.timer" --no-pager 2>/dev/null || true
    else
      echo "not cut"
    fi
    ;;
  *)
    echo "usage: $0 on [minutes] | off | status" >&2
    exit 64
    ;;
esac
