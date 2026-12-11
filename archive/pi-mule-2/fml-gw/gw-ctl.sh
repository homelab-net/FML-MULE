#!/bin/bash
# gw-ctl.sh start|stop|status [extra gateway args] -- bench IP<->LoRa gateway.
# Runs the repo copy (test/bench/fml-lora-gw.py) from the worktree, as the
# dedicated OTS account fml-bench-gw, under an automatic stop (GW_HOURS, default 2).
cd "$(dirname "$0")"
PY=$(ls ~/mule-prototype/*/.venv-lora/bin/python | head -1)
GW=${GW_SRC:-/tmp/fmlwt/test/bench/fml-lora-gw.py}
case "$1" in
  start) shift; "$0" stop >/dev/null
         nohup timeout "${GW_HOURS:-2}h" "$PY" "$GW" --host "${GW_HOST:-192.168.8.170}" \
           --cert "${GW_ID:-fml-bench-gw}.crt" --key "${GW_ID:-fml-bench-gw}.key" --ca mule-root.crt "$@" >>gw.log 2>&1 &
         echo $! > gw.pid; echo "started pid $(cat gw.pid)" ;;
  stop) [ -f gw.pid ] && kill "$(cat gw.pid)" 2>/dev/null; rm -f gw.pid; echo stopped ;;
  status) [ -f gw.pid ] && kill -0 "$(cat gw.pid)" 2>/dev/null && echo running || echo not-running ;;
esac
