"""Private mixed-carrier test bridge using stock ATAK decoding and native CoT.

FML-ADR-048/070. A synthetic roster fixture supplies the decoder's database
boundary; this is a test harness, not a deployed production gateway service.
The captured payload, RF addresses and Wi-Fi socket are real.
"""
import json
import re
import subprocess
import time
from pathlib import Path

root = Path(__file__).resolve().parent
plan = json.loads((root / 'rf-eud-plan.json').read_text())
prefix = root / plan['marker']
capture_path = Path(str(prefix) + '-rf-received.json')
deadline = time.monotonic() + 90
while not capture_path.exists():
    assert time.monotonic() < deadline, 'No RF capture to forward; no direct-IP fallback'
    time.sleep(0.5)
capture = json.loads(capture_path.read_text())
assert not capture['via_mqtt'] and capture['from_node'] == plan.get('rf_source_node', plan['t1000_node'])
assert capture['to_node'] == plan.get('rf_receiver_node', plan['rak_node']) and capture['payload_b64'] == plan['payload_b64']
route = json.loads(subprocess.check_output(['ip', '-j', 'route', 'get', plan['bench_address'],
                                          'oif', plan['ip_interface']], text=True))[0]
assert route['dev'] == plan['ip_interface']
program = '''
import base64, copy, json, logging, re, socket, time, unishox2
from xml.etree.ElementTree import fromstring, tostring, SubElement
from opentakserver.proto import atak_pb2
from opentakserver.controllers.meshtastic_controller import MeshtasticController

packet = atak_pb2.TAKPacket.FromString(base64.b64decode(CAPTURE['payload_b64']))
# The binding's second argument is OUTPUT allocation, not compressed length.
# https://github.com/tweedge/unishox2-py3: "The original length of the string."
# Controlled fixtures provide exact original lengths. This guard is not a
# production solution for untrusted or previously unknown payloads.
original_decompress = unishox2.decompress
def decode(value, unused_size=None):
    key = base64.b64encode(value).decode()
    assert key in PLAN['codec_input_lengths'], 'Unexpected compressed test field'
    return original_decompress(value, PLAN['codec_input_lengths'][key])
unishox2.decompress = decode
assert decode(packet.contact.callsign) == PLAN['sender_callsign']
assert decode(packet.contact.device_callsign) == PLAN['sender_uid']
assert decode(packet.chat.to) == PLAN['phone_uid'], 'Intended EUD missing from RF payload'
assert PLAN['marker'] in decode(packet.chat.message)

# Use the installed upstream decoder with a synthetic roster fixture. Its
# persistent EUD insert is omitted here; native CoT presence below registers
# the actual test connection through the live server's ordinary path.
controller = MeshtasticController.__new__(MeshtasticController)
controller.logger = logging.getLogger('private_rf_decoder')
controller.insert_or_update_eud = lambda *args, **kwargs: None
entry = {'uid': PLAN['sender_uid'], 'long_name': PLAN['sender_callsign'], 'short_name': 'DLTA',
         'meshtastic_id': format(PLAN.get('rf_source_node', PLAN['t1000_node']), 'x'), 'last_alt': '0',
         'last_lat': '1', 'last_lon': '1', 'battery': 0, 'team': 'Cyan', 'role': 'Team Member'}
radio_id = '!' + format(PLAN.get('rf_source_node', PLAN['t1000_node']), '08x')
controller.meshtastic_devices = {radio_id: entry, PLAN['sender_uid']: entry}
event = controller.atak_plugin(packet, radio_id, '!' + format(PLAN.get('rf_receiver_node', PLAN['rak_node']), '08x'), 'ATAK_PLUGIN')
assert event.find('./detail/remarks').text == decode(packet.chat.message)
assert event.find('./detail/__chat').get('id') == PLAN['phone_uid']
# Native TAK recipient routing; the UID is the same one carried over RF.
event.find('./detail/__chat').set('chatroom', PLAN['phone_callsign'])
SubElement(SubElement(event.find('detail'), 'marti'), 'dest', uid=PLAN['phone_uid'])

namespace = {'__name__': 'private_helpers'}
exec(HELPER, namespace)
namespace['CONTACTS']['ALPHA'] = PLAN['sender_uid']
presence = namespace['presence']('ALPHA').replace(b'FML-ALPHA', PLAN['sender_callsign'].encode())
connection = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
connection.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, PLAN['ip_interface'].encode() + b'\\0')
assert connection.getsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, 32).rstrip(b'\\0').decode() == PLAN['ip_interface']
connection.bind((SOURCE_ADDRESS, 0))
connection.settimeout(8)
connection.connect((PLAN['bench_address'], 8088))
try:
    time.sleep(5)
    connection.sendall(presence)
    time.sleep(3)
    connection.sendall(tostring(event) + b'\\n')
    print(json.dumps({'marker': PLAN['marker'], 'actual_rf_payload_forwarded_to_ots': True,
                      'recipient_matches_rf_geochat_to': True, 'ip_socket_device': PLAN['ip_interface'],
                      'sender_live_for_reply': True, 'reply_token': PLAN['reply_token']}), flush=True)
    connection.settimeout(1)
    buffer = b''
    deadline = time.monotonic() + PLAN['reply_window_seconds']
    while time.monotonic() < deadline:
        try:
            data = connection.recv(65536)
        except socket.timeout:
            continue
        assert data, 'Live fake EUD connection closed'
        buffer += data
        while True:
            match = re.search(br'<event\\b.*?</event>', buffer, re.S)
            if not match:
                break
            raw = match.group()
            buffer = buffer[match.end():]
            reply_event = fromstring(raw)
            remarks = reply_event.find('./detail/remarks')
            link = reply_event.find('./detail/link')
            chat = reply_event.find('./detail/__chat')
            if (reply_event.get('type') != 'b-t-f' or remarks is None or link is None or chat is None
                    or link.get('uid') != PLAN['phone_uid']
                    or chat.get('id') != PLAN['sender_uid']
                    or (remarks.text or '').strip().upper() not in (PLAN['reply_token'], 'RECEIVED')):
                continue
            reply_packet = atak_pb2.TAKPacket(is_compressed=True)
            reply_packet.contact.callsign, _ = unishox2.compress(chat.get('senderCallsign'))
            reply_packet.contact.device_callsign, _ = unishox2.compress(link.get('uid'))
            reply_packet.chat.to, _ = unishox2.compress(chat.get('id'))
            reply_packet.chat.message, _ = unishox2.compress(remarks.text)
            encoded = reply_packet.SerializeToString()
            assert len(encoded) <= 231
            print(json.dumps({'phone_reply_received_on_live_socket': True, 'marker': PLAN['marker'],
                              'payload_b64': base64.b64encode(encoded).decode(),
                              'expected_reply_token': PLAN['reply_token'],
                              'reply_text': remarks.text,
                              'unique_eud_uid_and_phone_uid_match': True}), flush=True)
            raise SystemExit(0)
    raise TimeoutError('No correlated operator reply in the supplied window')
finally:
    connection.close()
'''
prefix_code = '\n'.join(['PLAN = ' + repr(plan), 'CAPTURE = ' + repr(capture),
                         'SOURCE_ADDRESS = ' + repr(route['prefsrc']),
                         'HELPER = ' + repr((root / 'test-named-eud-baseline.py').read_text())])
