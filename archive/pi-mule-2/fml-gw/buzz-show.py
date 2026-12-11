import glob, json, sys
from google.protobuf.json_format import MessageToDict
from meshtastic.serial_interface import SerialInterface
i = SerialInterface(glob.glob("/dev/ttyACM*")[0])
n = i.localNode
md = i.getMyNodeInfo() or {}
dev = MessageToDict(n.localConfig.device, preserving_proto_field_name=True)
ext = MessageToDict(n.moduleConfig.external_notification, preserving_proto_field_name=True)
print(json.dumps({"fw": (i.metadata.firmware_version if getattr(i, "metadata", None) else None),
                  "hw": (md.get("user") or {}).get("hwModel"),
                  "has_buzzer_mode": "buzzer_mode" in n.localConfig.device.DESCRIPTOR.fields_by_name,
                  "device": {k: v for k, v in dev.items() if "buzz" in k or "led" in k},
                  "external_notification": ext}, indent=1))
i.close()
