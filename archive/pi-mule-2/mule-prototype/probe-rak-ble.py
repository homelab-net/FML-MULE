"""Read only the identified bench RAK's API metadata; never print configuration."""
import json
import sys

from meshtastic.ble_interface import BLEInterface
from meshtastic.protobuf import config_pb2, mesh_pb2

interface = None
try:
    devices = [device for device in BLEInterface.scan() if device.name == "Meshtastic_b0c8"]
    if len(devices) != 1:
        raise RuntimeError("Identified RAK Bluetooth advertisement not uniquely present")
    interface = BLEInterface(devices[0].address, noNodes=True, timeout=30)
    metadata = interface.metadata
    lora = interface.localNode.localConfig.lora
    print(json.dumps({
        "transport": "BLE",
        "firmware": metadata.firmware_version,
        "hardware": mesh_pb2.HardwareModel.Name(metadata.hw_model),
        "region": config_pb2.Config.LoRaConfig.RegionCode.Name(lora.region),
        "modem_preset": config_pb2.Config.LoRaConfig.ModemPreset.Name(lora.modem_preset),
    }))
except Exception as error:
    print(type(error).__name__ + ": " + str(error)[:180])
    sys.exit(3)
finally:
    if interface is not None:
        interface.close()