image = subprocess.check_output(['podman', 'inspect', '--format', '{{.Image}}', 'eud-handler'], text=True).strip()
assert re.fullmatch(r'(sha256:)?[0-9a-f]{64}', image)
if not image.startswith('sha256:'):
    image = 'sha256:' + image
# Podman run documentation: "host: Use the host’s network namespace for the
# container instead of creating an isolated namespace."
# https://docs.podman.io/en/stable/markdown/podman-run.1.html
# Omitting host uses an isolated network namespace; the service container has
# no wlan0, which the negative attempt demonstrated. No service is replaced.
child = subprocess.Popen(['podman', 'run', '--rm', '--pull=never', '--network=host',
                          '--name', 'fml-rf-eud-probe-' + plan['marker'].split('-')[-1].lower(),
                          '-i', '--entrypoint', 'python', image, '-'],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
child.stdin.write(prefix_code + '\n' + program)
child.stdin.close()
for line in child.stdout:
    try:
        value = json.loads(line)
    except ValueError:
        print(line.rstrip(), flush=True)
        continue
    if value.get('phone_reply_received_on_live_socket'):
        target = Path(str(prefix) + '-phone-reply.json')
        target.write_text(json.dumps(value))
        target.chmod(0o600)
        print(json.dumps({'phone_reply_received_on_live_socket': True, 'marker': plan['marker']}), flush=True)
    else:
        print(line.rstrip(), flush=True)
raise SystemExit(child.wait())
