#!/bin/bash
# Synthetic EUD behind MULE B: connects to pi-mule-2's own TAK Server (domain Y).
cd ~/fml-gw
for p in $(pgrep -f "tak-tls-eud.py"); do [ "$p" != "$$" ] && kill "$p" 2>/dev/null; done
sleep 2
nohup timeout "${SIM_SECONDS:-1800}" python3 /tmp/fmlwt/test/bench/tak-tls-eud.py --host 192.168.8.139 \
  --cert fml-bench-sim.crt --key fml-bench-sim.key --ca mule-root.crt --callsign FML-SIM \
  --uid fml-bench-sim --seconds "${SIM_SECONDS:-1800}" --chat-every "${SIM_EVERY:-120}" \
  --chat-tag "${SIM_TAG:-Hello from an EUD behind MULE B. msg}" > "${SIM_LOG:-ip-y.log}" 2>&1 &
sleep 8; grep -E '"connected"|"tx chat"' "${SIM_LOG:-ip-y.log}" | head -2 | cut -c1-160
