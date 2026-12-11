#!/bin/bash
# Restart the fake peer and the listener for SECONDS (run from a file, so
# pkill -f cannot match this shell's own command line).
cd ~/peer || exit 1
pkill -f 'fake_peer[.]py sa'
pkill -f 'mcast_watch[.]py'
sleep 1
rm -f run.jsonl fake.log
nohup python3 mcast_watch.py "$1" run.jsonl >/dev/null 2>&1 &
nohup python3 fake_peer.py sa "$1" >fake.log 2>&1 &
sleep 2
pgrep -af 'fake_peer[.]py|mcast_watch[.]py'
