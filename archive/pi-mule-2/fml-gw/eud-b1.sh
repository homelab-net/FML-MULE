#!/bin/bash
# EUD FML-EUD-B1 behind MULE B (pi-mule-2's TAK Server); DMs a callsign across LoRa.
cd ~/fml-gw
for p in $(pgrep -f "python3 /tmp/fmlwt/test/bench/tak-tls-eud.py"); do kill "$p" 2>/dev/null; done
sleep 2
nohup timeout 1800 python3 /tmp/fmlwt/test/bench/tak-tls-eud.py --host 192.168.8.139 \
  --cert fml-bench-sim.crt --key fml-bench-sim.key --ca mule-root.crt --callsign "${EUD_CS:-FML-EUD-B1}" \
  --uid "${EUD_UID:-fml-eud-b1}" --seconds 1740 --chat-every 90 --dm-to "${DM_TO:-Pegleg}" ${NO_MARTI:+--no-marti} \
  --chat-tag "DM from ${EUD_CS:-FML-EUD-B1} behind MULE B, via LoRa. Reply to me. msg" > ip-dm.log 2>&1 &
sleep 10; grep -vE '"rx pli"' ip-dm.log | head -4 | cut -c1-170
