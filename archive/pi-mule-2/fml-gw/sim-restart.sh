#!/bin/bash
cd ~/fml-gw
for p in $(pgrep -f "tak-tls-eud.py"); do [ "$p" != "$$" ] && kill "$p" 2>/dev/null; done
sleep 2
nohup timeout 1500 python3 /tmp/fmlwt/test/bench/tak-tls-eud.py --host 192.168.8.170 \
  --cert fml-bench-sim.crt --key fml-bench-sim.key --ca mule-root.crt --callsign FML-SIM \
  --uid fml-bench-sim --seconds 1440 --chat-every 120 \
  --chat-tag "Hello from the IP side, please reply. msg" >> ip-t5b.log 2>&1 &
sleep 6
grep -E '"tx chat"|"connected"' ip-t5b.log | tail -2 | cut -c1-140
