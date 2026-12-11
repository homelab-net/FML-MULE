#!/bin/bash
# Run the upstream TAK Meshtastic Gateway (FML-ADR-048 option 2) on this Pi's radio,
# bridging one peer-mode TAK client's multicast to the mesh. Auto-stop: 2 h.
cd ~/fml-gw
case "$1" in
  start) for p in $(pgrep -f "venv-tmg/bin/tak-meshtastic-gateway"); do kill "$p"; done
         nohup timeout 2h ~/.venv-tmg/bin/tak-meshtastic-gateway -s /dev/ttyACM0 \
           -i "${TMG_IP:-192.168.8.139}" -c "${TMG_CLIENT:-192.168.8.218}" -d > tmg.log 2>&1 &
         echo "started $!" ;;
  stop) for p in $(pgrep -f "venv-tmg/bin/tak-meshtastic-gateway"); do kill "$p"; done; echo stopped ;;
esac
