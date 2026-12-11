#!/bin/bash
# Stop the fake peer and start a fresh listener for the real two-client run.
cd ~/peer || exit 1
pkill -f 'fake_peer[.]py sa'
pkill -f 'mcast_watch[.]py'
sleep 1
rm -f real.jsonl
nohup python3 mcast_watch.py "$1" real.jsonl >/dev/null 2>&1 &
sleep 1
pgrep -af 'fake_peer[.]py|mcast_watch[.]py'
