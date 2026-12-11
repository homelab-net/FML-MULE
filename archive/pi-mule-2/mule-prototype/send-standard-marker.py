"""Private synthetic CoT spot-marker probe; same format as PyTAK probe (ADR-033)."""
import datetime
import json
import socket
import sys
import time
import xml.etree.ElementTree as ET

host, port, uid, label, phase = sys.argv[1:]
now = datetime.datetime.now(datetime.timezone.utc)
def stamp(value):
    return value.isoformat(timespec='milliseconds').replace('+00:00', 'Z')
event = ET.Element('event', version='2.0', uid=uid, type='b-m-p-s-m',
                   time=stamp(now), start=stamp(now),
                   stale=stamp(now + datetime.timedelta(hours=1)), how='h-g-i-g-o')
ET.SubElement(event, 'point', lat='1.0', lon='1.0', hae='9999999.0',
              ce='9999999.0', le='9999999.0')
detail = ET.SubElement(event, 'detail')
ET.SubElement(detail, 'status', readiness='true')
ET.SubElement(detail, 'archive')
ET.SubElement(detail, 'contact', callsign=label)
ET.SubElement(detail, 'color', argb='-65536')
ET.SubElement(detail, 'usericon', iconsetpath='COT_MAPPING_SPOTMAP/b-m-p-s-m/-65536')
ET.SubElement(detail, 'remarks').text = 'SYNTHETIC PROTOTYPE TEST. Not for navigation. Phase: ' + phase
with socket.create_connection((host, int(port)), timeout=5) as connection:
    connection.sendall(ET.tostring(event) + b'\n')
    time.sleep(1)
print(json.dumps({'uid': uid, 'label': label, 'phase': phase, 'type': event.get('type')}))
