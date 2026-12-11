"""Physical pair control using stock text port; FML-ADR-048, TBR-RF-03."""
import asyncio
import hashlib
import json
import secrets
import time
from pathlib import Path
from bleak import BleakClient
from bleak.backends.device import BLEDevice
from dbus_fast import BusType
from dbus_fast.aio import MessageBus
from meshtastic.ble_interface import FROMRADIO_UUID, TORADIO_UUID
from meshtastic.protobuf import mesh_pb2, portnums_pb2

root = Path(__file__).resolve().parent

async def main():
    # Pairing may leave the radio connected and therefore no longer advertising.
    # Use its identified BlueZ object, not a new name-only discovery gate.
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    try:
        proxy = bus.get_proxy_object('org.bluez', '/', await bus.introspect('org.bluez', '/'))
        objects = await proxy.get_interface('org.freedesktop.DBus.ObjectManager').call_get_managed_objects()
        matches = [(path, interfaces['org.bluez.Device1']) for path, interfaces in objects.items()
                   if 'org.bluez.Device1' in interfaces
                   and interfaces['org.bluez.Device1']['Address'].value.upper() == '<rak4631-ble-address>']
        assert len(matches) == 1, 'Identified BlueZ radio object required'
        path, properties = matches[0]
        props = {name: value.value for name, value in properties.items()}
        device = BLEDevice(props['Address'], props.get('Name'), {'path': path, 'props': props})
    finally:
        bus.disconnect()
    async with BleakClient(device, timeout=30) as client:
        nonce = secrets.randbits(32)
        await asyncio.wait_for(client.write_gatt_char(TORADIO_UUID, mesh_pb2.ToRadio(want_config_id=nonce).SerializeToString(), response=True), 8)
        own = None
        channel = None
        lora = None
        complete = False
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            raw = await asyncio.wait_for(client.read_gatt_char(FROMRADIO_UUID), 5)
            if not raw:
                await asyncio.sleep(0.1)
                continue
            value = mesh_pb2.FromRadio.FromString(bytes(raw))
            kind = value.WhichOneof('payload_variant')
            if kind == 'my_info':
                own = value.my_info.my_node_num
            elif kind == 'channel' and value.channel.index == 0:
                channel = value.channel
            elif kind == 'config' and value.config.HasField('lora'):
                lora = value.config.lora
            elif kind == 'config_complete_id' and value.config_complete_id == nonce:
                complete = True
                break
        assert complete and own and channel and lora, 'Matching configuration completion required'
        profile = {'node_num': own, 'public_default_key': channel.settings.psk == b'\x01',
                   'name_fingerprint': hashlib.sha256(channel.settings.name.encode()).hexdigest(),
                   'key_fingerprint': hashlib.sha256(channel.settings.psk).hexdigest(),
                   'lora': {f.name: getattr(lora, f.name) for f in lora.DESCRIPTOR.fields
                            if f.name in ('region', 'use_preset', 'modem_preset', 'channel_num', 'frequency_slot', 'override_frequency')}}
        (root / 'rf-pair-rak-profile.json').write_text(json.dumps(profile))
        print(json.dumps({'ble_listener_ready': True, 'configuration_complete': True}), flush=True)
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            raw = await asyncio.wait_for(client.read_gatt_char(FROMRADIO_UUID), 5)
            if not raw:
                await asyncio.sleep(0.1)
                continue
            value = mesh_pb2.FromRadio.FromString(bytes(raw))
            if value.WhichOneof('payload_variant') != 'packet':
                continue
            packet = value.packet
            if packet.decoded.portnum != portnums_pb2.TEXT_MESSAGE_APP:
                continue
            payload = packet.decoded.payload.decode(errors='replace')
            if not payload.startswith('FML-RF-PAIR-'):
                continue
            assert packet.to == own and not packet.via_mqtt
            print(json.dumps({'rf_text_received': True, 'marker': payload, 'addressed_to_local_radio': True,
                              'via_mqtt': packet.via_mqtt, 'rx_snr': packet.rx_snr,
                              'rx_rssi': packet.rx_rssi}), flush=True)
            reply = mesh_pb2.MeshPacket(to=getattr(packet, 'from'), id=secrets.randbits(32),
                                       channel=0, hop_limit=1, want_ack=True)
            setattr(reply, 'from', own)
            reply.decoded.portnum = portnums_pb2.TEXT_MESSAGE_APP
            reply.decoded.payload = ('RECEIVED ' + payload).encode()
            await asyncio.wait_for(client.write_gatt_char(TORADIO_UUID, mesh_pb2.ToRadio(packet=reply).SerializeToString(), response=True), 8)
            print(json.dumps({'rf_reply_submitted': True, 'marker': payload}), flush=True)
            return
        raise TimeoutError('No test RF message in supplied window')

asyncio.run(main())
