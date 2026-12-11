#!/usr/bin/env python3
"""Set or restore lora.config_ok_to_mqtt on the local radio (bench).

  ok2mqtt.py on       saves the current value to ok2mqtt-before.json first
  ok2mqtt.py restore  puts the saved value back
"""
import glob
import json
import os
import sys
import time

from meshtastic.serial_interface import SerialInterface

SAVED = "ok2mqtt-before.json"
i = SerialInterface(glob.glob("/dev/ttyACM*")[0])
n = i.localNode
cur = n.localConfig.lora.config_ok_to_mqtt
if sys.argv[1] == "on":
    if not os.path.exists(SAVED):
        with open(SAVED, "w") as f:
            json.dump({"ok_to_mqtt": cur}, f)
    n.localConfig.lora.config_ok_to_mqtt = True
elif sys.argv[1] == "restore":
    with open(SAVED) as f:
        n.localConfig.lora.config_ok_to_mqtt = json.load(f)["ok_to_mqtt"]
print("was", cur, "now", n.localConfig.lora.config_ok_to_mqtt)
n.writeConfig("lora")
time.sleep(2)
i.close()
