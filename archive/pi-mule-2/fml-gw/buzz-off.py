import glob, json, os, time
from meshtastic.protobuf import config_pb2
from meshtastic.serial_interface import SerialInterface
SAVED = "t1000e-buzzer-before.json"
i = SerialInterface(glob.glob("/dev/ttyACM*")[0])
n = i.localNode
cur = n.localConfig.device.buzzer_mode
if not os.path.exists(SAVED):
    json.dump({"buzzer_mode": cur, "name": config_pb2.Config.DeviceConfig.BuzzerMode.Name(cur)}, open(SAVED, "w"))
n.localConfig.device.buzzer_mode = config_pb2.Config.DeviceConfig.BuzzerMode.DISABLED
n.writeConfig("device")
time.sleep(3)
print("was", config_pb2.Config.DeviceConfig.BuzzerMode.Name(cur), "now DISABLED")
i.close()
