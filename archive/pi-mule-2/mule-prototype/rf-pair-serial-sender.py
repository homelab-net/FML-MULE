"""Physical RF pair positive control, not an EUD gateway; TBR-RF-03."""
import hashlib
import json
import threading
import uuid
from pathlib import Path
from pubsub import pub
from meshtastic.serial_interface import SerialInterface

root = Path(__file__).resolve().parent
peer = json.loads((root / 'rf-pair-rak-profile.json').read_text())
marker = 'FML-RF-PAIR-' + uuid.uuid4().hex[:8].upper()
received = threading.Event()
interface = None

def on_receive(packet, interface):
    decoded = packet.get('decoded', {})
    if decoded.get('text') != 'RECEIVED ' + marker:
        return
    assert packet['from'] == peer['node_num'] and packet['to'] == interface.myInfo.my_node_num
    assert not packet.get('viaMqtt', False)
    print(json.dumps({'rf_reply_received': True, 'marker': marker, 'source_is_rak': True,
                      'via_mqtt': packet.get('viaMqtt', False),
                      'rx_snr': packet.get('rxSnr'), 'rx_rssi': packet.get('rxRssi')}), flush=True)
    received.set()

pub.subscribe(on_receive, 'meshtastic.receive')
try:
    interface = SerialInterface(devPath='/dev/ttyACM0', timeout=30)
    channel = interface.localNode.channels[0]
    lora = interface.localNode.localConfig.lora
    own = {'node_num': interface.myInfo.my_node_num,
           'name_fingerprint': hashlib.sha256(channel.settings.name.encode()).hexdigest(),
           'key_fingerprint': hashlib.sha256(channel.settings.psk).hexdigest(),
           'lora': {f.name: getattr(lora, f.name) for f in lora.DESCRIPTOR.fields
                    if f.name in ('region', 'use_preset', 'modem_preset', 'channel_num', 'frequency_slot', 'override_frequency')}}
    (root / 'rf-pair-t1000-profile.json').write_text(json.dumps(own))
    assert own['lora'] == peer['lora'], 'RF profile mismatch'
    assert own['key_fingerprint'] == peer['key_fingerprint'], 'Channel encryption mismatch'
    assert own['name_fingerprint'] == peer['name_fingerprint'], 'Channel name mismatch'
    interface.sendText(marker, destinationId=peer['node_num'], wantAck=True, channelIndex=0, hopLimit=1)
    print(json.dumps({'rf_test_submitted': True, 'marker': marker, 'live_receiver': True}), flush=True)
    assert received.wait(70), 'No correlated RF reply received'
    print(json.dumps({'physical_rf_pair_roundtrip_passed': True, 'real_eud_involved': False,
                      'api_path': 'T1000 serial API -> LoRa -> RAK BLE API and return'}), flush=True)
finally:
    if interface is not None:
        interface.close()
    pub.unsubscribe(on_receive, 'meshtastic.receive')
