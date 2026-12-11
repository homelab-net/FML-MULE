"""Read-only API readiness for the named-EUD RF trial; FML-ADR-048/070.

Never prints channel keys, names, node records, positions, or device identities.
Fingerprints compare current channel settings without exporting the settings.
"""
import argparse
import asyncio
import hashlib
import json
import secrets

from meshtastic.protobuf import mesh_pb2


def report(channels, config, metadata):
    print(json.dumps({
        "firmware": metadata.firmware_version,
        "hardware": mesh_pb2.HardwareModel.Name(metadata.hw_model),
        "lora": {field.name: value for field, value in config.lora.ListFields()
                 if field.name in {"region", "use_preset", "modem_preset", "bandwidth", "spread_factor", "coding_rate", "frequency_slot", "override_frequency", "tx_enabled"}},
        "channels": [{"index": channel.index, "role": channel.role,
                      "public_default": len(channel.settings.psk) <= 1,
                      "configuration_fingerprint": hashlib.sha256(channel.settings.SerializeToString()).hexdigest()}
                     for channel in channels if channel.role],
        "configuration_complete": True,
        "rf_test_transmitted": False,
    }), flush=True)


async def ble(name):
    from bleak import BleakClient, BleakScanner
    from meshtastic.ble_interface import FROMRADIO_UUID, TORADIO_UUID
    matches = [device for device in await BleakScanner.discover(timeout=7) if device.name == name]
    if len(matches) != 1:
        raise RuntimeError("Target is not uniquely advertised")
    async with BleakClient(matches[0], timeout=12) as client:
        nonce = secrets.randbits(32)
        await asyncio.wait_for(client.write_gatt_char(TORADIO_UUID,
            mesh_pb2.ToRadio(want_config_id=nonce).SerializeToString(), response=True), 8)
        channels = []
        config = None
        metadata = None
        deadline = asyncio.get_running_loop().time() + 25
        while asyncio.get_running_loop().time() < deadline:
            raw = await asyncio.wait_for(client.read_gatt_char(FROMRADIO_UUID), 4)
            if not raw:
                await asyncio.sleep(0.1)
                continue
            message = mesh_pb2.FromRadio.FromString(bytes(raw))
            kind = message.WhichOneof("payload_variant")
            if kind == "channel":
                channels.append(message.channel)
            elif kind == "config" and message.config.HasField("lora"):
                config = message.config
            elif kind == "metadata":
                metadata = message.metadata
            elif kind == "config_complete_id" and message.config_complete_id == nonce:
                if config is None or metadata is None:
                    raise RuntimeError("Incomplete settings response")
                report(channels, config, metadata)
                return
        raise TimeoutError("Configuration exchange incomplete")


def serial(port):
    from meshtastic.serial_interface import SerialInterface
    interface = SerialInterface(devPath=port, timeout=30)
    try:
        report(interface.localNode.channels, interface.localNode.localConfig,
               interface.metadata)
    finally:
        interface.close()


parser = argparse.ArgumentParser()
parser.add_argument("transport", choices=["ble", "serial"])
parser.add_argument("endpoint")
arguments = parser.parse_args()
if arguments.transport == "ble":
    asyncio.run(ble(arguments.endpoint))
else:
    serial(arguments.endpoint)
