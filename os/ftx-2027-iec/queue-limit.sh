#!/bin/sh
# Keep at most MAX_WAITING messages for each phone, and drop the oldest first (B-50).
# EXPERIMENTAL TRACK. Run as root with the broker up: by install.sh, and by
# ftx_teardown.py, whose "rabbitmqctl reset" also forgets this.
#
# RabbitMQ, "Queue Length Limit": "The default behaviour ... is to drop or
# dead-letter messages from the front of the queue (i.e. the oldest messages in the
# queue)". OpenTAKServer declares its queues without a limit, so a policy sets it.
# 2,000 for each of 25 phones is the 50,000 the Program Owner asked for (2026-12-27).
MAX_WAITING=2000
# Not a phone's: OpenTAKServer 1.8.4 receives through these, and a busy host must
# work through what waits there, not lose it.
OWN='cot_parser|fed_daemon|meshtastic'
exec rabbitmqctl set_policy --apply-to queues ftx-waiting "^(?!($OWN)\$)" \
  "{\"max-length\":$MAX_WAITING,\"overflow\":\"drop-head\"}"
