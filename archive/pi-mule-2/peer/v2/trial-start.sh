#!/bin/sh
# Start one side of the partition trial on this Pi: trial-start.sh partitioned|control SECONDS RUN
# Stops any earlier copy first. Logs land in ~/peer/v2/RUN/.
set -eu
ROLE="$1"; SECS="$2"; RUN="$3"
D=~/peer/v2; C=~/campaign/certs/itak-bench
mkdir -p "$D/$RUN"
pkill -f "tak-partition-eu[d].py" || true
pkill -f "tak-session-sampl[e].sh" || true
sleep 1
cat "$C/ca.pem" ~/campaign/certs/mule-root.pem > "$D/ca-both.pem"
if [ "$ROLE" = control ]; then
  HOST=127.0.0.1
  setsid nohup bash "$D/tak-session-sample.sh" "$SECS" "$D/$RUN/sessions.jsonl" >/dev/null 2>&1 </dev/null &
else
  HOST=192.168.8.139
fi
setsid nohup python3 "$D/tak-partition-eud.py" --role "$ROLE" --host "$HOST" \
  --cert "$C/c.pem" --key "$C/k.pem" --ca "$D/ca-both.pem" --seconds "$SECS" \
  --log "$D/$RUN/$ROLE.jsonl" --ctl "$D/$RUN" >"$D/$RUN/$ROLE.out" 2>&1 </dev/null &
echo "$ROLE started, $SECS s, run $RUN"
