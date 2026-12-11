"""Native recipient controls through the physical onboard AP; FML-ADR-048."""
import json
import socket
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parent
profile = json.loads((root / 'hardware-onboard-client-profile.json').read_text())
route = json.loads(subprocess.check_output(['ip', '-j', 'route', 'get', profile['bench']], text=True))[0]
assert route['dev'] == profile['interface'] and route['gateway'] == profile['gateway']
namespace = {'__name__': 'private_helpers'}
exec((root / 'test-named-eud-baseline.py').read_text(), namespace)
original = socket.create_connection

def routed_connection(address, *args, **kwargs):
    assert address == ('127.0.0.1', 8088)
    connection = original((profile['bench'], address[1]), *args, **kwargs)
    assert connection.getsockname()[0] == route['prefsrc'], 'Ethernet bypass'
    return connection

socket.create_connection = routed_connection
namespace['main']()
print(json.dumps({'path': 'Pi 2 onboard Wi-Fi -> Pi 1 onboard AP -> bench OTS',
                  'native_recipient_controls_passed': True, 'real_phone_involved': False,
                  'lora_involved': False}), flush=True)
