"""Private physical multi-bearer EUD probe; FML-ADR-048/070, TBR-RF-03.

The payload uses stock ATAK_PLUGIN. Desktop coordination is test instrumentation.
Radio settings, keys and firmware are unchanged.
"""
import asyncio
import base64
import json
import os
import runpy
import secrets
import sys
import threading
import time
from pathlib import Path

from meshtastic.protobuf import mesh_pb2, portnums_pb2

root = Path(__file__).resolve().parent
plan = json.loads((root / 'rf-eud-plan.json').read_text())
prefix = root / plan['marker']
adapter = sys.argv[1]
is_sender = adapter == plan['source_adapter']
own = plan['rf_source_node'] if is_sender else plan['rf_receiver_node']
peer = plan['rf_receiver_node'] if is_sender else plan['rf_source_node']
payload = base64.b64decode(plan['payload_b64'])
received_reply = threading.Event()

def save(suffix, value):
    path = Path(str(prefix) + suffix)
    path.write_text(json.dumps(value))
    os.chown(path, root.stat().st_uid, root.stat().st_gid)
    path.chmod(0o600)

def note(**values):
    print(json.dumps({'marker': plan['marker'], **values}), flush=True)

def receive(packet):
    if (packet.decoded.portnum != portnums_pb2.ATAK_PLUGIN
            or getattr(packet, 'from') != peer or packet.to != own):
        return
    assert not packet.via_mqtt
    if not is_sender and packet.decoded.payload != payload:
        return
    record = {'payload_b64': base64.b64encode(packet.decoded.payload).decode(),
              'from_node': getattr(packet, 'from'), 'to_node': packet.to,
              'via_mqtt': packet.via_mqtt, 'rx_snr': packet.rx_snr,
              'rx_rssi': packet.rx_rssi, 'packet_id': packet.id, 'port': 'ATAK_PLUGIN'}
    save('-rf-reply.json' if is_sender else '-rf-received.json', record)
    note(**({'rf_reply_arrived_at_fake_eud': True} if is_sender
            else {'unique_atak_payload_received_over_rf': True}))
    if is_sender:
        received_reply.set()

async def ble():
    from bleak import BleakClient
    from meshtastic.ble_interface import FROMRADIO_UUID, TORADIO_UUID
    helper = runpy.run_path(str(root / 'rf-pair-ble-listener.py'), run_name='radio_helpers')
    device = await helper['known_device']()
    async with BleakClient(device, timeout=30) as client:
        nonce = secrets.randbits(32)
        await asyncio.wait_for(client.write_gatt_char(TORADIO_UUID,
            mesh_pb2.ToRadio(want_config_id=nonce).SerializeToString(), response=True), 8)
        deadline = time.monotonic() + 40
        actual_node = None
        complete = False
        while time.monotonic() < deadline:
            raw = await asyncio.wait_for(client.read_gatt_char(FROMRADIO_UUID), 5)
            if not raw:
                await asyncio.sleep(0.1)
                continue
            message = mesh_pb2.FromRadio.FromString(bytes(raw))
            if message.WhichOneof('payload_variant') == 'my_info':
                actual_node = message.my_info.my_node_num
            elif message.WhichOneof('payload_variant') == 'config_complete_id' and message.config_complete_id == nonce:
                complete = True
                break
        assert complete and actual_node == own
        save('-sender-ready.json' if is_sender else '-ready.json', {'configuration_complete': True})
        async def transmit(data):
            packet = mesh_pb2.MeshPacket(to=peer, channel=0, hop_limit=1,
                                        want_ack=True, id=secrets.randbits(32))
            setattr(packet, 'from', own)
            packet.decoded.portnum = portnums_pb2.ATAK_PLUGIN
            packet.decoded.payload = data
            await asyncio.wait_for(client.write_gatt_char(TORADIO_UUID,
                mesh_pb2.ToRadio(packet=packet).SerializeToString(), response=True), 8)
        if is_sender:
            await transmit(payload)
            note(unique_atak_payload_submitted_to_rf=True, sender_stays_live=True)
        else:
            note(receiver_live=True)
        deadline = time.monotonic() + plan['radio_window_seconds']
        replied = False
        while time.monotonic() < deadline:
            if Path(str(prefix) + '-stop.json').exists():
                return
            command = Path(str(prefix) + '-reply-command.json')
            if not is_sender and command.exists() and not replied:
                await transmit(base64.b64decode(json.loads(command.read_text())['payload_b64']))
                replied = True
                note(reply_submitted_to_rf=True)
            raw = await asyncio.wait_for(client.read_gatt_char(FROMRADIO_UUID), 5)
            if raw:
                message = mesh_pb2.FromRadio.FromString(bytes(raw))
                if message.WhichOneof('payload_variant') == 'packet':
                    receive(message.packet)
                if received_reply.is_set():
                    return
            else:
                await asyncio.sleep(0.1)
        raise TimeoutError('No completed RF return within configured test window')

def serial():
    from pubsub import pub
    from meshtastic.serial_interface import SerialInterface
    def callback(packet, interface):
        receive(packet['raw'])
    pub.subscribe(callback, 'meshtastic.receive')
    interface = None
    try:
        interface = SerialInterface(devPath='/dev/ttyACM0', timeout=30)
        assert interface.myInfo.my_node_num == own
        save('-sender-ready.json' if is_sender else '-ready.json', {'configuration_complete': True})
        def transmit(data):
            interface.sendData(data, destinationId=peer, portNum=portnums_pb2.ATAK_PLUGIN,
                               wantAck=True, channelIndex=0, hopLimit=1)
        if is_sender:
            transmit(payload)
            note(unique_atak_payload_submitted_to_rf=True, sender_stays_live=True)
        else:
            note(receiver_live=True)
        deadline = time.monotonic() + plan['radio_window_seconds']
        replied = False
        while time.monotonic() < deadline:
            if received_reply.wait(0.1):
                return
            if Path(str(prefix) + '-stop.json').exists():
                return
            command = Path(str(prefix) + '-reply-command.json')
            if not is_sender and command.exists() and not replied:
                transmit(base64.b64decode(json.loads(command.read_text())['payload_b64']))
                replied = True
                note(reply_submitted_to_rf=True)
        raise TimeoutError('No completed RF return within configured test window')
    finally:
        if interface is not None:
            interface.close()
        pub.unsubscribe(callback, 'meshtastic.receive')

if adapter == 'ble':
    asyncio.run(ble())
elif adapter == 'serial':
    serial()
else:
    raise ValueError(adapter)
