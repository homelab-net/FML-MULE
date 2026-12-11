"""Live private RF clients using upstream ATAK_PLUGIN; FML-ADR-048/070."""
import asyncio
import base64
import hashlib
import json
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
payload = base64.b64decode(plan['payload_b64'])

def save(suffix, value):
    target = Path(str(prefix) + suffix)
    target.write_text(json.dumps(value))
    # Files remain private to the account owning this prototype directory.
    import os
    os.chown(target, root.stat().st_uid, root.stat().st_gid)
    target.chmod(0o600)

def capture(packet):
    return {'payload_b64': base64.b64encode(packet.decoded.payload).decode(),
            'from_node': getattr(packet, 'from'), 'to_node': packet.to,
            'via_mqtt': packet.via_mqtt, 'rx_snr': packet.rx_snr, 'rx_rssi': packet.rx_rssi,
            'port': 'ATAK_PLUGIN', 'packet_id': packet.id}

async def ble():
    from bleak import BleakClient
    from meshtastic.ble_interface import FROMRADIO_UUID, TORADIO_UUID
    helpers = runpy.run_path(str(root / 'rf-pair-ble-listener.py'), run_name='radio_helpers')
    device = await helpers['known_device']()
    async with BleakClient(device, timeout=30) as client:
        nonce = secrets.randbits(32)
        await asyncio.wait_for(client.write_gatt_char(TORADIO_UUID, mesh_pb2.ToRadio(want_config_id=nonce).SerializeToString(), response=True), 8)
        deadline = time.monotonic() + 40
        own = None
        complete = False
        while time.monotonic() < deadline:
            raw = await asyncio.wait_for(client.read_gatt_char(FROMRADIO_UUID), 5)
            if not raw:
                await asyncio.sleep(0.1)
                continue
            value = mesh_pb2.FromRadio.FromString(bytes(raw))
            if value.WhichOneof('payload_variant') == 'my_info':
                own = value.my_info.my_node_num
            elif value.WhichOneof('payload_variant') == 'config_complete_id' and value.config_complete_id == nonce:
                complete = True
                break
        assert complete and own == plan['rak_node'], 'Fresh receiver configuration required'
        save('-ready.json', {'configuration_complete': True, 'receiver_live': True})
        print(json.dumps({'receiver_live': True, 'marker': plan['marker']}), flush=True)
        deadline = time.monotonic() + plan['reply_window_seconds'] + 120
        sent_reply = False
        while time.monotonic() < deadline:
            if Path(str(prefix) + '-stop.json').exists():
                return
            command = Path(str(prefix) + '-reply-command.json')
            if command.exists() and not sent_reply:
                reply = json.loads(command.read_text())
                packet = mesh_pb2.MeshPacket(to=plan['t1000_node'], channel=0, hop_limit=1,
                                            want_ack=True, id=secrets.randbits(32))
                setattr(packet, 'from', own)
                packet.decoded.portnum = portnums_pb2.ATAK_PLUGIN
                packet.decoded.payload = base64.b64decode(reply['payload_b64'])
                await asyncio.wait_for(client.write_gatt_char(TORADIO_UUID, mesh_pb2.ToRadio(packet=packet).SerializeToString(), response=True), 8)
                sent_reply = True
                print(json.dumps({'reply_submitted_to_rf': True, 'marker': plan['marker']}), flush=True)
            raw = await asyncio.wait_for(client.read_gatt_char(FROMRADIO_UUID), 5)
            if not raw:
                await asyncio.sleep(0.1)
                continue
            message = mesh_pb2.FromRadio.FromString(bytes(raw))
            if message.WhichOneof('payload_variant') != 'packet':
                continue
            packet = message.packet
            if (packet.decoded.portnum != portnums_pb2.ATAK_PLUGIN
                    or packet.decoded.payload != payload):
                continue
            assert getattr(packet, 'from') == plan['t1000_node'] and packet.to == own and not packet.via_mqtt
            save('-rf-received.json', capture(packet))
            print(json.dumps({'unique_atak_payload_received_over_rf': True, 'marker': plan['marker']}), flush=True)
        raise TimeoutError('Receiver window expired')

def serial():
    from pubsub import pub
    from meshtastic.serial_interface import SerialInterface
    received = threading.Event()

    def on_receive(packet, interface):
        raw = packet['raw']
        if (raw.decoded.portnum != portnums_pb2.ATAK_PLUGIN
                or getattr(raw, 'from') != plan['rak_node'] or raw.to != plan['t1000_node']):
            return
        assert not raw.via_mqtt
        save('-rf-reply.json', capture(raw))
        received.set()

    pub.subscribe(on_receive, 'meshtastic.receive')
    interface = None
    try:
        interface = SerialInterface(devPath='/dev/ttyACM0', timeout=30)
        assert interface.myInfo.my_node_num == plan['t1000_node']
        interface.sendData(payload, destinationId=plan['rak_node'], portNum=portnums_pb2.ATAK_PLUGIN,
                           wantAck=True, channelIndex=0, hopLimit=1)
        print(json.dumps({'unique_atak_payload_submitted_to_rf': True, 'marker': plan['marker'],
                          'sender_stays_live': True}), flush=True)
        deadline = time.monotonic() + plan['reply_window_seconds'] + 90
        while time.monotonic() < deadline:
            if received.wait(0.5):
                print(json.dumps({'rf_reply_arrived_at_fake_eud': True, 'marker': plan['marker']}), flush=True)
                return
            if Path(str(prefix) + '-stop.json').exists():
                break
        raise TimeoutError('No RF return message to live fake EUD')
    finally:
        if interface is not None:
            interface.close()
        pub.unsubscribe(on_receive, 'meshtastic.receive')

if sys.argv[1] == 'ble':
    asyncio.run(ble())
elif sys.argv[1] == 'serial':
    serial()
else:
    raise ValueError(sys.argv[1])
